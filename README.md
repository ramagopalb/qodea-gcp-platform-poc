# Qodea GCP Platform Engineering POC

**Role:** Senior Platform Engineer at Qodea (Europe's largest dedicated Google Cloud partner)

This POC demonstrates GCP-native platform engineering capabilities across four domains:

## Modules

### 1. GKE Cluster Manager (`devops_platform/gke/`)
- `NodePoolConfig` — validates GKE node pool specs (machine type, autoscaling, preemptible)
- `GKEClusterConfig` — VPC-native GKE cluster config with Workload Identity, private nodes
- `GKEClusterManager` — lifecycle management, cost estimation, recommended node pool profiles

### 2. Cloud Build Pipeline Builder (`devops_platform/cloud_build/`)
- `CloudBuildPipelineBuilder` — generates Cloud Build YAML with:
  - Checkov IaC scanning, Trivy image vulnerability scanning
  - Docker BuildKit caching, GCR push, GKE rolling/canary deployments
  - Prometheus SLO burn-rate rollback gate
  - `standard_gcp_pipeline()` factory for a complete 5-step secure pipeline

### 3. Terraform GCP Module Generator (`devops_platform/terraform_gcp/`)
- `TerraformGCPModuleGenerator` — generates HCL for:
  - GCS backend, VPC networks with private subnets and flow logs
  - GKE clusters with Workload Identity, shielded nodes, secure boot
  - Cloud Armor WAF policies with DDoS protection and adaptive protection
  - IAM bindings, GCS buckets with versioning and lifecycle rules
  - Monthly cost estimation

### 4. Observability Stack Manager (`devops_platform/observability/`)
- `PrometheusAlertRule` — validated alert definitions with severity, duration, labels
- `SLODefinition` — SLO targets with error budget calculation and burn-rate alert expressions
- `GrafanaDashboardPanel` — dashboard panels with thresholds and field config
- `ObservabilityStackManager` — generates:
  - Prometheus PrometheusRule CRD with 5 default GKE alert rules
  - Grafana dashboards with CPU, memory, pod restart, and node status panels
  - Cloud Monitoring alert policies with notification channel support

## Running Tests

```bash
cd POC_Project
pip install pytest
pytest tests/ -v
```

## Skills Demonstrated

- GCP-native platform engineering (GKE, Cloud Build, Cloud Armor, Cloud Monitoring)
- Terraform IaC with security controls (Checkov, OPA, shielded nodes)
- Kubernetes cluster management and observability
- Prometheus/Grafana SLO-driven alerting
- Security and compliance (GDPR/PCI DSS, Cloud Armor WAF, IAM least-privilege)
- Python engineering with dataclasses, validation, and factory patterns
