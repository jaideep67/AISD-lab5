"""Full end-to-end integration tests mounting the real app.main.app with lifespan."""
from __future__ import annotations

import asyncio
from pathlib import Path
import time

from fastapi.testclient import TestClient
import pytest

from app.core.state import runtime_state
from app.core.v2_bridge import detect_core
from app.main import app as real_app
from app.services.agent_service import DEFAULT_AUDIT_LOG_PATH, agent_service
from app.services.live_service import live_service
from app.services.simulation_service import simulation_service
import vm_alert_forwarder

EXPECTED_ALERT_KEYS = {
    "time",
    "attacker_ip",
    "victim_ip",
    "dst_port",
    "label",
    "confidence",
    "predict_ms",
    "delay_s",
}


def _poll_until(predicate, timeout_s: float = 10.0, interval_s: float = 0.05):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        val = predicate()
        if val:
            return val
        time.sleep(interval_s)
    raise AssertionError("Timed out waiting for condition in E2E integration test")


@pytest.fixture()
def e2e_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Mount the real app.main.app inside TestClient with isolated audit log and clean state."""
    for var in (
        "CYBERSENTINEL_LLM_PROVIDER",
        "GEMINI_API_KEY",
        "GROQ_API_KEY",
        "ANTHROPIC_API_KEY",
        "OPENAI_API_KEY",
    ):
        monkeypatch.delenv(var, raising=False)

    audit_path = tmp_path / "e2e_triage_audit.jsonl"
    runtime_state.reset_all()
    agent_service.reset_state(audit_log_path=audit_path)

    with TestClient(real_app) as client:
        yield client, audit_path

    try:
        loop = asyncio.get_event_loop()
        if not loop.is_running() and not loop.is_closed():
            loop.run_until_complete(simulation_service.force_stop_if_active())
            loop.run_until_complete(live_service.stop_live())
    except Exception:
        pass
    runtime_state.reset_all()
    agent_service.reset_state(audit_log_path=DEFAULT_AUDIT_LOG_PATH)


def test_e2e_health_endpoint(e2e_client):
    client, _ = e2e_client
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()

    assert body["status"] == "ok"
    assert body["model_loaded"] is True
    assert body["model_version"] == "v5"
    assert body["features_count"] == 22
    assert len(body["classes"]) == 7
    assert set(body["classes"]) == {
        "bruteforce",
        "normal",
        "scan",
        "slowloris",
        "synflood",
        "udpflood",
        "webattack",
    }
    assert body["thresholds"] == {
        "scan_min_ports": 50,
        "flood_min_halfopen": 60,
        "flood_max_ports": 3,
    }


def test_e2e_live_simulated_and_websocket(e2e_client):
    client, _ = e2e_client

    with client.websocket_connect("/ws/alerts") as ws:
        snapshot = ws.receive_json()
        assert snapshot["type"] == "snapshot"
        assert "stats" in snapshot
        assert "incidents" in snapshot

        start_resp = client.post(
            "/api/live/start-simulated",
            json={
                "scenario": "lab_attack",
                "dataset_id": "all_flows_v4.csv",
                "split_filter": "test_unseen",
                "round_filter": 12,
                "mode": "hybrid",
                "speed": 0.0,
                "max_flows": 200,
            },
        )
        assert start_resp.status_code == 200
        assert start_resp.json()["running"] is True
        assert start_resp.json()["source"] == "simulated_live"

        alert_frame = None
        for _ in range(250):
            frame = ws.receive_json()
            if frame.get("type") == "alert":
                alert_frame = frame
                break
            if frame.get("type") == "status" and frame.get("meta", {}).get("completed"):
                break

        assert alert_frame is not None, "Expected at least one WS alert frame from simulated-live"
        assert alert_frame["source"] == "simulated_live"
        alert = alert_frame["alert"]
        assert set(alert.keys()) == EXPECTED_ALERT_KEYS
        assert alert["label"] != "normal"
        assert alert_frame["terminal_line"] == detect_core.alert_text(alert)
        assert alert_frame["stats"]["total_alerts"] >= 1
        assert len(alert_frame["incidents"]) >= 1

        stop_resp = client.post("/api/live/stop")
        assert stop_resp.status_code == 200
        assert stop_resp.json()["running"] is False


def test_e2e_vm_ingest_and_forwarder_line_parsing(e2e_client):
    client, _ = e2e_client

    sample_alert = detect_core.make_alert(
        {"src_ip": "10.10.10.1", "dst_ip": "10.10.10.2", "dst_port": 22},
        "scan",
        0.983,
        0.67,
        delay_s=1.2,
    )
    line = detect_core.alert_text(sample_alert)
    parsed = vm_alert_forwarder.parse_alert_line(line)
    assert parsed is not None
    assert set(parsed.keys()) == EXPECTED_ALERT_KEYS
    assert parsed["attacker_ip"] == "10.10.10.1"
    assert parsed["victim_ip"] == "10.10.10.2"
    assert parsed["dst_port"] == 22
    assert parsed["label"] == "scan"
    assert parsed["confidence"] == pytest.approx(0.983, abs=1e-3)

    ingest_resp = client.post(
        "/api/live/ingest",
        json={
            "interface": "enp0s8",
            "total_flows_seen": 10,
            "alerts": [parsed],
            "flow_features": [{"win_dst_ports_10s": 54, "win_half_open_10s": 2}],
        },
    )
    assert ingest_resp.status_code == 200
    body = ingest_resp.json()
    assert body["accepted"] == 1
    assert body["total_alerts"] == 1
    assert body["incidents_count"] == 1

    alerts_resp = client.get("/api/live/alerts?limit=10")
    assert alerts_resp.status_code == 200
    alerts_data = alerts_resp.json()
    assert alerts_data["total"] == 1
    assert alerts_data["alerts"][0]["terminal_line"] == detect_core.alert_text(parsed)


def test_e2e_simulation_modes_pause_resume_stop_and_benign_holdout(e2e_client):
    client, _ = e2e_client

    ds_resp = client.get("/api/simulation/datasets")
    assert ds_resp.status_code == 200
    dataset_ids = {d["dataset_id"] for d in ds_resp.json()["datasets"]}
    assert "all_flows_v4.csv" in dataset_ids
    assert "real_benign_holdout_flows.csv" in dataset_ids

    # 1) ML-only mode (uses detect_core.replay)
    ml_resp = client.post(
        "/api/simulation/start",
        json={
            "dataset_id": "all_flows_v4.csv",
            "split_filter": "test_unseen",
            "round_filter": 12,
            "mode": "ml_only",
            "speed": 0.0,
            "max_flows": 150,
        },
    )
    assert ml_resp.status_code == 200
    ml_done = _poll_until(
        lambda: (
            st if (st := client.get("/api/simulation/status").json())["state"] == "completed" else None
        )
    )
    assert ml_done["mode"] == "ml_only"
    assert ml_done["stats"]["total_flows"] == 150
    assert ml_done["stats"]["total_alerts"] > 0

    # 2) Hybrid mode with pause -> resume -> stop
    hyb_resp = client.post(
        "/api/simulation/start",
        json={
            "dataset_id": "all_flows_v4.csv",
            "split_filter": "test_unseen",
            "round_filter": 10,
            "mode": "hybrid",
            "speed": 1.0,
            "max_flows": 200,
        },
    )
    assert hyb_resp.status_code == 200

    pause_resp = client.post("/api/simulation/pause")
    assert pause_resp.status_code == 200
    assert pause_resp.json()["state"] == "paused"

    resume_resp = client.post("/api/simulation/resume")
    assert resume_resp.status_code == 200
    assert resume_resp.json()["state"] == "running"

    stop_resp = client.post("/api/simulation/stop")
    assert stop_resp.status_code == 200
    assert stop_resp.json()["state"] == "stopped"

    # 3) Real benign holdout dataset (no timestamps)
    benign_resp = client.post(
        "/api/simulation/start",
        json={
            "dataset_id": "real_benign_holdout_flows.csv",
            "split_filter": None,
            "round_filter": None,
            "mode": "hybrid",
            "speed": 0.0,
            "max_flows": 100,
        },
    )
    assert benign_resp.status_code == 200
    benign_done = _poll_until(
        lambda: (
            st if (st := client.get("/api/simulation/status").json())["state"] == "completed" else None
        )
    )
    assert benign_done["stats"]["total_flows"] == 100
    assert benign_done["stats"]["normal_flows"] >= 90


def test_e2e_analytics_endpoints_and_verified_numbers(e2e_client):
    client, _ = e2e_client

    summary_resp = client.get("/api/analytics/summary")
    assert summary_resp.status_code == 200
    summary = summary_resp.json()
    hm = summary["headline_metrics"]
    assert hm["macro_f1"] == pytest.approx(0.948, abs=1e-3)
    assert hm["attack_detection"] == pytest.approx(0.989, abs=1e-3)
    assert hm["false_alarm_rate"] == pytest.approx(0.001, abs=1e-3)
    assert hm["specificity"] == pytest.approx(0.97, abs=1e-2)
    assert hm["lab_detection"] == pytest.approx(0.966, abs=1e-3)

    results_resp = client.get("/api/analytics/results")
    assert results_resp.status_code == 200
    results = results_resp.json()
    assert results["trap_comparison"]["is_trap"] is True
    assert len(results["rules_vs_ml"]) >= 12
    assert "XGBoost__selected22" in results["shared_eval"]

    feat_resp = client.get("/api/analytics/features")
    assert feat_resp.status_code == 200
    feat_data = feat_resp.json()
    assert feat_data["selection"]["selected_count"] == 22
    assert feat_data["thresholds"]["scan_min_ports"] == 50
    assert feat_data["thresholds"]["flood_min_halfopen"] == 60
    assert feat_data["thresholds"]["flood_max_ports"] == 3

    cm_resp = client.get("/api/analytics/confusion-matrix")
    assert cm_resp.status_code == 200
    assert any(f["filename"] == "confusion_unseen.png" for f in cm_resp.json()["figures"])

    png_resp = client.get("/api/analytics/assets/confusion_unseen.png")
    assert png_resp.status_code == 200
    assert png_resp.headers["content-type"].startswith("image/png")
    assert png_resp.content[:4] == b"\x89PNG"


def test_e2e_agentic_triage_and_hitl_audit_log(e2e_client):
    client, audit_path = e2e_client

    status_resp = client.get("/api/agent/status")
    assert status_resp.status_code == 200
    status_body = status_resp.json()
    assert status_body["tools"] == ["get_incident", "query_flows", "explain_flow"]

    alerts_resp = client.get("/api/agent/alerts")
    assert alerts_resp.status_code == 200
    alerts_body = alerts_resp.json()
    assert alerts_body["total"] >= 1
    first_alert = alerts_body["alerts"][0]

    # Investigate first alert (runs all 3 tools)
    inv1_resp = client.post(
        "/api/agent/investigate",
        json={
            "flow_id": first_alert["flow_id"],
            "attacker_ip": first_alert["alert"]["attacker_ip"],
            "alert": first_alert["alert"],
        },
    )
    assert inv1_resp.status_code == 200
    inv1 = inv1_resp.json()
    assert [t["tool"] for t in inv1["tool_trace"]] == [
        "get_incident",
        "query_flows",
        "explain_flow",
    ]
    assert inv1["severity_validated"] is True
    assert inv1["status"] == "pending_approval"

    # Approve decision -> executed must be False
    dec_approve = client.post(
        "/api/agent/decision",
        json={
            "investigation_id": inv1["investigation_id"],
            "decision": "approve",
            "analyst": "qa-engineer",
            "note": "Verified in E2E integration test.",
        },
    )
    assert dec_approve.status_code == 200
    approve_entry = dec_approve.json()
    assert approve_entry["decision"] == "approve"
    assert approve_entry["executed"] is False

    # Second investigation & dismiss decision -> executed must be False
    inv2_resp = client.post(
        "/api/agent/investigate",
        json={"attacker_ip": "192.0.2.99"},
    )
    assert inv2_resp.status_code == 200
    inv2 = inv2_resp.json()
    assert "insufficient data" in inv2["summary"].lower()

    dec_dismiss = client.post(
        "/api/agent/decision",
        json={
            "investigation_id": inv2["investigation_id"],
            "decision": "dismiss",
            "analyst": "qa-engineer",
            "note": "Insufficient evidence dismissed.",
        },
    )
    assert dec_dismiss.status_code == 200
    dismiss_entry = dec_dismiss.json()
    assert dismiss_entry["decision"] == "dismiss"
    assert dismiss_entry["executed"] is False

    audit_resp = client.get("/api/agent/audit-log")
    assert audit_resp.status_code == 200
    audit_body = audit_resp.json()
    assert audit_body["total"] == 2
    assert all(entry["executed"] is False for entry in audit_body["entries"])
    assert audit_path.is_file()
