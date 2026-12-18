"""Unit and integration tests for Agentic AI Triage tools, guardrails, and endpoints."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pandas as pd
import pytest

from app.core.state import runtime_state
from app.core.v2_bridge import DATA_FLOWS_DIR, detect_core, get_model_bundle
from app.routers import agent as agent_router
from app.services.agent_service import AgentService, agent_service, validate_severity
from app.services.agent_tools import explain_flow, get_incident, query_flows


def _build_agent_test_app() -> FastAPI:
    app = FastAPI(title="CyberSentinel Agent Test App")
    app.include_router(agent_router.router)
    return app


@pytest.fixture()
def agent_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    for var in (
        "CYBERSENTINEL_LLM_PROVIDER",
        "GEMINI_API_KEY",
        "GROQ_API_KEY",
        "ANTHROPIC_API_KEY",
        "OPENAI_API_KEY",
    ):
        monkeypatch.delenv(var, raising=False)

    audit_path = tmp_path / "triage_audit.jsonl"
    agent_service.reset_state(audit_log_path=audit_path)
    app = _build_agent_test_app()
    with TestClient(app) as client:
        yield client, audit_path
    agent_service.reset_state()


def _load_real_attack_row(target_label: str) -> dict[str, Any]:
    df = pd.read_csv(DATA_FLOWS_DIR / "all_flows_v4.csv")
    sub = df[(df["split"] == "test_unseen") & (df["label"] == target_label)]
    assert not sub.empty, f"Expected test_unseen rows for {target_label}"
    if target_label == "scan":
        rule_rows = sub[sub["win_dst_ports_10s"] >= detect_core.SCAN_MIN_PORTS]
        if not rule_rows.empty:
            return rule_rows.iloc[0].to_dict()
    if target_label == "synflood":
        rule_rows = sub[
            (sub["win_half_open_10s"] >= detect_core.FLOOD_MIN_HALFOPEN)
            & (sub["win_dst_ports_10s"] <= detect_core.FLOOD_MAX_PORTS)
        ]
        if not rule_rows.empty:
            return rule_rows.iloc[0].to_dict()
    return sub.iloc[0].to_dict()


# ----------------------------------------------------------------------
# Grounded Tool Tests
# ----------------------------------------------------------------------


def test_get_incident_runtime_vs_dataset_vs_unknown():
    # Dataset fallback when runtime is empty
    ds_inc = get_incident("10.10.10.1")
    assert ds_inc["found"] is True
    assert ds_inc["data_source"] == "dataset_reference"
    assert ds_inc["flows"] > 0
    assert "scan" in ds_inc["attacks"]

    # Unknown IP -> insufficient_data
    unknown_inc = get_incident("203.0.113.99")
    assert unknown_inc["found"] is False
    assert unknown_inc["data_source"] == "insufficient_data"
    assert unknown_inc["flows"] == 0

    # Runtime hit takes priority
    alert = {
        "time": "14:03:21",
        "attacker_ip": "10.10.10.99",
        "victim_ip": "10.10.10.2",
        "dst_port": 22,
        "label": "bruteforce",
        "confidence": 0.991,
        "predict_ms": 0.55,
        "delay_s": 0.0,
    }
    runtime_state.record_sim_alert(alert=alert, flow_id="sim-test-1")
    rt_inc = get_incident("10.10.10.99")
    assert rt_inc["found"] is True
    assert rt_inc["data_source"] == "runtime"
    assert rt_inc["flows"] == 1
    assert rt_inc["attacks"] == "bruteforce"


def test_query_flows_runtime_dataset_and_insufficient_data():
    # Dataset fallback
    ds_flows = query_flows(src_ip="10.10.10.1", label="scan", limit=4)
    assert ds_flows["data_source"] == "dataset_reference"
    assert ds_flows["matched"] > 0
    assert len(ds_flows["flows"]) == 4
    assert all(f["label"] == "scan" for f in ds_flows["flows"])

    # Runtime match with label and dst_port filtering
    runtime_state.record_sim_alert(
        alert={
            "time": "14:05:00",
            "attacker_ip": "10.10.10.50",
            "victim_ip": "10.10.10.2",
            "dst_port": 80,
            "label": "webattack",
            "confidence": 0.94,
            "predict_ms": 0.61,
            "delay_s": 0.0,
        },
        flow_id="sim-rt-80",
        flow_features={"win_dst_ports_10s": 1.0, "win_half_open_10s": 0.0},
    )
    rt_flows = query_flows(src_ip="10.10.10.50", label="webattack", dst_port=80, limit=5)
    assert rt_flows["data_source"] == "runtime"
    assert rt_flows["matched"] == 1
    assert rt_flows["sample_ports"] == [80]
    assert rt_flows["flows"][0]["flow_id"] == "sim-rt-80"

    # Unknown IP -> insufficient data
    empty = query_flows(src_ip="203.0.113.99", limit=5)
    assert empty["matched"] == 0
    assert empty["flows"] == []
    assert empty["data_source"] == "insufficient_data"
    assert "insufficient data" in empty["note"].lower()


def test_explain_flow_grounded_features_and_insufficient_fallback():
    row = _load_real_attack_row("scan")
    _, feat_order, _ = get_model_bundle()
    features = {f: float(row[f]) for f in feat_order}

    alert = {
        "time": "14:10:00",
        "attacker_ip": str(row["src_ip"]),
        "victim_ip": str(row["dst_ip"]),
        "dst_port": int(row["dst_port"]),
        "label": "scan",
        "confidence": 0.983,
        "predict_ms": 0.62,
        "delay_s": 0.0,
    }
    runtime_state.record_sim_alert(
        alert=alert,
        flow_id="sim-scan-01",
        flow_features=features,
        rule_fired=True,
        ml_label="normal",
    )

    exp = explain_flow(flow_id="sim-scan-01")
    assert exp["features_available"] is True
    assert exp["data_source"] == "runtime"
    assert exp["model_features_inspected"] == 22
    assert exp["rule_fired"] is True
    assert exp["rule_label"] == "scan"
    assert "SCAN_MIN_PORTS=50" in exp["rule_reason"]
    assert len(exp["top_features"]) > 0
    assert exp["top_features"][0]["feature"] == "win_dst_ports_10s"
    assert exp["top_features"][0]["value"] == float(row["win_dst_ports_10s"])
    assert exp["top_features"][0]["normal_median"] == 2.0

    # Unknown flow_id with no features -> insufficient feature data (never invents values)
    missing = explain_flow(flow_id="nonexistent-flow-999")
    assert missing["features_available"] is False
    assert missing["data_source"] == "insufficient_feature_data"
    assert missing["top_features"] == []


# ----------------------------------------------------------------------
# Guardrail Tests
# ----------------------------------------------------------------------


def test_severity_consistency_guardrail():
    # Floods cannot be downgraded to low when confirmed / high-confidence / multi-flow
    sev, validated = validate_severity(
        "low", label="synflood", confidence=0.92, flow_count=5, rule_fired=True
    )
    assert validated is True
    assert sev == "high"

    sev_udp, validated_udp = validate_severity(
        "low", label="udpflood", confidence=0.99, flow_count=3
    )
    assert validated_udp is True
    assert sev_udp == "high"

    # Rule-confirmed scan cannot be downgraded to low or medium
    sev_scan, validated_scan = validate_severity(
        "low", label="scan", confidence=0.85, flow_count=10, distinct_ports=54, rule_fired=True
    )
    assert validated_scan is True
    assert sev_scan == "high"

    # Attack classes like bruteforce/slowloris/webattack cannot be downgraded to low
    for cls in ("bruteforce", "slowloris", "webattack"):
        sev_cls, ok = validate_severity("low", label=cls, confidence=0.8, flow_count=2)
        assert ok is True
        assert sev_cls in ("medium", "high")


# ----------------------------------------------------------------------
# Router & End-to-End Workflow Tests
# ----------------------------------------------------------------------


def test_agent_status_and_sample_alerts_seeding(agent_client):
    client, _ = agent_client

    status_resp = client.get("/api/agent/status")
    assert status_resp.status_code == 200
    status_data = status_resp.json()
    assert status_data["framework"] == "custom_tool_loop"
    assert status_data["llm_enabled"] is False
    assert status_data["provider"] == "deterministic_fallback"
    assert status_data["tools"] == ["get_incident", "query_flows", "explain_flow"]
    assert len(status_data["guardrails"]) >= 4

    # Empty runtime -> seeds 6 sample alerts from test_unseen
    alerts_resp = client.get("/api/agent/alerts")
    assert alerts_resp.status_code == 200
    alerts_data = alerts_resp.json()
    assert alerts_data["origin"] == "sample"
    assert alerts_data["total"] == 6
    labels = {item["alert"]["label"] for item in alerts_data["alerts"]}
    assert labels == {"synflood", "scan", "bruteforce", "slowloris", "udpflood", "webattack"}
    assert all(item["origin"] == "sample" for item in alerts_data["alerts"])


def test_investigate_deterministic_fallback_and_decision_persistence(agent_client):
    client, audit_path = agent_client

    # Pick a seeded sample scan alert so flow_id resolves its 22 features
    alerts_data = client.get("/api/agent/alerts").json()
    scan_sample = next(a for a in alerts_data["alerts"] if a["alert"]["label"] == "scan")

    inv_resp = client.post(
        "/api/agent/investigate",
        json={
            "flow_id": scan_sample["flow_id"],
            "attacker_ip": scan_sample["alert"]["attacker_ip"],
            "alert": scan_sample["alert"],
        },
    )
    assert inv_resp.status_code == 200
    inv = inv_resp.json()
    assert inv["status"] == "pending_approval"
    assert inv["provider_used"] == "deterministic_fallback"
    assert inv["severity_validated"] is True
    assert inv["severity"] == "high"
    assert "# MOCK ONLY (NOT EXECUTED)" in inv["mock_block_rule"]
    assert [step["tool"] for step in inv["tool_trace"]] == [
        "get_incident",
        "query_flows",
        "explain_flow",
    ]
    assert inv["tool_trace"][2]["output"]["features_available"] is True

    # Approve decision -> persisted to JSONL, executed=False
    dec_approve = client.post(
        "/api/agent/decision",
        json={
            "investigation_id": inv["investigation_id"],
            "decision": "approve",
            "analyst": "prathamesh",
            "note": "Confirmed scan in test_unseen.",
        },
    )
    assert dec_approve.status_code == 200
    approved_entry = dec_approve.json()
    assert approved_entry["decision"] == "approve"
    assert approved_entry["executed"] is False
    assert approved_entry["analyst"] == "prathamesh"
    assert "# MOCK ONLY (NOT EXECUTED)" in approved_entry["mock_block_rule"]

    # Investigate a second alert and dismiss it
    brute_sample = next(a for a in alerts_data["alerts"] if a["alert"]["label"] == "bruteforce")
    inv2 = client.post(
        "/api/agent/investigate",
        json={
            "flow_id": brute_sample["flow_id"],
            "attacker_ip": brute_sample["alert"]["attacker_ip"],
            "alert": brute_sample["alert"],
        },
    ).json()

    dec_dismiss = client.post(
        "/api/agent/decision",
        json={
            "investigation_id": inv2["investigation_id"],
            "decision": "dismiss",
            "analyst": "prathamesh",
            "note": "Lab verification dismissal.",
        },
    )
    assert dec_dismiss.status_code == 200
    dismissed_entry = dec_dismiss.json()
    assert dismissed_entry["decision"] == "dismiss"
    assert dismissed_entry["executed"] is False

    # Verify JSONL persistence and GET /api/agent/audit-log
    assert audit_path.is_file()
    lines = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) == 2
    assert all(line["executed"] is False for line in lines)

    audit_resp = client.get("/api/agent/audit-log")
    assert audit_resp.status_code == 200
    audit_data = audit_resp.json()
    assert audit_data["total"] == 2
    assert len(audit_data["entries"]) == 2
    assert {e["decision"] for e in audit_data["entries"]} == {"approve", "dismiss"}

    # Verify reloading a fresh AgentService instance restores persisted JSONL entries
    reloaded = AgentService(audit_log_path=audit_path)
    reloaded_log = reloaded.get_audit_log()
    assert reloaded_log["total"] == 2


def test_investigate_unknown_ip_insufficient_data_and_unknown_decision_404(agent_client):
    client, _ = agent_client

    inv_resp = client.post(
        "/api/agent/investigate",
        json={"attacker_ip": "203.0.113.99"},
    )
    assert inv_resp.status_code == 200
    inv = inv_resp.json()
    assert inv["attacker_ip"] == "203.0.113.99"
    assert inv["label"] == "unknown"
    assert inv["severity"] == "low"
    assert inv["severity_validated"] is True
    assert inv["provider_used"] == "deterministic_fallback"
    assert "insufficient data" in inv["summary"].lower()
    assert "insufficient data" in inv["why_it_fired"].lower()
    assert "NOT EXECUTED" in inv["mock_block_rule"]

    # Unknown investigation_id -> 404
    missing_dec = client.post(
        "/api/agent/decision",
        json={
            "investigation_id": "inv-doesnotexist",
            "decision": "approve",
            "analyst": "prathamesh",
        },
    )
    assert missing_dec.status_code == 404


def test_optional_llm_synthesis_with_severity_guardrail_and_error_fallback(
    agent_client, monkeypatch: pytest.MonkeyPatch
):
    client, _ = agent_client
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-fake-key")
    monkeypatch.setenv("CYBERSENTINEL_LLM_PROVIDER", "openai")

    alerts_data = client.get("/api/agent/alerts").json()
    syn_sample = next(a for a in alerts_data["alerts"] if a["alert"]["label"] == "synflood")

    # Mock OpenAI response attempting to downgrade synflood to "low" -> guardrail must enforce "high"
    class _FakeResp:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, Any]:
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "severity": "low",
                                    "summary": "SYN flood detected from 10.10.10.1.",
                                    "why_it_fired": "High half-open connections observed.",
                                    "recommended_action": "Stage mock SYN drop rule pending approval.",
                                }
                            )
                        }
                    }
                ]
            }

    with patch("app.services.agent_service.httpx.AsyncClient.post", new=AsyncMock(return_value=_FakeResp())):
        resp = client.post(
            "/api/agent/investigate",
            json={
                "flow_id": syn_sample["flow_id"],
                "attacker_ip": syn_sample["alert"]["attacker_ip"],
                "alert": syn_sample["alert"],
            },
        )
    assert resp.status_code == 200
    data = resp.json()
    assert data["provider_used"] == "openai"
    assert data["severity"] == "high"
    assert data["severity_validated"] is True

    # If external LLM call fails, gracefully fall back to deterministic_fallback
    with patch(
        "app.services.agent_service.httpx.AsyncClient.post",
        new=AsyncMock(side_effect=RuntimeError("simulated network failure")),
    ):
        resp_fb = client.post(
            "/api/agent/investigate",
            json={
                "flow_id": syn_sample["flow_id"],
                "attacker_ip": syn_sample["alert"]["attacker_ip"],
                "alert": syn_sample["alert"],
            },
        )
    assert resp_fb.status_code == 200
    data_fb = resp_fb.json()
    assert data_fb["provider_used"] == "deterministic_fallback"
    assert data_fb["severity"] == "high"
    assert data_fb["severity_validated"] is True
