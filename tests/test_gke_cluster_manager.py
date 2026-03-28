"""
Tests for GKE Cluster Manager module.
Covers NodePoolConfig, GKEClusterConfig, and GKEClusterManager.
"""
import pytest
from devops_platform.gke.cluster_manager import (
    NodePoolConfig,
    GKEClusterConfig,
    GKEClusterManager,
)


# ─── NodePoolConfig Tests ───────────────────────────────────────────────────

class TestNodePoolConfigValidation:
    def test_valid_node_pool_passes(self):
        pool = NodePoolConfig(
            name="general-pool",
            machine_type="e2-standard-4",
            min_nodes=1,
            max_nodes=5,
        )
        assert pool.validate() == []

    def test_empty_name_fails(self):
        pool = NodePoolConfig(name="", machine_type="e2-standard-4", min_nodes=1, max_nodes=5)
        errors = pool.validate()
        assert any("name" in e.lower() for e in errors)

    def test_invalid_name_uppercase_fails(self):
        pool = NodePoolConfig(name="MyPool", machine_type="e2-standard-4", min_nodes=1, max_nodes=5)
        errors = pool.validate()
        assert len(errors) >= 1

    def test_invalid_name_starts_with_digit_fails(self):
        pool = NodePoolConfig(name="1pool", machine_type="e2-standard-4", min_nodes=1, max_nodes=5)
        errors = pool.validate()
        assert len(errors) >= 1

    def test_min_nodes_negative_fails(self):
        pool = NodePoolConfig(name="pool", machine_type="e2-standard-4", min_nodes=-1, max_nodes=5)
        errors = pool.validate()
        assert any("min_nodes" in e for e in errors)

    def test_max_nodes_less_than_min_fails(self):
        pool = NodePoolConfig(name="pool", machine_type="e2-standard-4", min_nodes=5, max_nodes=3)
        errors = pool.validate()
        assert any("max_nodes" in e for e in errors)

    def test_disk_size_too_small_fails(self):
        pool = NodePoolConfig(name="pool", machine_type="e2-standard-4", min_nodes=1, max_nodes=5, disk_size_gb=5)
        errors = pool.validate()
        assert any("disk_size_gb" in e for e in errors)

    def test_invalid_machine_type_fails(self):
        pool = NodePoolConfig(name="pool", machine_type="t3.medium", min_nodes=1, max_nodes=5)
        errors = pool.validate()
        assert any("machine_type" in e for e in errors)

    def test_valid_n2_machine_type_passes(self):
        pool = NodePoolConfig(name="pool", machine_type="n2-standard-4", min_nodes=1, max_nodes=5)
        assert pool.validate() == []

    def test_valid_c2_machine_type_passes(self):
        pool = NodePoolConfig(name="pool", machine_type="c2-standard-4", min_nodes=0, max_nodes=10)
        assert pool.validate() == []

    def test_preemptible_spot_pool_valid(self):
        pool = NodePoolConfig(
            name="spot-pool",
            machine_type="e2-standard-4",
            min_nodes=0,
            max_nodes=20,
            preemptible=True,
        )
        assert pool.validate() == []

    def test_to_dict_includes_all_fields(self):
        pool = NodePoolConfig(
            name="test-pool",
            machine_type="n1-standard-2",
            min_nodes=1,
            max_nodes=3,
            disk_size_gb=50,
            preemptible=False,
            labels={"env": "test"},
        )
        d = pool.to_dict()
        assert d["name"] == "test-pool"
        assert d["machine_type"] == "n1-standard-2"
        assert d["min_nodes"] == 1
        assert d["max_nodes"] == 3
        assert d["disk_size_gb"] == 50
        assert d["labels"] == {"env": "test"}


# ─── GKEClusterConfig Tests ─────────────────────────────────────────────────

class TestGKEClusterConfigValidation:
    def _make_valid_config(self, **overrides):
        defaults = dict(
            cluster_name="prod-cluster",
            project_id="my-gcp-project",
            region="europe-west2",
            network="main-vpc",
            subnetwork="prod-subnet",
        )
        defaults.update(overrides)
        return GKEClusterConfig(**defaults)

    def test_valid_config_passes(self):
        config = self._make_valid_config()
        assert config.validate() == []

    def test_empty_cluster_name_fails(self):
        config = self._make_valid_config(cluster_name="")
        errors = config.validate()
        assert any("cluster_name" in e for e in errors)

    def test_uppercase_cluster_name_fails(self):
        config = self._make_valid_config(cluster_name="ProdCluster")
        errors = config.validate()
        assert len(errors) >= 1

    def test_empty_project_id_fails(self):
        config = self._make_valid_config(project_id="")
        errors = config.validate()
        assert any("project_id" in e for e in errors)

    def test_invalid_region_fails(self):
        config = self._make_valid_config(region="us-fake-9")
        errors = config.validate()
        assert any("region" in e for e in errors)

    def test_valid_us_central1_region(self):
        config = self._make_valid_config(region="us-central1")
        assert config.validate() == []

    def test_invalid_release_channel_fails(self):
        config = self._make_valid_config(release_channel="LATEST")
        errors = config.validate()
        assert any("release_channel" in e for e in errors)

    def test_valid_rapid_channel(self):
        config = self._make_valid_config(release_channel="RAPID")
        assert config.validate() == []

    def test_workload_identity_pool_generated(self):
        config = self._make_valid_config(project_id="test-project-123")
        wi = config.get_workload_identity_config()
        assert wi is not None
        assert "test-project-123.svc.id.goog" in wi["workload_pool"]

    def test_custom_workload_identity_pool(self):
        config = self._make_valid_config(workload_identity_pool="custom-pool.svc.id.goog")
        wi = config.get_workload_identity_config()
        assert wi["workload_pool"] == "custom-pool.svc.id.goog"

    def test_to_terraform_vars_structure(self):
        config = self._make_valid_config()
        vars_dict = config.to_terraform_vars()
        assert "cluster_name" in vars_dict
        assert "region" in vars_dict
        assert "node_pools" in vars_dict
        assert isinstance(vars_dict["node_pools"], list)

    def test_node_pool_errors_bubble_up(self):
        bad_pool = NodePoolConfig(name="BAD-POOL", machine_type="t3.micro", min_nodes=-1, max_nodes=0)
        config = self._make_valid_config()
        config.node_pools = [bad_pool]
        errors = config.validate()
        assert len(errors) >= 1

    def test_valid_cluster_with_node_pool(self):
        pool = NodePoolConfig(name="default-pool", machine_type="e2-standard-4", min_nodes=1, max_nodes=5)
        config = self._make_valid_config()
        config.node_pools = [pool]
        assert config.validate() == []


# ─── GKEClusterManager Tests ────────────────────────────────────────────────

class TestGKEClusterManager:
    def _make_manager(self, **overrides):
        config = GKEClusterConfig(
            cluster_name=overrides.get("cluster_name", "test-cluster"),
            project_id=overrides.get("project_id", "test-project"),
            region=overrides.get("region", "europe-west2"),
            network="main-vpc",
            subnetwork="main-subnet",
        )
        return GKEClusterManager(config)

    def test_valid_config_validates_true(self):
        manager = self._make_manager()
        assert manager.validate_config() is True

    def test_invalid_config_validates_false(self):
        manager = self._make_manager(cluster_name="BAD NAME", region="us-fake-99")
        assert manager.validate_config() is False

    def test_get_validation_errors_on_invalid(self):
        manager = self._make_manager(cluster_name="BAD NAME")
        manager.validate_config()
        assert len(manager.get_validation_errors()) >= 1

    def test_generate_cluster_spec_valid(self):
        manager = self._make_manager()
        spec = manager.generate_cluster_spec()
        assert spec["kind"] == "Cluster"
        assert spec["metadata"]["name"] == "test-cluster"

    def test_generate_cluster_spec_raises_on_invalid(self):
        manager = self._make_manager(cluster_name="BAD")
        with pytest.raises(ValueError):
            manager.generate_cluster_spec()

    def test_estimate_monthly_cost_no_pools(self):
        manager = self._make_manager()
        cost = manager.estimate_monthly_cost()
        assert cost == 0.0

    def test_estimate_monthly_cost_with_pools(self):
        pool = NodePoolConfig(name="pool", machine_type="e2-standard-4", min_nodes=2, max_nodes=4)
        config = GKEClusterConfig(
            cluster_name="cost-test",
            project_id="test-project",
            region="europe-west2",
            network="vpc",
            subnetwork="subnet",
            node_pools=[pool],
        )
        manager = GKEClusterManager(config)
        cost = manager.estimate_monthly_cost()
        assert cost > 0

    def test_estimate_monthly_cost_preemptible_cheaper(self):
        pool_on_demand = NodePoolConfig(name="on-demand", machine_type="e2-standard-4", min_nodes=3, max_nodes=3)
        pool_spot = NodePoolConfig(name="spot", machine_type="e2-standard-4", min_nodes=3, max_nodes=3, preemptible=True)
        cfg_on_demand = GKEClusterConfig(
            cluster_name="c1", project_id="p", region="europe-west2",
            network="v", subnetwork="s", node_pools=[pool_on_demand],
        )
        cfg_spot = GKEClusterConfig(
            cluster_name="c2", project_id="p", region="europe-west2",
            network="v", subnetwork="s", node_pools=[pool_spot],
        )
        assert GKEClusterManager(cfg_spot).estimate_monthly_cost() < GKEClusterManager(cfg_on_demand).estimate_monthly_cost()

    def test_get_recommended_node_pool_general(self):
        manager = self._make_manager()
        pool = manager.get_recommended_node_pool("general")
        assert pool.machine_type == "e2-standard-4"
        assert pool.preemptible is False

    def test_get_recommended_node_pool_spot(self):
        manager = self._make_manager()
        pool = manager.get_recommended_node_pool("spot")
        assert pool.preemptible is True

    def test_get_recommended_node_pool_compute(self):
        manager = self._make_manager()
        pool = manager.get_recommended_node_pool("compute-intensive")
        assert "n2" in pool.machine_type

    def test_get_recommended_node_pool_unknown_defaults_general(self):
        manager = self._make_manager()
        pool = manager.get_recommended_node_pool("nonexistent-type")
        assert pool.machine_type == "e2-standard-4"
