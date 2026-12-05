from __future__ import annotations

from enum import Enum
from typing import Any, Literal
from pydantic import BaseModel, Field


class NodeType(str, Enum):
    CORE = "core"
    AGGREGATION = "aggregation"
    TOWER = "tower"


class Region(str, Enum):
    DOWNTOWN = "Downtown"
    TECH_PARK = "TechPark"
    RESIDENTIAL_NORTH = "ResidentialNorth"
    HARBOR_EAST = "HarborEast"


class FaultType(str, Enum):
    FIBER_DEGRADATION = "fiber_degradation"
    BACKHAUL_CONGESTION = "backhaul_congestion"
    EQUIPMENT_FAULT = "equipment_fault"
    TRAFFIC_SURGE = "traffic_surge"


class AgentState(str, Enum):
    TRIAGING = "TRIAGING"
    INVESTIGATING = "INVESTIGATING"
    HYPOTHESIZING = "HYPOTHESIZING"
    SIMULATING_FIX = "SIMULATING_FIX"
    VERIFYING = "VERIFYING"
    RESOLVED = "RESOLVED"
    ESCALATED = "ESCALATED"


class ExecutionStatus(str, Enum):
    RUNNING = "RUNNING"
    PAUSED_RATE_LIMITED = "PAUSED_RATE_LIMITED"
    PROVIDER_ERROR = "PROVIDER_ERROR"
    COMPLETED = "COMPLETED"


class IncidentDisposition(str, Enum):
    UNRESOLVED = "UNRESOLVED"
    RESOLVED = "RESOLVED"
    ESCALATED = "ESCALATED"


class NetworkNode(BaseModel):
    id: str
    name: str
    node_type: NodeType
    region: Region
    lat: float
    lon: float
    capacity_mbps: float
    parent_id: str | None = None
    backup_parent_id: str | None = None
    profile: Literal["urban_commercial", "residential", "tech_campus", "industrial"] = "urban_commercial"


class NetworkLink(BaseModel):
    id: str
    source_id: str
    target_id: str
    capacity_mbps: float
    base_latency_ms: float
    is_backup: bool = False
    active: bool = True


class KPIRecord(BaseModel):
    tick: int
    timestamp: str
    node_id: str
    traffic_mbps: float
    throughput_mbps: float
    prb_utilization: float
    latency_ms: float
    packet_loss_pct: float
    sinr_db: float
    cqi: float


class FaultEvent(BaseModel):
    fault_id: str
    fault_type: FaultType
    target_id: str  # node_id or link_id
    target_kind: Literal["node", "link"]
    severity: float = Field(ge=0.1, le=1.0)
    start_tick: int
    end_tick: int | None = None
    description: str
    affected_node_ids: list[str] = Field(default_factory=list)


class AnomalyRecord(BaseModel):
    node_id: str
    node_type: NodeType
    region: Region
    tick: int
    timestamp: str
    metric: str
    observed_value: float
    baseline_mean: float
    baseline_std: float
    z_score: float
    severity: Literal["low", "medium", "high", "critical"]
    confidence: float
    pattern: Literal["spike", "gradual_degradation", "congestion", "outage_risk"]


class RootCauseHypothesis(BaseModel):
    root_cause_id: str
    root_cause_kind: Literal["node", "link"]
    fault_type_guess: str
    confidence: float
    suppressed_symptom_count: int
    affected_nodes: list[str]
    evidence: list[str]
    uncertainty_notes: list[str]


class RemediationAction(BaseModel):
    action_id: str
    action_type: Literal["reroute_backup_link", "rebalance_capacity", "reset_radio_unit", "throttle_non_critical"]
    target_id: str
    description: str
    predicted_impact_score: float


class RemediationAssessment(BaseModel):
    action_id: str
    action_type: Literal["reroute_backup_link"]
    target_id: str
    selected_backup_path: list[str] = Field(default_factory=list)
    backup_link_id: str | None = None
    current_capacity_mbps: float | None = None
    current_traffic_load_mbps: float | None = None
    available_capacity_mbps: float | None = None
    additional_rerouted_load_mbps: float | None = None
    projected_traffic_load_mbps: float | None = None
    remaining_capacity_mbps: float | None = None
    current_utilization_pct: float | None = None
    projected_utilization_pct: float | None = None
    capacity_status: Literal["FEASIBLE", "CAPACITY_LIMITED", "INSUFFICIENT_DATA"]
    capacity_data_status: Literal["AVAILABLE", "CAPACITY_DATA_UNAVAILABLE"]
    secondary_impact_status: Literal["CLEAR", "SECONDARY_IMPACT_DETECTED", "INSUFFICIENT_DATA"]
    overall_status: Literal[
        "FEASIBLE", "CAPACITY_LIMITED", "SECONDARY_IMPACT_DETECTED", "INSUFFICIENT_DATA"
    ]
    feasible: bool
    reason: str | None = None
    core_link_utilization: list[dict[str, Any]] = Field(default_factory=list)
    secondary_impacts: list[dict[str, Any]] = Field(default_factory=list)
    downstream_impacts: list[dict[str, Any]] = Field(default_factory=list)


class VerificationResult(BaseModel):
    action_id: str
    verified: bool
    before_avg_latency_ms: float
    after_avg_latency_ms: float
    before_avg_loss_pct: float
    after_avg_loss_pct: float
    before_anomaly_count: int
    after_anomaly_count: int
    recovery_pct: float
    summary: str
    verification_steps: int = 0
    sampled_metrics: list[dict[str, float]] = Field(default_factory=list)
    secondary_path_max_utilization_pct: float = 0.0
    acceptance_criteria: list[str] = Field(default_factory=list)


class AgentToolCall(BaseModel):
    step: int
    state: AgentState
    tool_name: str
    arguments: dict[str, Any]
    result_summary: str
    duration_ms: float


class InvestigationReport(BaseModel):
    investigation_id: str
    state: AgentState
    execution_status: ExecutionStatus = ExecutionStatus.COMPLETED
    disposition: IncidentDisposition = IncidentDisposition.UNRESOLVED
    mode: str
    model_name: str = "none"
    started_at: str
    completed_at: str
    active_anomaly_count: int
    alarm_compression_ratio: float
    hypothesis: RootCauseHypothesis | None = None
    candidate_actions: list[RemediationAction] = Field(default_factory=list)
    selected_action: RemediationAction | None = None
    counterfactual_assessment: RemediationAssessment | None = None
    verification: VerificationResult | None = None
    tool_calls: list[AgentToolCall] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    rate_limit_info: dict[str, Any] | None = None
    token_usage: dict[str, int] = Field(default_factory=dict)
    preserved_messages: list[dict[str, Any]] = Field(default_factory=list)
