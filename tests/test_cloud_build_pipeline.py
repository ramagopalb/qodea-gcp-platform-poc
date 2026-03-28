"""
Tests for Cloud Build Pipeline Builder module.
Covers BuildStep, CloudBuildPipelineBuilder, and pipeline validation.
"""
import pytest
from devops_platform.cloud_build.pipeline_builder import (
    BuildStep,
    CloudBuildPipelineBuilder,
)


# ─── BuildStep Tests ────────────────────────────────────────────────────────

class TestBuildStep:
    def test_to_dict_basic(self):
        step = BuildStep(
            name="gcr.io/cloud-builders/docker",
            id="build",
            args=["build", "-t", "myimage", "."],
        )
        d = step.to_dict()
        assert d["name"] == "gcr.io/cloud-builders/docker"
        assert d["id"] == "build"
        assert "build" in d["args"]

    def test_to_dict_includes_wait_for(self):
        step = BuildStep(
            name="gcr.io/cloud-builders/kubectl",
            id="deploy",
            args=["apply"],
            wait_for=["docker-push"],
        )
        d = step.to_dict()
        assert "waitFor" in d
        assert "docker-push" in d["waitFor"]

    def test_to_dict_omits_empty_env(self):
        step = BuildStep(name="img", id="step", args=[])
        d = step.to_dict()
        assert "env" not in d

    def test_to_dict_includes_env_when_set(self):
        step = BuildStep(name="img", id="step", args=[], env=["KEY=VALUE"])
        d = step.to_dict()
        assert "env" in d
        assert "KEY=VALUE" in d["env"]

    def test_default_timeout(self):
        step = BuildStep(name="img", id="step", args=[])
        assert step.timeout == "300s"

    def test_custom_timeout(self):
        step = BuildStep(name="img", id="step", args=[], timeout="600s")
        assert step.timeout == "600s"


# ─── CloudBuildPipelineBuilder Tests ────────────────────────────────────────

class TestCloudBuildPipelineBuilder:
    def _make_builder(self):
        return CloudBuildPipelineBuilder(
            project_id="test-project",
            region="europe-west2",
            repo_name="my-service",
        )

    def test_empty_pipeline_fails_validation(self):
        builder = self._make_builder()
        errors = builder.validate()
        assert any("at least one step" in e for e in errors)

    def test_add_docker_build_step(self):
        builder = self._make_builder()
        builder.add_docker_build_step("gcr.io/test/img:latest")
        assert builder.get_step_count() == 1
        assert "docker-build" in builder.get_step_ids()

    def test_add_trivy_scan_step(self):
        builder = self._make_builder()
        builder.add_docker_build_step("gcr.io/test/img:latest")
        builder.add_trivy_scan_step("gcr.io/test/img:latest")
        assert builder.get_step_count() == 2
        assert "trivy-scan" in builder.get_step_ids()

    def test_add_checkov_step(self):
        builder = self._make_builder()
        builder.add_checkov_scan_step()
        assert "checkov-scan" in builder.get_step_ids()

    def test_add_docker_push_step(self):
        builder = self._make_builder()
        builder.add_docker_build_step("img")
        builder.add_trivy_scan_step("img")
        builder.add_docker_push_step("img")
        assert "docker-push" in builder.get_step_ids()

    def test_add_gke_deploy_step(self):
        builder = self._make_builder()
        builder.add_docker_build_step("img")
        builder.add_trivy_scan_step("img")
        builder.add_docker_push_step("img")
        builder.add_gke_deploy_step("my-cluster", "default", "k8s/deploy.yaml")
        assert "gke-deploy" in builder.get_step_ids()

    def test_add_terraform_plan_step(self):
        builder = self._make_builder()
        builder.add_checkov_scan_step()
        builder.add_terraform_plan_step()
        assert "terraform-plan" in builder.get_step_ids()

    def test_add_terraform_apply_step(self):
        builder = self._make_builder()
        builder.add_checkov_scan_step()
        builder.add_terraform_plan_step()
        builder.add_terraform_apply_step()
        assert "terraform-apply" in builder.get_step_ids()

    def test_add_prometheus_gate_step(self):
        builder = self._make_builder()
        builder.add_docker_build_step("img")
        builder.add_trivy_scan_step("img")
        builder.add_docker_push_step("img")
        builder.add_gke_deploy_step("cluster", "ns", "manifest")
        builder.add_prometheus_gate_step("http://prometheus:9090", "job:slo_errors:rate1h")
        assert "prometheus-slo-gate" in builder.get_step_ids()

    def test_add_substitution(self):
        builder = self._make_builder()
        builder.add_substitution("_TAG", "latest")
        pipeline = builder.add_docker_build_step("img").build()
        assert pipeline.get("substitutions", {}).get("_TAG") == "latest"

    def test_set_timeout(self):
        builder = self._make_builder()
        builder.set_timeout("7200s")
        builder.add_docker_build_step("img")
        pipeline = builder.build()
        assert pipeline["timeout"] == "7200s"

    def test_set_options(self):
        builder = self._make_builder()
        builder.add_docker_build_step("img")
        builder.set_options(logging="CLOUD_LOGGING_ONLY")
        pipeline = builder.build()
        assert pipeline["options"]["logging"] == "CLOUD_LOGGING_ONLY"

    def test_build_returns_steps_list(self):
        builder = self._make_builder()
        builder.add_docker_build_step("img")
        pipeline = builder.build()
        assert "steps" in pipeline
        assert len(pipeline["steps"]) == 1

    def test_duplicate_step_ids_fail_validation(self):
        builder = self._make_builder()
        builder._steps.append(BuildStep(name="img", id="step-a", args=[]))
        builder._steps.append(BuildStep(name="img", id="step-a", args=[]))
        errors = builder.validate()
        assert any("Duplicate" in e for e in errors)

    def test_unknown_wait_for_dependency_fails(self):
        builder = self._make_builder()
        builder._steps.append(
            BuildStep(name="img", id="step-b", args=[], wait_for=["nonexistent-step"])
        )
        errors = builder.validate()
        assert any("nonexistent-step" in e for e in errors)

    def test_standard_pipeline_factory(self):
        builder = CloudBuildPipelineBuilder.standard_gcp_pipeline(
            project_id="test-proj",
            region="europe-west2",
            repo_name="my-service",
            image_name="gcr.io/test-proj/my-service:latest",
            cluster_name="prod-cluster",
            namespace="default",
        )
        ids = builder.get_step_ids()
        assert "checkov-scan" in ids
        assert "docker-build" in ids
        assert "trivy-scan" in ids
        assert "docker-push" in ids
        assert "gke-deploy" in ids
        assert builder.get_step_count() == 5

    def test_standard_pipeline_validation_passes(self):
        builder = CloudBuildPipelineBuilder.standard_gcp_pipeline(
            project_id="test-proj",
            region="europe-west2",
            repo_name="svc",
            image_name="gcr.io/p/svc:latest",
            cluster_name="cluster",
        )
        assert builder.validate() == []

    def test_canary_deploy_type(self):
        builder = self._make_builder()
        builder.add_docker_build_step("img")
        builder.add_trivy_scan_step("img")
        builder.add_docker_push_step("img")
        builder.add_gke_deploy_step("cluster", "ns", "k8s/deploy.yaml", deploy_type="canary")
        pipeline = builder.build()
        gke_step = next(s for s in pipeline["steps"] if s["id"] == "gke-deploy")
        assert any("apply" in arg for arg in gke_step["args"])

    def test_docker_build_step_with_cache_from(self):
        builder = self._make_builder()
        builder.add_docker_build_step(
            "gcr.io/p/img:latest",
            cache_from="gcr.io/p/img:cache",
        )
        pipeline = builder.build()
        step = pipeline["steps"][0]
        assert "--cache-from" in step["args"]

    def test_docker_build_step_with_build_args(self):
        builder = self._make_builder()
        builder.add_docker_build_step(
            "gcr.io/p/img",
            build_args={"ENV": "prod", "VERSION": "1.2.3"},
        )
        pipeline = builder.build()
        step = pipeline["steps"][0]
        assert "--build-arg" in step["args"]
