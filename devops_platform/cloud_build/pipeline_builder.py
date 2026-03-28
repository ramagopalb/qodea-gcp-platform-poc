"""
Cloud Build Pipeline Builder module.
Generates Cloud Build YAML pipeline configs for GCP-native CI/CD,
including security gates, Docker build/push, GKE deployments,
and Prometheus-based rollback gates.
"""
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any


@dataclass
class BuildStep:
    name: str
    id: str
    args: List[str] = field(default_factory=list)
    env: List[str] = field(default_factory=list)
    wait_for: List[str] = field(default_factory=list)
    timeout: str = "300s"
    secret_env: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        d: Dict[str, Any] = {
            "name": self.name,
            "id": self.id,
            "args": self.args,
            "timeout": self.timeout,
        }
        if self.env:
            d["env"] = self.env
        if self.wait_for:
            d["waitFor"] = self.wait_for
        if self.secret_env:
            d["secretEnv"] = self.secret_env
        return d


class CloudBuildPipelineBuilder:
    """Builds Cloud Build pipeline YAML configurations."""

    SECURITY_SCANNER_IMAGE = "gcr.io/cloud-builders/docker"
    TRIVY_IMAGE = "aquasec/trivy:latest"
    KUBECTL_IMAGE = "gcr.io/cloud-builders/kubectl"
    TERRAFORM_IMAGE = "hashicorp/terraform:1.5"
    CHECKOV_IMAGE = "bridgecrew/checkov:latest"

    def __init__(self, project_id: str, region: str, repo_name: str):
        self.project_id = project_id
        self.region = region
        self.repo_name = repo_name
        self._steps: List[BuildStep] = []
        self._substitutions: Dict[str, str] = {}
        self._options: Dict[str, Any] = {}
        self._timeout = "1800s"

    def add_substitution(self, key: str, value: str) -> "CloudBuildPipelineBuilder":
        self._substitutions[key] = value
        return self

    def add_docker_build_step(
        self,
        image_name: str,
        dockerfile_path: str = "Dockerfile",
        build_args: Optional[Dict[str, str]] = None,
        cache_from: Optional[str] = None,
    ) -> "CloudBuildPipelineBuilder":
        args = ["build", "-f", dockerfile_path, "-t", image_name]
        if cache_from:
            args += ["--cache-from", cache_from]
        if build_args:
            for k, v in build_args.items():
                args += ["--build-arg", f"{k}={v}"]
        args.append(".")
        self._steps.append(BuildStep(
            name=self.SECURITY_SCANNER_IMAGE,
            id="docker-build",
            args=args,
            env=["DOCKER_BUILDKIT=1"],
        ))
        return self

    def add_trivy_scan_step(self, image_name: str, severity: str = "HIGH,CRITICAL") -> "CloudBuildPipelineBuilder":
        self._steps.append(BuildStep(
            name=self.TRIVY_IMAGE,
            id="trivy-scan",
            args=["image", "--exit-code", "1", "--severity", severity, image_name],
            wait_for=["docker-build"],
        ))
        return self

    def add_checkov_scan_step(self, directory: str = "./terraform") -> "CloudBuildPipelineBuilder":
        self._steps.append(BuildStep(
            name=self.CHECKOV_IMAGE,
            id="checkov-scan",
            args=["--directory", directory, "--framework", "terraform", "--compact"],
        ))
        return self

    def add_docker_push_step(self, image_name: str) -> "CloudBuildPipelineBuilder":
        self._steps.append(BuildStep(
            name=self.SECURITY_SCANNER_IMAGE,
            id="docker-push",
            args=["push", image_name],
            wait_for=["trivy-scan"],
        ))
        return self

    def add_gke_deploy_step(
        self,
        cluster_name: str,
        namespace: str,
        manifest_path: str,
        deploy_type: str = "rolling",
    ) -> "CloudBuildPipelineBuilder":
        args = [
            "--region", self.region,
            "--project", self.project_id,
        ]
        if deploy_type == "canary":
            deploy_args = [
                "apply", "-f", manifest_path,
                "--record",
            ]
        else:
            deploy_args = [
                "rollout", "restart",
                f"deployment/{manifest_path}",
                "-n", namespace,
            ]
        self._steps.append(BuildStep(
            name=self.KUBECTL_IMAGE,
            id="gke-deploy",
            args=args + deploy_args,
            env=[
                f"CLOUDSDK_COMPUTE_REGION={self.region}",
                f"CLOUDSDK_CONTAINER_CLUSTER={cluster_name}",
            ],
            wait_for=["docker-push"],
        ))
        return self

    def add_terraform_plan_step(self, working_dir: str = "./terraform") -> "CloudBuildPipelineBuilder":
        self._steps.append(BuildStep(
            name=self.TERRAFORM_IMAGE,
            id="terraform-plan",
            args=["plan", "-out=tfplan", f"-chdir={working_dir}"],
            wait_for=["checkov-scan"],
        ))
        return self

    def add_terraform_apply_step(self, working_dir: str = "./terraform") -> "CloudBuildPipelineBuilder":
        self._steps.append(BuildStep(
            name=self.TERRAFORM_IMAGE,
            id="terraform-apply",
            args=["apply", "-auto-approve", "tfplan", f"-chdir={working_dir}"],
            wait_for=["terraform-plan"],
        ))
        return self

    def add_prometheus_gate_step(
        self,
        prometheus_url: str,
        slo_query: str,
        threshold: float = 0.99,
    ) -> "CloudBuildPipelineBuilder":
        script = (
            f"import urllib.request, json, sys; "
            f"r=urllib.request.urlopen('{prometheus_url}/api/v1/query?query={slo_query}'); "
            f"d=json.load(r); "
            f"v=float(d['data']['result'][0]['value'][1]); "
            f"sys.exit(0 if v>={threshold} else 1)"
        )
        self._steps.append(BuildStep(
            name="python:3.11-slim",
            id="prometheus-slo-gate",
            args=["python", "-c", script],
            wait_for=["gke-deploy"],
            timeout="60s",
        ))
        return self

    def set_timeout(self, timeout: str) -> "CloudBuildPipelineBuilder":
        self._timeout = timeout
        return self

    def set_options(self, **kwargs: Any) -> "CloudBuildPipelineBuilder":
        self._options.update(kwargs)
        return self

    def build(self) -> Dict[str, Any]:
        pipeline: Dict[str, Any] = {
            "timeout": self._timeout,
            "steps": [s.to_dict() for s in self._steps],
        }
        if self._substitutions:
            pipeline["substitutions"] = self._substitutions
        if self._options:
            pipeline["options"] = self._options
        return pipeline

    def get_step_ids(self) -> List[str]:
        return [s.id for s in self._steps]

    def get_step_count(self) -> int:
        return len(self._steps)

    def validate(self) -> List[str]:
        errors = []
        if not self._steps:
            errors.append("Pipeline must have at least one step")
        ids = [s.id for s in self._steps]
        if len(ids) != len(set(ids)):
            errors.append("Duplicate step IDs found")
        for step in self._steps:
            for dep in step.wait_for:
                if dep not in ids and dep != "-":
                    errors.append(f"Step '{step.id}' depends on unknown step '{dep}'")
        return errors

    @classmethod
    def standard_gcp_pipeline(
        cls,
        project_id: str,
        region: str,
        repo_name: str,
        image_name: str,
        cluster_name: str,
        namespace: str = "default",
    ) -> "CloudBuildPipelineBuilder":
        """Create a standard GCP CI/CD pipeline with security gates."""
        builder = cls(project_id=project_id, region=region, repo_name=repo_name)
        builder.add_substitution("_IMAGE_TAG", "${SHORT_SHA}")
        builder.add_substitution("_CLUSTER", cluster_name)
        builder.add_checkov_scan_step()
        builder.add_docker_build_step(
            image_name=image_name,
            cache_from=f"{image_name}:latest",
        )
        builder.add_trivy_scan_step(image_name=image_name)
        builder.add_docker_push_step(image_name=image_name)
        builder.add_gke_deploy_step(
            cluster_name=cluster_name,
            namespace=namespace,
            manifest_path="k8s/deployment.yaml",
            deploy_type="rolling",
        )
        builder.set_timeout("3600s")
        builder.set_options(logging="CLOUD_LOGGING_ONLY", machineType="E2_HIGHCPU_8")
        return builder
