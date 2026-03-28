"""
GCP Observability Stack module.
Configures Prometheus, Grafana, Cloud Monitoring, and Cloud Logging
for GKE workloads. Generates alert rules, dashboard configs,
and SLO definitions for platform reliability.
"""
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any
import json


@dataclass
class PrometheusAlertRule:
    name: str
    expr: str
    severity: str
    summary: str
    description: str
    duration: str = "5m"
    labels: Dict[str, str] = field(default_factory=dict)
    annotations: Dict[str, str] = field(default_factory=dict)

    VALID_SEVERITIES = ("critical", "warning", "info")

    def validate(self) -> List[str]:
        errors = []
        if not self.name:
            errors.append("Alert name is required")
        if not self.expr:
            errors.append("Alert expression is required")
        if self.severity not in self.VALID_SEVERITIES:
            errors.append(f"Severity must be one of {self.VALID_SEVERITIES}")
        if not self.summary:
            errors.append("Alert summary is required")
        return errors

    def to_dict(self) -> Dict[str, Any]:
        return {
            "alert": self.name,
            "expr": self.expr,
            "for": self.duration,
            "labels": {
                "severity": self.severity,
                **self.labels,
            },
            "annotations": {
                "summary": self.summary,
                "description": self.description,
                **self.annotations,
            },
        }


@dataclass
class SLODefinition:
    service_name: str
    slo_name: str
    target: float
    window_days: int
    metric_expr: str
    alerting_burn_rate: float = 14.4

    def validate(self) -> List[str]:
        errors = []
        if not (0 < self.target <= 1.0):
            errors.append(f"SLO target must be between 0 and 1.0, got {self.target}")
        if self.window_days not in (7, 14, 28, 30):
            errors.append(f"SLO window must be 7, 14, 28, or 30 days, got {self.window_days}")
        if self.alerting_burn_rate <= 0:
            errors.append("alerting_burn_rate must be positive")
        return errors

    def get_error_budget_minutes(self) -> float:
        total_minutes = self.window_days * 24 * 60
        return round(total_minutes * (1 - self.target), 2)

    def get_burn_rate_alert_expr(self) -> str:
        window_seconds = self.window_days * 24 * 3600
        return (
            f"({self.metric_expr}[{self.window_days}d] / {window_seconds}) "
            f"> {self.alerting_burn_rate} * (1 - {self.target})"
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "service": self.service_name,
            "slo": self.slo_name,
            "target": self.target,
            "window_days": self.window_days,
            "error_budget_minutes": self.get_error_budget_minutes(),
            "burn_rate_alert_expr": self.get_burn_rate_alert_expr(),
        }


@dataclass
class GrafanaDashboardPanel:
    title: str
    panel_type: str
    query: str
    unit: str = "short"
    grid_pos: Dict[str, int] = field(default_factory=lambda: {"x": 0, "y": 0, "w": 12, "h": 8})
    thresholds: List[Dict[str, Any]] = field(default_factory=list)

    VALID_TYPES = ("graph", "stat", "gauge", "table", "timeseries", "heatmap")

    def validate(self) -> List[str]:
        errors = []
        if not self.title:
            errors.append("Panel title is required")
        if self.panel_type not in self.VALID_TYPES:
            errors.append(f"Panel type must be one of {self.VALID_TYPES}")
        if not self.query:
            errors.append("Panel query is required")
        return errors

    def to_dict(self) -> Dict[str, Any]:
        return {
            "title": self.title,
            "type": self.panel_type,
            "targets": [{"expr": self.query, "legendFormat": "{{instance}}"}],
            "fieldConfig": {
                "defaults": {
                    "unit": self.unit,
                    "thresholds": {"steps": self.thresholds} if self.thresholds else {},
                }
            },
            "gridPos": self.grid_pos,
        }


class ObservabilityStackManager:
    """Manages Prometheus, Grafana, and Cloud Monitoring configuration for GKE."""

    def __init__(self, cluster_name: str, project_id: str, environment: str):
        self.cluster_name = cluster_name
        self.project_id = project_id
        self.environment = environment
        self._alert_rules: List[PrometheusAlertRule] = []
        self._slos: List[SLODefinition] = []
        self._dashboard_panels: List[GrafanaDashboardPanel] = []

    def add_alert_rule(self, rule: PrometheusAlertRule) -> "ObservabilityStackManager":
        errors = rule.validate()
        if errors:
            raise ValueError(f"Invalid alert rule: {errors}")
        self._alert_rules.append(rule)
        return self

    def add_slo(self, slo: SLODefinition) -> "ObservabilityStackManager":
        errors = slo.validate()
        if errors:
            raise ValueError(f"Invalid SLO: {errors}")
        self._slos.append(slo)
        return self

    def add_dashboard_panel(self, panel: GrafanaDashboardPanel) -> "ObservabilityStackManager":
        errors = panel.validate()
        if errors:
            raise ValueError(f"Invalid dashboard panel: {errors}")
        self._dashboard_panels.append(panel)
        return self

    def get_default_gke_alerts(self) -> List[PrometheusAlertRule]:
        return [
            PrometheusAlertRule(
                name="GKENodeNotReady",
                expr='kube_node_status_condition{condition="Ready",status="true"} == 0',
                severity="critical",
                summary="GKE node not ready",
                description="Node {{ $labels.node }} has been not ready for more than 5 minutes.",
                duration="5m",
            ),
            PrometheusAlertRule(
                name="GKEPodCrashLooping",
                expr="rate(kube_pod_container_status_restarts_total[15m]) * 60 * 5 > 5",
                severity="warning",
                summary="Pod is crash looping",
                description="Pod {{ $labels.namespace }}/{{ $labels.pod }} is restarting frequently.",
                duration="5m",
            ),
            PrometheusAlertRule(
                name="GKEHighCPUUsage",
                expr='(sum(rate(container_cpu_usage_seconds_total{container!=""}[5m])) by (pod, namespace) / sum(kube_pod_container_resource_limits{resource="cpu"}) by (pod, namespace)) > 0.9',
                severity="warning",
                summary="High CPU usage on pod",
                description="Pod {{ $labels.namespace }}/{{ $labels.pod }} CPU usage is above 90%.",
                duration="10m",
            ),
            PrometheusAlertRule(
                name="GKEHighMemoryUsage",
                expr='(sum(container_memory_working_set_bytes{container!=""}) by (pod, namespace) / sum(kube_pod_container_resource_limits{resource="memory"}) by (pod, namespace)) > 0.9',
                severity="warning",
                summary="High memory usage on pod",
                description="Pod {{ $labels.namespace }}/{{ $labels.pod }} memory usage is above 90%.",
                duration="10m",
            ),
            PrometheusAlertRule(
                name="SLOBurnRateHigh",
                expr="job:slo_errors:rate1h > 14.4 * (1 - 0.999)",
                severity="critical",
                summary="SLO error budget burning too fast",
                description="Error budget is being consumed at {{ $value }}x the allowed burn rate.",
                duration="2m",
            ),
        ]

    def generate_prometheus_rules_yaml(self) -> str:
        all_rules = self.get_default_gke_alerts() + self._alert_rules
        rules_list = [r.to_dict() for r in all_rules]
        return json.dumps({
            "apiVersion": "monitoring.coreos.com/v1",
            "kind": "PrometheusRule",
            "metadata": {
                "name": f"{self.cluster_name}-alerts",
                "namespace": "monitoring",
                "labels": {
                    "app": "kube-prometheus-stack",
                    "cluster": self.cluster_name,
                    "environment": self.environment,
                },
            },
            "spec": {
                "groups": [
                    {
                        "name": f"{self.cluster_name}.rules",
                        "rules": rules_list,
                    }
                ]
            },
        }, indent=2)

    def generate_grafana_dashboard(self, title: str) -> Dict[str, Any]:
        default_panels = [
            GrafanaDashboardPanel(
                title="Cluster CPU Usage",
                panel_type="timeseries",
                query='sum(rate(container_cpu_usage_seconds_total{container!=""}[5m])) by (namespace)',
                unit="percentunit",
                grid_pos={"x": 0, "y": 0, "w": 12, "h": 8},
            ),
            GrafanaDashboardPanel(
                title="Cluster Memory Usage",
                panel_type="timeseries",
                query='sum(container_memory_working_set_bytes{container!=""}) by (namespace)',
                unit="bytes",
                grid_pos={"x": 12, "y": 0, "w": 12, "h": 8},
            ),
            GrafanaDashboardPanel(
                title="Pod Restart Rate",
                panel_type="stat",
                query="sum(rate(kube_pod_container_status_restarts_total[15m])) by (pod)",
                unit="short",
                grid_pos={"x": 0, "y": 8, "w": 6, "h": 4},
            ),
            GrafanaDashboardPanel(
                title="Node Ready Status",
                panel_type="gauge",
                query='sum(kube_node_status_condition{condition="Ready",status="true"})',
                unit="short",
                grid_pos={"x": 6, "y": 8, "w": 6, "h": 4},
                thresholds=[
                    {"color": "red", "value": 0},
                    {"color": "yellow", "value": 1},
                    {"color": "green", "value": 3},
                ],
            ),
        ]
        all_panels = default_panels + self._dashboard_panels
        return {
            "title": title,
            "uid": f"{self.cluster_name}-dashboard",
            "tags": [self.environment, "gke", "platform"],
            "timezone": "UTC",
            "panels": [p.to_dict() for p in all_panels],
            "templating": {
                "list": [
                    {
                        "name": "namespace",
                        "type": "query",
                        "query": "label_values(kube_pod_info, namespace)",
                    }
                ]
            },
        }

    def generate_cloud_monitoring_alert_policy(
        self,
        policy_name: str,
        metric_type: str,
        threshold: float,
        comparison: str = "COMPARISON_GT",
        notification_channels: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        return {
            "displayName": policy_name,
            "conditions": [
                {
                    "displayName": f"{policy_name} condition",
                    "conditionThreshold": {
                        "filter": f'metric.type="{metric_type}" resource.type="k8s_cluster"',
                        "comparison": comparison,
                        "thresholdValue": threshold,
                        "duration": "300s",
                        "aggregations": [
                            {
                                "alignmentPeriod": "60s",
                                "perSeriesAligner": "ALIGN_RATE",
                                "crossSeriesReducer": "REDUCE_SUM",
                            }
                        ],
                    },
                }
            ],
            "notificationChannels": notification_channels or [],
            "combiner": "OR",
            "enabled": True,
        }

    def get_slo_summary(self) -> List[Dict[str, Any]]:
        return [slo.to_dict() for slo in self._slos]

    def get_alert_count(self) -> int:
        return len(self.get_default_gke_alerts()) + len(self._alert_rules)

    def get_slo_count(self) -> int:
        return len(self._slos)
