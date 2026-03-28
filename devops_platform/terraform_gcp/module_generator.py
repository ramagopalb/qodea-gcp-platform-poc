"""
Terraform GCP Module Generator.
Generates Terraform HCL configurations for GCP resources:
GKE clusters, VPC networks, Cloud SQL, GCS buckets, IAM bindings,
and Cloud Armor security policies.
"""
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any
import json


@dataclass
class TerraformVariable:
    name: str
    type: str
    description: str
    default: Optional[Any] = None
    sensitive: bool = False

    def to_hcl(self) -> str:
        lines = [f'variable "{self.name}" {{']
        lines.append(f'  type        = {self.type}')
        lines.append(f'  description = "{self.description}"')
        if self.default is not None:
            if isinstance(self.default, str):
                lines.append(f'  default     = "{self.default}"')
            elif isinstance(self.default, bool):
                lines.append(f'  default     = {"true" if self.default else "false"}')
            else:
                lines.append(f'  default     = {json.dumps(self.default)}')
        if self.sensitive:
            lines.append('  sensitive   = true')
        lines.append('}')
        return '\n'.join(lines)


@dataclass
class TerraformOutput:
    name: str
    value: str
    description: str
    sensitive: bool = False

    def to_hcl(self) -> str:
        lines = [f'output "{self.name}" {{']
        lines.append(f'  value       = {self.value}')
        lines.append(f'  description = "{self.description}"')
        if self.sensitive:
            lines.append('  sensitive   = true')
        lines.append('}')
        return '\n'.join(lines)


class TerraformGCPModuleGenerator:
    """Generates Terraform HCL for GCP infrastructure modules."""

    GCP_PROVIDER_VERSION = "~> 5.0"
    TERRAFORM_VERSION = ">= 1.5.0"

    def __init__(self, project_id: str, region: str, environment: str):
        self.project_id = project_id
        self.region = region
        self.environment = environment
        self._variables: List[TerraformVariable] = []
        self._outputs: List[TerraformOutput] = []
        self._resources: List[str] = []
        self._locals: Dict[str, Any] = {}

    def add_variable(self, var: TerraformVariable) -> "TerraformGCPModuleGenerator":
        self._variables.append(var)
        return self

    def add_output(self, output: TerraformOutput) -> "TerraformGCPModuleGenerator":
        self._outputs.append(output)
        return self

    def add_local(self, name: str, value: Any) -> "TerraformGCPModuleGenerator":
        self._locals[name] = value
        return self

    def generate_provider_block(self) -> str:
        return f'''terraform {{
  required_version = "{self.TERRAFORM_VERSION}"
  required_providers {{
    google = {{
      source  = "hashicorp/google"
      version = "{self.GCP_PROVIDER_VERSION}"
    }}
    google-beta = {{
      source  = "hashicorp/google-beta"
      version = "{self.GCP_PROVIDER_VERSION}"
    }}
  }}
  backend "gcs" {{
    bucket = "{self.project_id}-tfstate"
    prefix = "terraform/{self.environment}"
  }}
}}

provider "google" {{
  project = var.project_id
  region  = var.region
}}

provider "google-beta" {{
  project = var.project_id
  region  = var.region
}}'''

    def generate_vpc_module(self, vpc_name: str, subnets: List[Dict[str, str]]) -> str:
        subnet_blocks = []
        for s in subnets:
            subnet_blocks.append(f'''  subnet {{
    subnet_name           = "{s['name']}"
    subnet_ip             = "{s['cidr']}"
    subnet_region         = "{s.get('region', self.region)}"
    subnet_private_access = true
    subnet_flow_logs      = true
  }}''')
        subnets_hcl = '\n'.join(subnet_blocks)
        return f'''resource "google_compute_network" "{vpc_name}" {{
  name                    = "{vpc_name}"
  auto_create_subnetworks = false
  project                 = var.project_id
}}

module "{vpc_name}_subnets" {{
  source  = "terraform-google-modules/network/google//modules/subnets"
  version = "~> 9.0"

  project_id   = var.project_id
  network_name = google_compute_network.{vpc_name}.name

{subnets_hcl}
}}'''

    def generate_gke_module(
        self,
        cluster_name: str,
        node_count: int = 3,
        machine_type: str = "e2-standard-4",
        enable_workload_identity: bool = True,
        enable_private_nodes: bool = True,
    ) -> str:
        wi_block = ""
        if enable_workload_identity:
            wi_block = f'''
  workload_identity_config {{
    workload_pool = "${{var.project_id}}.svc.id.goog"
  }}'''

        private_block = ""
        if enable_private_nodes:
            private_block = '''
  private_cluster_config {
    enable_private_nodes    = true
    enable_private_endpoint = false
    master_ipv4_cidr_block  = "172.16.0.0/28"
  }'''

        return f'''resource "google_container_cluster" "{cluster_name}" {{
  name     = "{cluster_name}-${{var.environment}}"
  location = var.region
  project  = var.project_id

  remove_default_node_pool = true
  initial_node_count       = 1

  release_channel {{
    channel = "REGULAR"
  }}

  ip_allocation_policy {{
    cluster_ipv4_cidr_block  = "10.100.0.0/16"
    services_ipv4_cidr_block = "10.101.0.0/16"
  }}

  networking_mode = "VPC_NATIVE"
  network         = google_compute_network.main_vpc.name
  subnetwork      = module.main_vpc_subnets.subnets["${{var.region}}/{cluster_name}-subnet"].self_link
{wi_block}{private_block}

  addons_config {{
    http_load_balancing {{
      disabled = false
    }}
    gce_persistent_disk_csi_driver_config {{
      enabled = true
    }}
  }}

  lifecycle {{
    ignore_changes = [initial_node_count]
  }}
}}

resource "google_container_node_pool" "{cluster_name}_nodes" {{
  name       = "{cluster_name}-node-pool"
  location   = var.region
  cluster    = google_container_cluster.{cluster_name}.name
  project    = var.project_id

  autoscaling {{
    min_node_count = 1
    max_node_count = {node_count * 2}
  }}

  node_config {{
    machine_type    = "{machine_type}"
    disk_size_gb    = 100
    disk_type       = "pd-ssd"
    image_type      = "COS_CONTAINERD"
    service_account = google_service_account.gke_sa.email

    oauth_scopes = [
      "https://www.googleapis.com/auth/cloud-platform",
    ]

    labels = {{
      environment = var.environment
      managed-by  = "terraform"
    }}

    shielded_instance_config {{
      enable_secure_boot          = true
      enable_integrity_monitoring = true
    }}
  }}

  management {{
    auto_repair  = true
    auto_upgrade = true
  }}
}}

resource "google_service_account" "gke_sa" {{
  account_id   = "{cluster_name}-sa"
  display_name = "GKE Service Account for {cluster_name}"
  project      = var.project_id
}}'''

    def generate_gcs_module(self, bucket_name: str, versioning: bool = True) -> str:
        versioning_block = ""
        if versioning:
            versioning_block = '''
  versioning {
    enabled = true
  }'''
        return f'''resource "google_storage_bucket" "{bucket_name}" {{
  name          = "${{var.project_id}}-{bucket_name}-${{var.environment}}"
  location      = var.region
  project       = var.project_id
  force_destroy = false

  uniform_bucket_level_access = true

  lifecycle_rule {{
    condition {{
      age = 90
    }}
    action {{
      type = "Delete"
    }}
  }}
{versioning_block}

  labels = {{
    environment = var.environment
    managed-by  = "terraform"
  }}
}}'''

    def generate_cloud_armor_policy(self, policy_name: str, allowed_ips: Optional[List[str]] = None) -> str:
        ip_rules = ""
        if allowed_ips:
            for i, ip in enumerate(allowed_ips):
                ip_rules += f'''
  rule {{
    action   = "allow"
    priority = {1000 + i}
    match {{
      versioned_expr = "SRC_IPS_V1"
      config {{
        src_ip_ranges = ["{ip}"]
      }}
    }}
    description = "Allow trusted IP {i + 1}"
  }}
'''
        return f'''resource "google_compute_security_policy" "{policy_name}" {{
  name    = "{policy_name}"
  project = var.project_id

  rule {{
    action   = "deny(403)"
    priority = "2147483647"
    match {{
      versioned_expr = "SRC_IPS_V1"
      config {{
        src_ip_ranges = ["*"]
      }}
    }}
    description = "Default deny rule"
  }}

  rule {{
    action   = "allow"
    priority = 100
    match {{
      expr {{
        expression = "!has(request.headers['x-forwarded-for'])"
      }}
    }}
    description = "Allow direct requests (no proxy)"
  }}
{ip_rules}

  adaptive_protection_config {{
    layer_7_ddos_defense_config {{
      enable = true
    }}
  }}
}}'''

    def generate_iam_binding(
        self,
        resource_name: str,
        role: str,
        members: List[str],
        resource_type: str = "project",
    ) -> str:
        members_hcl = '\n'.join([f'    "{m}",' for m in members])
        return f'''resource "google_project_iam_binding" "{resource_name}" {{
  project = var.project_id
  role    = "{role}"

  members = [
{members_hcl}
  ]
}}'''

    def generate_locals_block(self) -> str:
        if not self._locals:
            return ""
        lines = ["locals {"]
        for k, v in self._locals.items():
            if isinstance(v, str):
                lines.append(f'  {k} = "{v}"')
            elif isinstance(v, dict):
                lines.append(f'  {k} = {json.dumps(v, indent=4)}')
            else:
                lines.append(f'  {k} = {json.dumps(v)}')
        lines.append("}")
        return '\n'.join(lines)

    def generate_full_module(self) -> str:
        parts = [
            "# Generated by TerraformGCPModuleGenerator",
            f"# Environment: {self.environment}",
            f"# Project: {self.project_id}",
            "",
            self.generate_provider_block(),
        ]
        if self._locals:
            parts.append(self.generate_locals_block())
        for var in self._variables:
            parts.append(var.to_hcl())
        for resource in self._resources:
            parts.append(resource)
        for output in self._outputs:
            parts.append(output.to_hcl())
        return '\n\n'.join(parts)

    def validate_project_id(self, project_id: str) -> bool:
        import re
        return bool(re.match(r'^[a-z][a-z0-9-]{4,28}[a-z0-9]$', project_id))

    def validate_region(self, region: str) -> bool:
        valid = [
            "europe-west1", "europe-west2", "europe-west3", "europe-west4",
            "us-central1", "us-east1", "us-west1", "asia-east1",
            "australia-southeast1", "northamerica-northeast1",
        ]
        return region in valid

    def estimate_monthly_cost_usd(
        self,
        node_count: int,
        machine_type: str = "e2-standard-4",
        storage_gb: int = 100,
    ) -> Dict[str, float]:
        compute_hourly = {
            "e2-standard-2": 0.067,
            "e2-standard-4": 0.134,
            "e2-standard-8": 0.268,
            "n2-standard-4": 0.194,
            "n2-standard-8": 0.388,
        }
        compute = compute_hourly.get(machine_type, 0.134) * node_count * 730
        storage = storage_gb * node_count * 0.04
        network = 10.0
        return {
            "compute": round(compute, 2),
            "storage": round(storage, 2),
            "network_egress": round(network, 2),
            "total": round(compute + storage + network, 2),
        }
