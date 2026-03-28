"""
Tests for Observability Stack Manager module.
Covers PrometheusAlertRule, SLODefinition, GrafanaDashboardPanel,
and ObservabilityStackManager.
"""
import json
import pytest
from devops_platform.observability.monitoring_stack import (
    PrometheusAlertRule,
    SLODefinition,
    GrafanaDashboardPanel,
    ObservabilityStackManager,
)


# ─── PrometheusAlertRule Tests ───────────────────────────────────────────────

class TestPrometheusAlertRule:
    def _make_valid_rule(self, **overrides):
        defaults = dict(
            name="TestAlert",
            expr='up == 0',
            severity="warning",
            summary="Test alert",
            description="A test alert",
        )
        defaults.update(overrides)
        return PrometheusAlertRule(**defaults)

    def test_valid_rule_passes_validation(self):
        rule = self._make_valid_rule()
        assert rule.validate() == []

    def test_empty_name_fails(self):
        rule = self._make_valid_rule(name="")
        errors = rule.validate()
        assert any("name" in e.lower() for e in errors)

    def test_empty_expr_fails(self):
        rule = self._make_valid_rule(expr="")
        errors = rule.validate()
        assert any("expression" in e.lower() for e in errors)

    def test_invalid_severity_fails(self):
        rule = self._make_valid_rule(severity="high")
        errors = rule.validate()
        assert len(errors) >= 1

    def test_critical_severity_valid(self):
        rule = self._make_valid_rule(severity="critical")
        assert rule.validate() == []

    def test_info_severity_valid(self):
        rule = self._make_valid_rule(severity="info")
        assert rule.validate() == []

    def test_to_dict_structure(self):
        rule = self._make_valid_rule()
        d = rule.to_dict()
        assert "alert" in d
        assert "expr" in d
        assert "for" in d
        assert "labels" in d
        assert "annotations" in d

    def test_to_dict_severity_in_labels(self):
        rule = self._make_valid_rule(severity="critical")
        d = rule.to_dict()
        assert d["labels"]["severity"] == "critical"

    def test_to_dict_summary_in_annotations(self):
        rule = self._make_valid_rule(summary="My summary")
        d = rule.to_dict()
        assert d["annotations"]["summary"] == "My summary"

    def test_custom_duration(self):
        rule = self._make_valid_rule(duration="10m")
        d = rule.to_dict()
        assert d["for"] == "10m"

    def test_additional_labels_merged(self):
        rule = self._make_valid_rule(labels={"team": "platform"})
        d = rule.to_dict()
        assert d["labels"]["team"] == "platform"
        assert d["labels"]["severity"] == "warning"


# ─── SLODefinition Tests ─────────────────────────────────────────────────────

class TestSLODefinition:
    def _make_valid_slo(self, **overrides):
        defaults = dict(
            service_name="api-service",
            slo_name="availability",
            target=0.999,
            window_days=28,
            metric_expr="sum(rate(http_requests_errors_total[5m]))",
        )
        defaults.update(overrides)
        return SLODefinition(**defaults)

    def test_valid_slo_passes(self):
        slo = self._make_valid_slo()
        assert slo.validate() == []

    def test_target_zero_fails(self):
        slo = self._make_valid_slo(target=0.0)
        errors = slo.validate()
        assert len(errors) >= 1

    def test_target_above_one_fails(self):
        slo = self._make_valid_slo(target=1.5)
        errors = slo.validate()
        assert len(errors) >= 1

    def test_invalid_window_fails(self):
        slo = self._make_valid_slo(window_days=10)
        errors = slo.validate()
        assert len(errors) >= 1

    def test_valid_7_day_window(self):
        slo = self._make_valid_slo(window_days=7)
        assert slo.validate() == []

    def test_valid_30_day_window(self):
        slo = self._make_valid_slo(window_days=30)
        assert slo.validate() == []

    def test_negative_burn_rate_fails(self):
        slo = self._make_valid_slo(alerting_burn_rate=-1.0)
        errors = slo.validate()
        assert len(errors) >= 1

    def test_error_budget_minutes_calculation(self):
        slo = self._make_valid_slo(target=0.999, window_days=28)
        budget = slo.get_error_budget_minutes()
        expected = 28 * 24 * 60 * (1 - 0.999)
        assert abs(budget - expected) < 0.1

    def test_error_budget_99_9_slo(self):
        slo = self._make_valid_slo(target=0.999, window_days=30)
        budget = slo.get_error_budget_minutes()
        assert budget > 0
        assert budget < 60

    def test_burn_rate_alert_expr_contains_metric(self):
        slo = self._make_valid_slo(metric_expr="sum(rate(errors[5m]))")
        expr = slo.get_burn_rate_alert_expr()
        assert "sum(rate(errors[5m]))" in expr

    def test_to_dict_structure(self):
        slo = self._make_valid_slo()
        d = slo.to_dict()
        assert "service" in d
        assert "slo" in d
        assert "target" in d
        assert "error_budget_minutes" in d
        assert "burn_rate_alert_expr" in d


# ─── GrafanaDashboardPanel Tests ─────────────────────────────────────────────

class TestGrafanaDashboardPanel:
    def _make_valid_panel(self, **overrides):
        defaults = dict(
            title="CPU Usage",
            panel_type="timeseries",
            query='sum(rate(container_cpu_usage_seconds_total[5m]))',
        )
        defaults.update(overrides)
        return GrafanaDashboardPanel(**defaults)

    def test_valid_panel_passes(self):
        panel = self._make_valid_panel()
        assert panel.validate() == []

    def test_empty_title_fails(self):
        panel = self._make_valid_panel(title="")
        assert len(panel.validate()) >= 1

    def test_invalid_panel_type_fails(self):
        panel = self._make_valid_panel(panel_type="pie-chart")
        errors = panel.validate()
        assert len(errors) >= 1

    def test_empty_query_fails(self):
        panel = self._make_valid_panel(query="")
        errors = panel.validate()
        assert len(errors) >= 1

    def test_valid_stat_type(self):
        panel = self._make_valid_panel(panel_type="stat")
        assert panel.validate() == []

    def test_valid_gauge_type(self):
        panel = self._make_valid_panel(panel_type="gauge")
        assert panel.validate() == []

    def test_to_dict_structure(self):
        panel = self._make_valid_panel()
        d = panel.to_dict()
        assert "title" in d
        assert "type" in d
        assert "targets" in d
        assert "gridPos" in d

    def test_to_dict_targets_contains_query(self):
        panel = self._make_valid_panel(query="my_metric{job='test'}")
        d = panel.to_dict()
        assert d["targets"][0]["expr"] == "my_metric{job='test'}"

    def test_thresholds_in_dict(self):
        panel = self._make_valid_panel(
            panel_type="gauge",
            thresholds=[{"color": "red", "value": 0}, {"color": "green", "value": 1}],
        )
        d = panel.to_dict()
        assert len(d["fieldConfig"]["defaults"]["thresholds"]["steps"]) == 2


# ─── ObservabilityStackManager Tests ─────────────────────────────────────────

class TestObservabilityStackManager:
    def _make_manager(self):
        return ObservabilityStackManager(
            cluster_name="prod-cluster",
            project_id="test-project",
            environment="prod",
        )

    def test_default_alerts_count_is_5(self):
        manager = self._make_manager()
        alerts = manager.get_default_gke_alerts()
        assert len(alerts) == 5

    def test_default_alerts_have_valid_severities(self):
        manager = self._make_manager()
        for alert in manager.get_default_gke_alerts():
            assert alert.severity in ("critical", "warning", "info")

    def test_default_alerts_have_non_empty_exprs(self):
        manager = self._make_manager()
        for alert in manager.get_default_gke_alerts():
            assert alert.expr.strip() != ""

    def test_add_alert_rule_increments_count(self):
        manager = self._make_manager()
        initial = manager.get_alert_count()
        rule = PrometheusAlertRule(
            name="CustomAlert",
            expr="my_metric > 100",
            severity="warning",
            summary="Custom",
            description="Custom alert",
        )
        manager.add_alert_rule(rule)
        assert manager.get_alert_count() == initial + 1

    def test_add_invalid_alert_rule_raises(self):
        manager = self._make_manager()
        rule = PrometheusAlertRule(
            name="",
            expr="",
            severity="invalid",
            summary="",
            description="",
        )
        with pytest.raises(ValueError):
            manager.add_alert_rule(rule)

    def test_add_slo_increments_count(self):
        manager = self._make_manager()
        slo = SLODefinition(
            service_name="api",
            slo_name="availability",
            target=0.999,
            window_days=28,
            metric_expr="sum(rate(errors[5m]))",
        )
        manager.add_slo(slo)
        assert manager.get_slo_count() == 1

    def test_add_invalid_slo_raises(self):
        manager = self._make_manager()
        slo = SLODefinition(
            service_name="api",
            slo_name="test",
            target=2.0,
            window_days=99,
            metric_expr="metric",
        )
        with pytest.raises(ValueError):
            manager.add_slo(slo)

    def test_generate_prometheus_rules_yaml_is_valid_json(self):
        manager = self._make_manager()
        yaml_str = manager.generate_prometheus_rules_yaml()
        data = json.loads(yaml_str)
        assert data["kind"] == "PrometheusRule"

    def test_prometheus_rules_contain_default_alerts(self):
        manager = self._make_manager()
        data = json.loads(manager.generate_prometheus_rules_yaml())
        rules = data["spec"]["groups"][0]["rules"]
        rule_names = [r["alert"] for r in rules]
        assert "GKENodeNotReady" in rule_names
        assert "GKEPodCrashLooping" in rule_names
        assert "SLOBurnRateHigh" in rule_names

    def test_generate_grafana_dashboard_structure(self):
        manager = self._make_manager()
        dash = manager.generate_grafana_dashboard("GKE Platform Dashboard")
        assert dash["title"] == "GKE Platform Dashboard"
        assert "panels" in dash
        assert len(dash["panels"]) >= 4

    def test_grafana_dashboard_has_templating(self):
        manager = self._make_manager()
        dash = manager.generate_grafana_dashboard("Test")
        assert "templating" in dash

    def test_cloud_monitoring_alert_policy_structure(self):
        manager = self._make_manager()
        policy = manager.generate_cloud_monitoring_alert_policy(
            policy_name="High CPU",
            metric_type="kubernetes.io/container/cpu/core_usage_time",
            threshold=0.9,
        )
        assert policy["displayName"] == "High CPU"
        assert "conditions" in policy
        assert policy["enabled"] is True

    def test_cloud_monitoring_alert_with_notification_channels(self):
        manager = self._make_manager()
        policy = manager.generate_cloud_monitoring_alert_policy(
            policy_name="Test",
            metric_type="metric",
            threshold=1.0,
            notification_channels=["projects/p/notificationChannels/123"],
        )
        assert len(policy["notificationChannels"]) == 1

    def test_slo_summary_returns_list(self):
        manager = self._make_manager()
        manager.add_slo(SLODefinition(
            service_name="svc", slo_name="avail",
            target=0.99, window_days=7, metric_expr="metric",
        ))
        summary = manager.get_slo_summary()
        assert isinstance(summary, list)
        assert len(summary) == 1

    def test_add_dashboard_panel(self):
        manager = self._make_manager()
        panel = GrafanaDashboardPanel(
            title="Custom Panel",
            panel_type="timeseries",
            query="custom_metric",
        )
        manager.add_dashboard_panel(panel)
        dash = manager.generate_grafana_dashboard("Test")
        panel_titles = [p["title"] for p in dash["panels"]]
        assert "Custom Panel" in panel_titles
