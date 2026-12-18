"""Security, schema validation, and QA regression tests."""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from app.core.schemas import AlertSchema, InvestigateRequest
from app.core.state import runtime_state
from app.main import app as real_app
from app.services.agent_service import DEFAULT_AUDIT_LOG_PATH, agent_service
from app.services.live_service import live_service
from app.services.simulation_service import simulation_service


@pytest.fixture()
def qa_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    for var in (
        "CYBERSENTINEL_LLM_PROVIDER",
        "GEMINI_API_KEY",
        "GROQ_API_KEY",
        "ANTHROPIC_API_KEY",
        "OPENAI_API_KEY",
    ):
        monkeypatch.delenv(var, raising=False)

    audit_path = tmp_path / "qa_audit.jsonl"
    runtime_state.reset_all()
    agent_service.reset_state(audit_log_path=audit_path)

    with TestClient(real_app) as client:
        yield client

    runtime_state.reset_all()
    agent_service.reset_state(audit_log_path=DEFAULT_AUDIT_LOG_PATH)


def test_alert_schema_rejects_malformed_ips_ports_and_confidence():
    base = {
        "time": "14:03:21",
        "attacker_ip": "10.10.10.1",
        "victim_ip": "10.10.10.2",
        "dst_port": 22,
        "label": "scan",
        "confidence": 0.983,
        "predict_ms": 0.67,
        "delay_s": 1.2,
    }
    assert AlertSchema(**base).dst_port == 22

    # Invalid attacker_ip / victim_ip / injection attempt
    for bad_ip in ("not-an-ip", "10.10.10.1; rm -rf /", "", "999.999.1.1"):
        with pytest.raises(ValidationError):
            AlertSchema(**{**base, "attacker_ip": bad_ip})
        with pytest.raises(ValidationError):
            AlertSchema(**{**base, "victim_ip": bad_ip})

    # Invalid dst_port
    for bad_port in (-1, 65536, 99999):
        with pytest.raises(ValidationError):
            AlertSchema(**{**base, "dst_port": bad_port})

    # Invalid confidence / predict_ms / delay_s
    for bad_conf in (-0.01, 1.01, float("nan"), float("inf")):
        with pytest.raises(ValidationError):
            AlertSchema(**{**base, "confidence": bad_conf})

    with pytest.raises(ValidationError):
        AlertSchema(**{**base, "predict_ms": -0.5})
    with pytest.raises(ValidationError):
        AlertSchema(**{**base, "delay_s": -1.0})
    with pytest.raises(ValidationError):
        AlertSchema(**{**base, "time": "   "})


def test_investigate_request_rejects_malformed_ip_and_live_ingest_rejects_invalid_payload(qa_client):
    with pytest.raises(ValidationError):
        InvestigateRequest(attacker_ip="10.10.10.1; cat /etc/passwd")

    bad_inv = qa_client.post(
        "/api/agent/investigate",
        json={"attacker_ip": "not-an-ip"},
    )
    assert bad_inv.status_code == 422

    empty_inv = qa_client.post("/api/agent/investigate", json={})
    assert empty_inv.status_code == 422

    bad_ingest = qa_client.post(
        "/api/live/ingest",
        json={
            "interface": "enp0s8",
            "alerts": [
                {
                    "time": "14:03:21",
                    "attacker_ip": "invalid-ip",
                    "victim_ip": "10.10.10.2",
                    "dst_port": 22,
                    "label": "scan",
                    "confidence": 0.9,
                    "predict_ms": 0.5,
                    "delay_s": 0.1,
                }
            ],
        },
    )
    assert bad_ingest.status_code == 422


def test_live_vm_stop_ws_envelope_sets_running_false(qa_client):
    with qa_client.websocket_connect("/ws/alerts") as ws:
        _ = ws.receive_json()  # snapshot
        ingest_resp = qa_client.post(
            "/api/live/ingest",
            json={
                "interface": "enp0s8",
                "total_flows_seen": 5,
                "alerts": [
                    {
                        "time": "14:03:21",
                        "attacker_ip": "10.10.10.1",
                        "victim_ip": "10.10.10.2",
                        "dst_port": 22,
                        "label": "scan",
                        "confidence": 0.983,
                        "predict_ms": 0.67,
                        "delay_s": 1.2,
                    }
                ],
            },
        )
        assert ingest_resp.status_code == 200
        alert_msg = ws.receive_json()
        assert alert_msg["type"] == "alert"

        stop_resp = qa_client.post("/api/live/stop")
        assert stop_resp.status_code == 200
        assert stop_resp.json()["running"] is False

        stop_msg = ws.receive_json()
        assert stop_msg["type"] == "status"
        assert stop_msg["meta"]["stopped"] is True
        assert stop_msg["meta"]["running"] is False


def test_simulation_alerts_endpoint_and_duplicate_decision_409(qa_client):
    # Simulation alerts endpoint initially empty
    empty_sim = qa_client.get("/api/simulation/alerts")
    assert empty_sim.status_code == 200
    assert empty_sim.json()["total"] == 0

    # Run short simulation and verify /api/simulation/alerts returns persisted alerts
    start = qa_client.post(
        "/api/simulation/start",
        json={
            "dataset_id": "all_flows_v4.csv",
            "split_filter": "test_unseen",
            "round_filter": 12,
            "mode": "hybrid",
            "speed": 0.0,
            "max_flows": 100,
        },
    )
    assert start.status_code == 200
    import time

    for _ in range(100):
        if qa_client.get("/api/simulation/status").json()["state"] == "completed":
            break
        time.sleep(0.05)

    sim_alerts = qa_client.get("/api/simulation/alerts?limit=50")
    assert sim_alerts.status_code == 200
    assert sim_alerts.json()["total"] > 0
    assert len(sim_alerts.json()["alerts"]) > 0

    # Duplicate decision on same investigation_id -> 409 Conflict
    inv = qa_client.post(
        "/api/agent/investigate",
        json={"attacker_ip": "10.10.10.1"},
    ).json()
    first = qa_client.post(
        "/api/agent/decision",
        json={
            "investigation_id": inv["investigation_id"],
            "decision": "approve",
            "analyst": "qa-engineer",
        },
    )
    assert first.status_code == 200

    second = qa_client.post(
        "/api/agent/decision",
        json={
            "investigation_id": inv["investigation_id"],
            "decision": "dismiss",
            "analyst": "qa-engineer",
        },
    )
    assert second.status_code == 409


def test_analytics_path_traversal_and_invalid_ws_ping(qa_client):
    for bad in ("..%2F..%2Fbackend%2Fapp%2Fmain.py", "best_meta.json", "model_comparison.csv", "nonexistent.png"):
        r = qa_client.get(f"/api/analytics/assets/{bad}")
        assert r.status_code == 404

    with qa_client.websocket_connect("/ws/alerts") as ws:
        snap = ws.receive_json()
        assert snap["type"] == "snapshot"
        ws.send_text("ping")
        hb = ws.receive_json()
        assert hb["type"] == "heartbeat"
        # Non-ping text does not crash WS loop
        ws.send_text("unexpected-frame")
        ws.send_text("ping")
        hb2 = ws.receive_json()
        assert hb2["type"] == "heartbeat"


def test_bugfix_regressions_speed_snapshot_benign_triage_and_health_parity(qa_client):
    # 1. real_benign pace respects speed when timestamps are absent
    pace_1x = live_service._compute_pace_seconds(None, None, False, speed=1.0, flows_per_sec=10.0)
    pace_10x = live_service._compute_pace_seconds(None, None, False, speed=10.0, flows_per_sec=10.0)
    assert pace_1x == pytest.approx(0.1)
    assert pace_10x == pytest.approx(0.01)

    # 2. /api/health and /api/agent/status agree on deterministic_fallback
    assert qa_client.get("/api/health").json()["llm_provider"] == "deterministic_fallback"
    assert qa_client.get("/api/agent/status").json()["provider"] == "deterministic_fallback"

    # 3. Benign client 10.10.10.3 must NOT receive an iptables DROP block rule
    inv_benign = qa_client.post("/api/agent/investigate", json={"attacker_ip": "10.10.10.3"})
    assert inv_benign.status_code == 200
    benign_body = inv_benign.json()
    assert benign_body["label"] == "normal"
    assert benign_body["severity"] == "low"
    assert "NO BLOCK RULE RECOMMENDED" in benign_body["mock_block_rule"]
    assert "iptables" not in benign_body["mock_block_rule"]

    # 4. Stopped live session must not shadow an active simulation in WS snapshot
    runtime_state.start_simulated_live_session("lab_attack", "enp0s8", "hybrid", "all_flows_v4.csv", 10)
    runtime_state.stop_live_session(final_state="stopped")
    runtime_state._last_active_domain = "simulation"
    runtime_state.sim_state = "running"
    snap = runtime_state.get_ws_snapshot_dict()
    assert snap["source"] == "simulation"
    assert snap["meta"]["state"] == "running"

    # 5. ml_only flow context must not report behaviour rule fired in explain_flow
    from app.services.agent_tools import explain_flow

    runtime_state.record_sim_alert(
        alert={
            "time": "14:15:00",
            "attacker_ip": "10.10.10.1",
            "victim_ip": "10.10.10.2",
            "dst_port": 80,
            "label": "scan",
            "confidence": 0.91,
            "predict_ms": 0.4,
            "delay_s": 0.0,
        },
        flow_id="sim-mlonly-test",
        flow_features={"win_dst_ports_10s": 1.0, "win_half_open_10s": 402.0},
        rule_fired=False,
        ml_label="scan",
        mode="ml_only",
    )
    exp = explain_flow(flow_id="sim-mlonly-test")
    assert exp["rule_fired"] is False
    assert "ml_only" in exp["rule_reason"]
