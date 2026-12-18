"""Pydantic v2 request, response, and WebSocket contracts matching ARCHITECTURE_CONTRACT.md."""
from __future__ import annotations

import ipaddress
import math
from typing import Any, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

AttackLabel = Literal[
    "bruteforce",
    "scan",
    "slowloris",
    "synflood",
    "udpflood",
    "webattack",
]
VALID_ATTACK_LABELS = frozenset(
    {"bruteforce", "scan", "slowloris", "synflood", "udpflood", "webattack"}
)


def _validate_ip_str(value: Any, field_name: str) -> str:
    text = str(value or "").strip()
    try:
        return str(ipaddress.ip_address(text))
    except ValueError as exc:
        raise ValueError(f"{field_name} must be a valid IPv4/IPv6 address: {value!r}") from exc


class AlertSchema(BaseModel):
    """Strict 8-key canonical Alert JSON (Phase 5 / detect_core.make_alert)."""

    model_config = ConfigDict(extra="forbid")

    time: str = Field(..., min_length=1, max_length=32)
    attacker_ip: str
    victim_ip: str
    dst_port: int = Field(..., ge=0, le=65535)
    label: AttackLabel
    confidence: float = Field(..., ge=0.0, le=1.0)
    predict_ms: float = Field(..., ge=0.0)
    delay_s: float = Field(..., ge=0.0)

    @field_validator("time", mode="before")
    @classmethod
    def _non_blank_time(cls, value: Any) -> str:
        text = str(value or "").strip()
        if not text:
            raise ValueError("time must not be blank")
        return text

    @field_validator("attacker_ip", mode="before")
    @classmethod
    def _valid_attacker_ip(cls, value: Any) -> str:
        return _validate_ip_str(value, "attacker_ip")

    @field_validator("victim_ip", mode="before")
    @classmethod
    def _valid_victim_ip(cls, value: Any) -> str:
        return _validate_ip_str(value, "victim_ip")

    @field_validator("confidence", "predict_ms", "delay_s", mode="after")
    @classmethod
    def _finite_float(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("numeric alert metric must be finite")
        return value

    @field_validator("label", mode="before")
    @classmethod
    def _reject_normal_label(cls, value: Any) -> str:
        text = str(value).strip().lower()
        if text == "normal":
            raise ValueError("Alert label must never be 'normal'")
        if text not in VALID_ATTACK_LABELS:
            raise ValueError(f"Unsupported attack label: {value!r}")
        return text


class StatsSchema(BaseModel):
    total_flows: int = 0
    total_alerts: int = 0
    malicious_flows: int = 0
    normal_flows: int = 0
    avg_predict_ms: float = 0.0


class ProgressSchema(BaseModel):
    processed_flows: int = 0
    total_flows: int = 0
    percent: float = 0.0
    state: str = "idle"


class IncidentSchema(BaseModel):
    attacker_ip: str
    first_seen: str
    last_seen: str
    attacks: str
    flows: int
    distinct_ports: int
    victims: int


class WsEnvelope(BaseModel):
    type: Literal["snapshot", "alert", "status", "heartbeat", "error"]
    source: Literal["simulated_live", "live_vm", "simulation"]
    alert: Optional[AlertSchema] = None
    terminal_line: Optional[str] = None
    stats: StatsSchema
    progress: Optional[ProgressSchema] = None
    incidents: list[IncidentSchema] = Field(default_factory=list)
    meta: Optional[dict[str, Any]] = None


class HealthResponse(BaseModel):
    status: str
    model_loaded: bool
    model_version: str
    features_count: int
    classes: list[str]
    thresholds: dict[str, int]
    datasets_available: list[str]
    llm_configured: bool
    llm_provider: str
    active_live_source: Optional[str] = None
    active_simulation_state: str = "idle"


class LiveStartRequest(BaseModel):
    scenario: Literal["lab_attack", "real_benign"] = "lab_attack"
    dataset_id: Optional[str] = None
    round_filter: Optional[int] = None
    split_filter: Optional[str] = None
    mode: Literal["hybrid", "ml_only"] = "hybrid"
    speed: float = Field(default=2.0, ge=0.0)
    flows_per_sec: float = Field(default=10.0, gt=0.0)
    max_flows: Optional[int] = Field(default=500, ge=1)
    replace: bool = False


class LiveStatusResponse(BaseModel):
    running: bool
    source: Optional[Literal["simulated_live", "live_vm"]] = None
    scenario: Optional[str] = None
    interface: Optional[str] = None
    mode: Optional[str] = None
    stats: StatsSchema
    progress: Optional[ProgressSchema] = None
    vm_last_heartbeat: Optional[str] = None


class LiveIngestRequest(BaseModel):
    interface: str = Field(default="enp0s8", min_length=1, max_length=32)
    total_flows_seen: Optional[int] = Field(default=None, ge=0)
    alerts: list[AlertSchema] = Field(default_factory=list, max_length=1000)
    flow_features: Optional[list[dict[str, Any]]] = Field(default=None, max_length=1000)


class LiveIngestResponse(BaseModel):
    accepted: int
    total_alerts: int
    incidents_count: int


class LiveAlertItem(BaseModel):
    flow_id: str
    source: str
    alert: AlertSchema
    terminal_line: str
    rule_fired: Optional[bool] = None
    ml_label: Optional[str] = None
    interface: Optional[str] = None


class LiveAlertsResponse(BaseModel):
    alerts: list[LiveAlertItem]
    total: int


class LiveIncidentsResponse(BaseModel):
    incidents: list[IncidentSchema]
    total_incidents: int


class SimulationDatasetInfo(BaseModel):
    dataset_id: str
    title: str
    rows: int
    rounds: list[int]
    splits: list[str]
    has_timestamps: bool
    recommended_filter: dict[str, Any]
    description: str


class SimulationStartRequest(BaseModel):
    dataset_id: str = "all_flows_v4.csv"
    split_filter: Optional[str] = "test_unseen"
    round_filter: Optional[int] = None
    mode: Literal["hybrid", "ml_only"] = "hybrid"
    speed: float = Field(default=10.0, ge=0.0)
    max_flows: Optional[int] = Field(default=1000, ge=1)


class SimulationStatusResponse(BaseModel):
    state: Literal["idle", "running", "paused", "completed", "stopped", "error"]
    dataset_id: Optional[str] = None
    mode: str = "hybrid"
    speed: float = 10.0
    stats: StatsSchema
    progress: ProgressSchema
    incidents: list[IncidentSchema] = Field(default_factory=list)
    error: Optional[str] = None


class InvestigateRequest(BaseModel):
    flow_id: Optional[str] = Field(default=None, max_length=128)
    attacker_ip: Optional[str] = None
    alert: Optional[AlertSchema] = None

    @field_validator("attacker_ip", mode="before")
    @classmethod
    def _valid_optional_ip(cls, value: Any) -> Optional[str]:
        if value is None:
            return None
        text = str(value).strip()
        if not text:
            return None
        return _validate_ip_str(text, "attacker_ip")


class InvestigateResponse(BaseModel):
    investigation_id: str
    created_at: str
    attacker_ip: str
    label: str
    severity: str
    severity_validated: bool
    provider_used: str
    summary: str
    why_it_fired: str
    recommended_action: str
    mock_block_rule: str
    tool_trace: list[dict[str, Any]]
    status: str = "pending_approval"


class DecisionRequest(BaseModel):
    investigation_id: str
    decision: Literal["approve", "dismiss"]
    analyst: str
    note: Optional[str] = ""


class AuditLogEntry(BaseModel):
    audit_id: str
    investigation_id: str
    timestamp: str
    decision: Literal["approve", "dismiss"]
    analyst: str
    note: str = ""
    attacker_ip: str
    label: str
    severity: str
    mock_block_rule: str
    executed: bool = False
