"""Unit and integration tests for v2_bridge, schemas, health, live_service, WS, and vm_alert_forwarder."""
from __future__ import annotations

import asyncio
import io
import json
import time
from unittest.mock import patch

from pydantic import ValidationError
import pytest

import vm_alert_forwarder
from app.core.schemas import AlertSchema, LiveStartRequest
from app.core.state import runtime_state
from app.core.v2_bridge import (
    DATA_FLOWS_DIR,
    REPO_ROOT,
    V2_DIR,
    detect_core,
    get_model_bundle,
    get_thresholds,
    list_available_datasets,
)
from app.services.live_service import live_service


def test_v2_bridge_loads_v5_bundle_and_paths():
    assert REPO_ROOT.is_dir()
    assert (REPO_ROOT / "backend").is_dir()
    assert (REPO_ROOT / "cybersentinel_code" / "v2").is_dir()
    assert V2_DIR.is_dir()
    assert DATA_FLOWS_DIR.is_dir()

    model, feat_order, classes = get_model_bundle()
    assert model is not None
    assert len(feat_order) == 22
    assert classes == [
        "bruteforce",
        "normal",
        "scan",
        "slowloris",
        "synflood",
        "udpflood",
        "webattack",
    ]
    thresholds = get_thresholds()
    assert thresholds == {
        "scan_min_ports": 50,
        "flood_min_halfopen": 60,
        "flood_max_ports": 3,
    }
    datasets = list_available_datasets()
    assert "all_flows_v4.csv" in datasets
    assert "real_benign_holdout_flows.csv" in datasets


def test_alert_schema_strict_8_keys_and_no_normal():
    valid = AlertSchema(
        time="14:03:21",
        attacker_ip="10.10.10.1",
        victim_ip="10.10.10.2",
        dst_port=22,
        label="scan",
        confidence=0.983,
        predict_ms=0.67,
        delay_s=1.2,
    )
    assert set(valid.model_dump().keys()) == {
        "time",
        "attacker_ip",
        "victim_ip",
        "dst_port",
        "label",
        "confidence",
        "predict_ms",
        "delay_s",
    }

    with pytest.raises(ValidationError):
        AlertSchema(
            time="14:03:21",
            attacker_ip="10.10.10.1",
            victim_ip="10.10.10.2",
            dst_port=22,
            label="normal",
            confidence=0.99,
            predict_ms=0.5,
            delay_s=0.0,
        )

    with pytest.raises(ValidationError):
        AlertSchema(
            time="14:03:21",
            attacker_ip="10.10.10.1",
            victim_ip="10.10.10.2",
            dst_port=22,
            label="scan",
            confidence=0.98,
            predict_ms=0.5,
            delay_s=0.0,
            extra_field="forbidden",
        )


def test_health_endpoint(live_client):
    resp = live_client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["model_loaded"] is True
    assert body["model_version"] == "v5"
    assert body["features_count"] == 22
    assert len(body["classes"]) == 7
    assert body["thresholds"]["scan_min_ports"] == 50
    assert "all_flows_v4.csv" in body["datasets_available"]
    assert body["active_live_source"] is None
    assert body["active_simulation_state"] == "idle"


@pytest.mark.asyncio
async def test_simulated_live_hybrid_vs_ml_only_round10():
    # Round 10 in all_flows_v4.csv has synflood flows that ML-only misses but hybrid catches via rule_label.
    req_hybrid = LiveStartRequest(
        scenario="lab_attack",
        dataset_id="all_flows_v4.csv",
        split_filter="test_unseen",
        round_filter=10,
        mode="hybrid",
        speed=0.0,
        max_flows=2000,
    )
    status = await live_service.start_simulated_live(req_hybrid)
    assert status.running is True
    assert status.interface == "enp0s8"

    for _ in range(200):
        if not runtime_state.live_running:
            break
        await asyncio.sleep(0.05)

    assert runtime_state.live_running is False
    hybrid_alerts, hybrid_total = runtime_state.get_live_alerts(limit=500)
    assert hybrid_total > 0
    hybrid_labels = {item["alert"]["label"] for item in hybrid_alerts}
    assert "synflood" in hybrid_labels

    # Confirm flow context stored for Agentic Triage lookup
    first_fid = hybrid_alerts[0]["flow_id"]
    ctx = runtime_state.get_flow_context(first_fid)
    assert ctx is not None
    assert "win_dst_ports_10s" in ctx["features"]

    # Now run ml_only on the exact same slice
    runtime_state.reset_all()
    req_ml = LiveStartRequest(
        scenario="lab_attack",
        dataset_id="all_flows_v4.csv",
        split_filter="test_unseen",
        round_filter=10,
        mode="ml_only",
        speed=0.0,
        max_flows=2000,
    )
    await live_service.start_simulated_live(req_ml)
    for _ in range(200):
        if not runtime_state.live_running:
            break
        await asyncio.sleep(0.05)

    ml_alerts, _ = runtime_state.get_live_alerts(limit=500)
    ml_labels = {item["alert"]["label"] for item in ml_alerts}
    assert "synflood" not in ml_labels


@pytest.mark.asyncio
async def test_simulated_live_real_benign_without_timestamps():
    req = LiveStartRequest(
        scenario="real_benign",
        mode="hybrid",
        speed=0.0,
        flows_per_sec=100.0,
        max_flows=60,
    )
    status = await live_service.start_simulated_live(req)
    assert status.interface == "enp0s3"
    assert status.source == "simulated_live"

    for _ in range(100):
        if not runtime_state.live_running:
            break
        await asyncio.sleep(0.05)

    final_status = runtime_state.get_live_status_dict()
    assert final_status["running"] is False
    assert final_status["progress"]["processed_flows"] == 60
    assert final_status["progress"]["state"] == "completed"


def test_live_router_start_conflict_stop_and_ingest(live_client):
    # Start a slow stream so it stays running for conflict & stop tests
    r1 = live_client.post(
        "/api/live/start-simulated",
        json={
            "scenario": "real_benign",
            "mode": "hybrid",
            "speed": 1.0,
            "flows_per_sec": 5.0,
            "max_flows": 40,
        },
    )
    assert r1.status_code == 200
    assert r1.json()["running"] is True

    # Conflict without replace=true
    r_conflict = live_client.post(
        "/api/live/start-simulated",
        json={"scenario": "lab_attack", "speed": 0.0, "max_flows": 10},
    )
    assert r_conflict.status_code == 409

    # Replace=true succeeds
    r_replace = live_client.post(
        "/api/live/start-simulated",
        json={"scenario": "real_benign", "speed": 1.0, "flows_per_sec": 5.0, "max_flows": 20, "replace": True},
    )
    assert r_replace.status_code == 200

    r_stop = live_client.post("/api/live/stop")
    assert r_stop.status_code == 200
    assert r_stop.json()["running"] is False


def test_live_ingest_and_websocket_stream(live_client):
    payload = {
        "interface": "enp0s8",
        "total_flows_seen": 140,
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
        "flow_features": [
            {"win_dst_ports_10s": 54, "win_half_open_10s": 2, "src2dst_bytes": 114}
        ],
    }

    with live_client.websocket_connect("/ws/alerts") as ws:
        snapshot = ws.receive_json()
        assert snapshot["type"] == "snapshot"
        assert snapshot["alert"] is None

        ingest_resp = live_client.post("/api/live/ingest", json=payload)
        assert ingest_resp.status_code == 200
        assert ingest_resp.json() == {
            "accepted": 1,
            "total_alerts": 1,
            "incidents_count": 1,
        }

        ws_msg = ws.receive_json()
        assert ws_msg["type"] == "alert"
        assert ws_msg["source"] == "live_vm"
        assert ws_msg["progress"] is None
        assert ws_msg["alert"] == payload["alerts"][0]
        assert ws_msg["terminal_line"] == detect_core.alert_text(payload["alerts"][0])
        assert ws_msg["stats"]["total_flows"] == 140
        assert ws_msg["stats"]["normal_flows"] == 139
        assert len(ws_msg["incidents"]) == 1
        assert ws_msg["incidents"][0]["attacker_ip"] == "10.10.10.1"

    inc_resp = live_client.get("/api/live/incidents")
    assert inc_resp.status_code == 200
    assert inc_resp.json()["total_incidents"] == 1

    alerts_resp = live_client.get("/api/live/alerts?limit=10")
    assert alerts_resp.status_code == 200
    alerts_data = alerts_resp.json()
    assert alerts_data["total"] == 1
    assert alerts_data["alerts"][0]["source"] == "live_vm"


def test_vm_alert_forwarder_parsing_and_stdin_batch():
    sample_alert = {
        "time": "14:03:21",
        "attacker_ip": "10.10.10.1",
        "victim_ip": "10.10.10.2",
        "dst_port": 22,
        "label": "scan",
        "confidence": 0.983,
        "predict_ms": 0.67,
        "delay_s": 1.2,
    }
    line = detect_core.alert_text(sample_alert)
    parsed = vm_alert_forwarder.parse_alert_line(line)
    assert parsed == sample_alert

    assert vm_alert_forwarder.parse_alert_line("CyberSentinel v2 detector on enp0s8") is None

    csv_row = {
        "time": "14:03:21",
        "attacker_ip": "10.10.10.1",
        "victim_ip": "10.10.10.2",
        "dst_port": "22",
        "label": "scan",
        "confidence": "0.983",
        "predict_ms": "0.67",
        "delay_s": "1.2",
    }
    assert vm_alert_forwarder.parse_csv_row(csv_row) == sample_alert
    assert vm_alert_forwarder.parse_csv_row({**csv_row, "label": "normal"}) is None

    sent_payloads = []

    class _FakeResp:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps({"accepted": 1, "total_alerts": 1, "incidents_count": 1}).encode()

    def _fake_urlopen(req, timeout=5.0):
        sent_payloads.append(json.loads(req.data.decode("utf-8")))
        return _FakeResp()

    fake_stdin = io.StringIO(f"startup banner\n{line}\n")
    with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
        vm_alert_forwarder.run_stdin_mode(
            bridge_url="http://127.0.0.1:8000/api/live/ingest",
            interface="enp0s8",
            batch_ms=50,
            stream=fake_stdin,
        )

    assert len(sent_payloads) == 1
    assert sent_payloads[0]["interface"] == "enp0s8"
    assert sent_payloads[0]["alerts"] == [sample_alert]
