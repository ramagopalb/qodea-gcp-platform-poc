"""
GKE Cluster Manager module.
Handles GKE cluster configuration, node pool specs, workload identity,
VPC-native networking, and cluster health validation.
"""
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any
import re


@dataclass
class NodePoolConfig:
    name: str
    machine_type: str
    min_nodes: int
    max_nodes: int
    disk_size_gb: int = 100
    preemptible: bool = False
    labels: Dict[str, str] = field(default_factory=dict)
    taints: List[Dict[str, str]] = field(default_factory=list)

    def validate(self) -> List[str]:
        errors = []
        if not self.name:
            errors.append("Node pool name is required")
        if not re.match(r'^[a-z][a-z0-9-]{0,39}$', self.name):
            errors.append(f"Node pool name '{self.name}' is invalid (must match [a-z][a-z0-9-]{{0,39}})")
        if self.min_nodes < 0:
            errors.append("min_nodes must be >= 0")
        if self.max_nodes < self.min_nodes:
            errors.append("max_nodes must be >= min_nodes")
        if self.disk_size_gb < 10:
            errors.append("disk_size_gb must be >= 10")
        valid_machine_prefixes = ("n1-", "n2-", "e2-", "c2-", "m1-", "a2-", "t2d-")
        if not any(self.machine_type.startswith(p) for p in valid_machine_prefixes):
            errors.append(f"machine_type '{self.machine_type}' is not a recognised GCP machine family")
        return errors

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "machine_type": self.machine_type,
            "min_nodes": self.min_nodes,
            "max_nodes": self.max_nodes,
            "disk_size_gb": self.disk_size_gb,
            "preemptible": self.preemptible,
            "labels": self.labels,
            "taints": self.taints,
        }


@dataclass
class GKEClusterConfig:
    cluster_name: str
    project_id: str
    region: str
    network: str
    subnetwork: str
    node_pools: List[NodePoolConfig] = field(default_factory=list)
    workload_identity_pool: Optional[str] = None
    private_cluster: bool = True
    master_cidr: str = "172.16.0.0/28"
    pods_cidr: str = "10.100.0.0/16"
    services_cidr: str = "10.101.0.0/16"
    release_channel: str = "REGULAR"
    kubernetes_version: Optional[str] = None
    labels: Dict[str, str] = field(default_factory=dict)

    def validate(self) -> List[str]:
        errors = []
        if not self.cluster_name:
            errors.append("cluster_name is required")
        elif not re.match(r'^[a-z][a-z0-9-]{0,39}$', self.cluster_name):
            errors.append(f"cluster_name '{self.cluster_name}' is invalid")
        if not self.project_id:
            errors.append("project_id is required")
        if not self.region:
            errors.append("region is required")
        valid_regions = [
            "europe-west1", "europe-west2", "europe-west3", "europe-west4",
            "us-central1", "us-east1", "us-west1", "asia-east1",
        ]
        if self.region not in valid_regions:
            errors.append(f"region '{self.region}' is not in the supported list")
        if self.release_channel not in ("RAPID", "REGULAR", "STABLE", "NONE"):
            errors.append(f"release_channel '{self.release_channel}' is invalid")
        for pool in self.node_pools:
            pool_errors = pool.validate()
            errors.extend([f"NodePool '{pool.name}': {e}" for e in pool_errors])
        return errors

    def get_workload_identity_config(self) -> Optional[Dict[str, str]]:
        if self.workload_identity_pool:
            return {"workload_pool": self.workload_identity_pool}
        if self.project_id:
            return {"workload_pool": f"{self.project_id}.svc.id.goog"}
        return None

    def to_terraform_vars(self) -> Dict[str, Any]:
        return {
            "cluster_name": self.cluster_name,
            "project_id": self.project_id,
            "region": self.region,
            "network": self.network,
            "subnetwork": self.subnetwork,
            "private_cluster": self.private_cluster,
            "master_ipv4_cidr_block": self.master_cidr,
            "pods_ipv4_cidr_block": self.pods_cidr,
            "services_ipv4_cidr_block": self.services_cidr,
            "release_channel": self.release_channel,
            "workload_identity": self.get_workload_identity_config(),
            "node_pools": [p.to_dict() for p in self.node_pools],
        }


class GKEClusterManager:
    """Manages GKE cluster lifecycle operations."""

    def __init__(self, config: GKEClusterConfig):
        self.config = config
        self._validation_errors: List[str] = []

    def validate_config(self) -> bool:
        self._validation_errors = self.config.validate()
        return len(self._validation_errors) == 0

    def get_validation_errors(self) -> List[str]:
        return self._validation_errors

    def generate_cluster_spec(self) -> Dict[str, Any]:
        if not self.validate_config():
            raise ValueError(f"Invalid cluster config: {self._validation_errors}")
        return {
            "apiVersion": "container.googleapis.com/v1",
            "kind": "Cluster",
            "metadata": {
                "name": self.config.cluster_name,
                "labels": self.config.labels,
            },
            "spec": self.config.to_terraform_vars(),
        }

    def estimate_monthly_cost(self) -> float:
        """Rough estimate in USD for cluster compute costs."""
        machine_hourly = {
            "e2-standard-2": 0.067,
            "e2-standard-4": 0.134,
            "e2-standard-8": 0.268,
            "n1-standard-2": 0.095,
            "n1-standard-4": 0.190,
            "n1-standard-8": 0.380,
            "n2-standard-2": 0.097,
            "n2-standard-4": 0.194,
        }
        total = 0.0
        for pool in self.config.node_pools:
            hourly = machine_hourly.get(pool.machine_type, 0.1)
            avg_nodes = (pool.min_nodes + pool.max_nodes) / 2
            multiplier = 0.3 if pool.preemptible else 1.0
            total += hourly * avg_nodes * multiplier * 730
        return round(total, 2)

    def get_recommended_node_pool(self, workload_type: str) -> NodePoolConfig:
        """Return a recommended node pool config for a given workload type."""
        profiles = {
            "general": NodePoolConfig(
                name="general-pool",
                machine_type="e2-standard-4",
                min_nodes=1,
                max_nodes=5,
                labels={"workload": "general"},
            ),
            "compute-intensive": NodePoolConfig(
                name="compute-pool",
                machine_type="n2-standard-4",
                min_nodes=0,
                max_nodes=10,
                labels={"workload": "compute"},
            ),
            "spot": NodePoolConfig(
                name="spot-pool",
                machine_type="e2-standard-4",
                min_nodes=0,
                max_nodes=20,
                preemptible=True,
                labels={"workload": "batch"},
            ),
        }
        return profiles.get(workload_type, profiles["general"])
