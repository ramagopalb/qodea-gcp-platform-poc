"""
Tests for Terraform GCP Module Generator.
Covers TerraformVariable, TerraformOutput, and TerraformGCPModuleGenerator.
"""
import pytest
from devops_platform.terraform_gcp.module_generator import (
    TerraformVariable,
    TerraformOutput,
    TerraformGCPModuleGenerator,
)


# ─── TerraformVariable Tests ────────────────────────────────────────────────

class TestTerraformVariable:
    def test_string_variable_hcl(self):
        var = TerraformVariable(
            name="project_id",
            type="string",
            description="GCP project ID",
            default="my-project",
        )
        hcl = var.to_hcl()
        assert 'variable "project_id"' in hcl
        assert 'type        = string' in hcl
        assert 'default     = "my-project"' in hcl

    def test_no_default_variable(self):
        var = TerraformVariable(name="secret_key", type="string", description="A secret")
        hcl = var.to_hcl()
        assert "default" not in hcl

    def test_sensitive_variable(self):
        var = TerraformVariable(
            name="db_password",
            type="string",
            description="DB password",
            sensitive=True,
        )
        hcl = var.to_hcl()
        assert "sensitive   = true" in hcl

    def test_bool_default(self):
        var = TerraformVariable(
            name="enable_private",
            type="bool",
            description="Enable private cluster",
            default=True,
        )
        hcl = var.to_hcl()
        assert "default     = true" in hcl

    def test_integer_default(self):
        var = TerraformVariable(
            name="node_count",
            type="number",
            description="Number of nodes",
            default=3,
        )
        hcl = var.to_hcl()
        assert "default     = 3" in hcl


# ─── TerraformOutput Tests ───────────────────────────────────────────────────

class TestTerraformOutput:
    def test_basic_output_hcl(self):
        out = TerraformOutput(
            name="cluster_endpoint",
            value="google_container_cluster.main.endpoint",
            description="GKE cluster endpoint",
        )
        hcl = out.to_hcl()
        assert 'output "cluster_endpoint"' in hcl
        assert "google_container_cluster.main.endpoint" in hcl

    def test_sensitive_output(self):
        out = TerraformOutput(
            name="kubeconfig",
            value="module.gke.kubeconfig",
            description="Kubeconfig",
            sensitive=True,
        )
        hcl = out.to_hcl()
        assert "sensitive   = true" in hcl


# ─── TerraformGCPModuleGenerator Tests ─────────────────────────────────────

class TestTerraformGCPModuleGenerator:
    def _make_gen(self, **overrides):
        return TerraformGCPModuleGenerator(
            project_id=overrides.get("project_id", "test-project-123"),
            region=overrides.get("region", "europe-west2"),
            environment=overrides.get("environment", "prod"),
        )

    def test_provider_block_contains_terraform(self):
        gen = self._make_gen()
        block = gen.generate_provider_block()
        assert "terraform {" in block
        assert "required_providers" in block
        assert "hashicorp/google" in block

    def test_provider_block_contains_backend(self):
        gen = self._make_gen()
        block = gen.generate_provider_block()
        assert 'backend "gcs"' in block
        assert "test-project-123-tfstate" in block

    def test_provider_block_contains_environment_prefix(self):
        gen = self._make_gen(environment="staging")
        block = gen.generate_provider_block()
        assert "terraform/staging" in block

    def test_vpc_module_generation(self):
        gen = self._make_gen()
        subnets = [{"name": "main-subnet", "cidr": "10.0.0.0/24"}]
        hcl = gen.generate_vpc_module("main-vpc", subnets)
        assert 'google_compute_network' in hcl
        assert '"main-vpc"' in hcl
        assert "main-subnet" in hcl
        assert "10.0.0.0/24" in hcl

    def test_vpc_module_private_access(self):
        gen = self._make_gen()
        hcl = gen.generate_vpc_module("vpc", [{"name": "s", "cidr": "10.0.0.0/24"}])
        assert "subnet_private_access = true" in hcl

    def test_gke_module_basic(self):
        gen = self._make_gen()
        hcl = gen.generate_gke_module("prod-cluster")
        assert "google_container_cluster" in hcl
        assert "google_container_node_pool" in hcl
        assert "prod-cluster" in hcl

    def test_gke_module_workload_identity_enabled(self):
        gen = self._make_gen()
        hcl = gen.generate_gke_module("cluster", enable_workload_identity=True)
        assert "workload_identity_config" in hcl
        assert "svc.id.goog" in hcl

    def test_gke_module_workload_identity_disabled(self):
        gen = self._make_gen()
        hcl = gen.generate_gke_module("cluster", enable_workload_identity=False)
        assert "workload_identity_config" not in hcl

    def test_gke_module_private_nodes_enabled(self):
        gen = self._make_gen()
        hcl = gen.generate_gke_module("cluster", enable_private_nodes=True)
        assert "private_cluster_config" in hcl
        assert "enable_private_nodes" in hcl

    def test_gke_module_security_hardening(self):
        gen = self._make_gen()
        hcl = gen.generate_gke_module("cluster")
        assert "enable_secure_boot" in hcl
        assert "enable_integrity_monitoring" in hcl

    def test_gcs_module_basic(self):
        gen = self._make_gen()
        hcl = gen.generate_gcs_module("tfstate")
        assert "google_storage_bucket" in hcl
        assert "tfstate" in hcl
        assert "uniform_bucket_level_access = true" in hcl

    def test_gcs_module_versioning_enabled(self):
        gen = self._make_gen()
        hcl = gen.generate_gcs_module("backups", versioning=True)
        assert "versioning" in hcl
        assert "enabled = true" in hcl

    def test_gcs_module_versioning_disabled(self):
        gen = self._make_gen()
        hcl = gen.generate_gcs_module("logs", versioning=False)
        assert "versioning" not in hcl

    def test_cloud_armor_policy(self):
        gen = self._make_gen()
        hcl = gen.generate_cloud_armor_policy("main-waf", allowed_ips=["192.168.1.0/24"])
        assert "google_compute_security_policy" in hcl
        assert "main-waf" in hcl
        assert "192.168.1.0/24" in hcl

    def test_cloud_armor_default_deny(self):
        gen = self._make_gen()
        hcl = gen.generate_cloud_armor_policy("waf")
        assert 'deny(403)' in hcl
        assert "2147483647" in hcl

    def test_cloud_armor_ddos_protection(self):
        gen = self._make_gen()
        hcl = gen.generate_cloud_armor_policy("waf")
        assert "adaptive_protection_config" in hcl
        assert "layer_7_ddos_defense_config" in hcl

    def test_iam_binding_generation(self):
        gen = self._make_gen()
        hcl = gen.generate_iam_binding(
            "gke_viewer",
            "roles/container.viewer",
            ["serviceAccount:sa@project.iam.gserviceaccount.com"],
        )
        assert "google_project_iam_binding" in hcl
        assert "roles/container.viewer" in hcl
        assert "serviceAccount:sa@project.iam.gserviceaccount.com" in hcl

    def test_locals_block_generation(self):
        gen = self._make_gen()
        gen.add_local("common_labels", {"env": "prod", "team": "platform"})
        locals_hcl = gen.generate_locals_block()
        assert "locals {" in locals_hcl
        assert "common_labels" in locals_hcl

    def test_full_module_includes_provider(self):
        gen = self._make_gen()
        gen.add_variable(TerraformVariable("project_id", "string", "Project ID"))
        module = gen.generate_full_module()
        assert "terraform {" in module
        assert "required_providers" in module

    def test_validate_project_id_valid(self):
        gen = self._make_gen()
        assert gen.validate_project_id("my-gcp-project-01") is True

    def test_validate_project_id_too_short(self):
        gen = self._make_gen()
        assert gen.validate_project_id("abc") is False

    def test_validate_project_id_starts_with_digit(self):
        gen = self._make_gen()
        assert gen.validate_project_id("1bad-project") is False

    def test_validate_region_valid(self):
        gen = self._make_gen()
        assert gen.validate_region("europe-west2") is True

    def test_validate_region_invalid(self):
        gen = self._make_gen()
        assert gen.validate_region("us-fake-99") is False

    def test_estimate_cost_returns_dict(self):
        gen = self._make_gen()
        cost = gen.estimate_monthly_cost_usd(node_count=3, machine_type="e2-standard-4")
        assert "compute" in cost
        assert "storage" in cost
        assert "total" in cost
        assert cost["total"] > 0

    def test_estimate_cost_more_nodes_costs_more(self):
        gen = self._make_gen()
        cost_3 = gen.estimate_monthly_cost_usd(node_count=3)
        cost_6 = gen.estimate_monthly_cost_usd(node_count=6)
        assert cost_6["total"] > cost_3["total"]
