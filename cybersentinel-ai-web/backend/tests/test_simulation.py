"""Comprehensive tests for the Simulation & Replay backend module."""
from __future__ import annotations

import asyncio
import time
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app.core.schemas import AlertSchema, SimulationStatusResponse, WsEnvelope
from app.core.state import runtime_state
from app.core.v2_bridge import detect_core
from app.core.ws_manager import ws_router
from app.routers import simulation
from app.services.simulation_service import simulation_service


def build_simulation_test_app() -> FastAPI:
    app = FastAPI(title="CyberSentinel Simulation Test App")
    app.include_router(simulation.router)
    app.include_router(ws_router)
    return app


@pytest.fixture(autouse=True)
def reset_simulation_state():
    runtime_state.reset_all()
    yield
    try:
        loop = asyncio.get_event_loop()
        if not loop.is_running() and not loop.is_closed():
            loop.run_until_complete(simulation_service.force_stop_if_active())
    except Exception:
        pass
    runtime_state.reset_all()


@pytest.fixture()
def sim_client():
    app = build_simulation_test_app()
    with TestClient(app) as client:
        yield client


def _wait_until_completed(client: TestClient, timeout_s: float = 20.0) -> dict:
    deadline = time.monotonic() + timeout_s
    last = {}
    while time.monotonic() < deadline:
        resp = client.get("/api/simulation/status")
        assert resp.status_code == 200
        last = resp.json()
        if last["state"] in {"completed", "stopped", "error"}:
            return last
        time.sleep(0.05)
    raise AssertionError(f"Simulation did not finish within {timeout_s}s; last={last}")


def _drain_ws_until_terminal(ws, max_frames: int = 5000) -> list[dict]:
    frames: list[dict] = []
    for _ in range(max_frames):
        frame = ws.receive_json()
        frames.append(frame)
        meta = frame.get("meta") or {}
        if frame.get("type") == "status" and (
            meta.get("completed") or meta.get("state") in {"completed", "stopped", "error"}
        ):
            break
        if frame.get("type") == "error":
            break
    return frames


def test_list_simulation_datasets(sim_client: TestClient):
    resp = sim_client.get("/api/simulation/datasets")
    assert resp.status_code == 200
    body = resp.json()
    by_id = {d["dataset_id"]: d for d in body["datasets"]}

    assert set(by_id.keys()) == {
        "all_flows_v4.csv",
        "real_benign_holdout_flows.csv",
        "real_benign_train_flows.csv",
    }

    master = by_id["all_flows_v4.csv"]
    assert master["rows"] == 37388
    assert master["rounds"] == [3, 4, 5, 6, 7, 8, 9, 10, 11, 12]
    assert set(master["splits"]) == {"train", "test_unseen"}
    assert master["has_timestamps"] is True
    assert master["recommended_filter"] == {"split_filter": "test_unseen"}

    holdout = by_id["real_benign_holdout_flows.csv"]
    assert holdout["rows"] == 2300
    assert holdout["rounds"] == []
    assert holdout["splits"] == []
    assert holdout["has_timestamps"] is False

    train_benign = by_id["real_benign_train_flows.csv"]
    assert train_benign["rows"] == 4972
    assert train_benign["rounds"] == []
    assert train_benign["splits"] == []
    assert train_benign["has_timestamps"] is False


def test_invalid_transitions_and_missing_dataset(sim_client: TestClient):
    status = sim_client.get("/api/simulation/status")
    assert status.status_code == 200
    parsed = SimulationStatusResponse(**status.json())
    assert parsed.state == "idle"

    assert sim_client.post("/api/simulation/pause").status_code == 409
    assert sim_client.post("/api/simulation/resume").status_code == 409
    assert sim_client.post("/api/simulation/stop").status_code == 409

    assert (
        sim_client.post(
            "/api/simulation/start",
            json={"dataset_id": "nonexistent.csv"},
        ).status_code
        == 404
    )
    assert (
        sim_client.post(
            "/api/simulation/start",
            json={"dataset_id": "../models/best_meta.json"},
        ).status_code
        == 404
    )


def test_start_pause_resume_stop_lifecycle(sim_client: TestClient):
    start_resp = sim_client.post(
        "/api/simulation/start",
        json={
            "dataset_id": "all_flows_v4.csv",
            "split_filter": "test_unseen",
            "round_filter": 9,
            "mode": "hybrid",
            "speed": 2.0,
            "max_flows": 100,
        },
    )
    assert start_resp.status_code == 200
    assert start_resp.json()["state"] == "running"

    # Starting a second simulation while running must return 409
    conflict_resp = sim_client.post(
        "/api/simulation/start",
        json={"dataset_id": "real_benign_holdout_flows.csv", "speed": 0.0, "max_flows": 10},
    )
    assert conflict_resp.status_code == 409
    assert sim_client.post("/api/simulation/resume").status_code == 409

    time.sleep(0.15)
    pause_resp = sim_client.post("/api/simulation/pause")
    assert pause_resp.status_code == 200
    assert pause_resp.json()["state"] == "paused"

    # Pause while paused -> 409; start while paused -> 409
    assert sim_client.post("/api/simulation/pause").status_code == 409
    assert (
        sim_client.post(
            "/api/simulation/start",
            json={"dataset_id": "real_benign_holdout_flows.csv", "speed": 0.0, "max_flows": 10},
        ).status_code
        == 409
    )

    frozen_processed = sim_client.get("/api/simulation/status").json()["progress"]["processed_flows"]
    time.sleep(0.15)
    still_frozen = sim_client.get("/api/simulation/status").json()["progress"]["processed_flows"]
    assert still_frozen == frozen_processed

    resume_resp = sim_client.post("/api/simulation/resume")
    assert resume_resp.status_code == 200
    assert resume_resp.json()["state"] == "running"

    time.sleep(0.15)
    stop_resp = sim_client.post("/api/simulation/stop")
    assert stop_resp.status_code == 200
    stop_body = SimulationStatusResponse(**stop_resp.json())
    assert stop_body.state == "stopped"
    assert stop_body.progress.state == "stopped"
    assert stop_body.progress.processed_flows < 100

    # Stop again when already stopped -> 409
    assert sim_client.post("/api/simulation/stop").status_code == 409


def test_ml_only_uses_detect_core_replay_and_misses_round10_synflood(sim_client: TestClient):
    with patch.object(detect_core, "replay", wraps=detect_core.replay) as replay_spy:
        with sim_client.websocket_connect("/ws/alerts") as ws:
            snapshot = ws.receive_json()
            assert snapshot["type"] == "snapshot"

            resp = sim_client.post(
                "/api/simulation/start",
                json={
                    "dataset_id": "all_flows_v4.csv",
                    "split_filter": "test_unseen",
                    "round_filter": 10,
                    "mode": "ml_only",
                    "speed": 0.0,
                    "max_flows": None,
                },
            )
            assert resp.status_code == 200
            frames = _drain_ws_until_terminal(ws)

        final_status = _wait_until_completed(sim_client)

    assert replay_spy.call_count >= 1
    assert final_status["state"] == "completed"
    assert final_status["mode"] == "ml_only"
    assert final_status["stats"]["total_flows"] == 3122
    assert final_status["stats"]["total_alerts"] == 1002
    assert final_status["stats"]["malicious_flows"] == 1002
    assert final_status["stats"]["normal_flows"] == 2120
    assert final_status["progress"]["percent"] == 100.0

    alert_frames = [f for f in frames if f["type"] == "alert"]
    assert len(alert_frames) == 1002

    synflood_count = 0
    for f in alert_frames:
        env = WsEnvelope(**f)
        assert env.source == "simulation"
        assert env.alert is not None
        assert env.terminal_line == detect_core.alert_text(f["alert"])
        assert set(f["alert"].keys()) == set(AlertSchema.model_fields.keys())
        if env.alert.label == "synflood":
            synflood_count += 1

    # Verified baseline: ML-only misses Round 10 synflood completely (0 synflood)
    assert synflood_count == 0

    # Verify flow context was stored for Agentic AI Triage
    first_flow_id = alert_frames[0]["meta"]["flow_id"]
    ctx = runtime_state.get_flow_context(first_flow_id)
    assert ctx is not None
    assert ctx["source"] == "simulation"
    assert ctx["ident"]["src_ip"] == alert_frames[0]["alert"]["attacker_ip"]
    assert len(ctx["features"]) >= 22


def test_hybrid_mode_recovers_round10_synflood_and_populates_triage_context(sim_client: TestClient):
    with sim_client.websocket_connect("/ws/alerts") as ws:
        _ = ws.receive_json()

        resp = sim_client.post(
            "/api/simulation/start",
            json={
                "dataset_id": "all_flows_v4.csv",
                "split_filter": "test_unseen",
                "round_filter": 10,
                "mode": "hybrid",
                "speed": 0.0,
                "max_flows": None,
            },
        )
        assert resp.status_code == 200
        frames = _drain_ws_until_terminal(ws)

    final_status = _wait_until_completed(sim_client)
    assert final_status["state"] == "completed"
    assert final_status["mode"] == "hybrid"
    assert final_status["stats"]["total_flows"] == 3122
    assert final_status["stats"]["total_alerts"] == 1507
    assert final_status["stats"]["malicious_flows"] == 1507
    assert final_status["stats"]["normal_flows"] == 1615
    assert len(final_status["incidents"]) >= 1

    alert_frames = [f for f in frames if f["type"] == "alert"]
    assert len(alert_frames) == 1507

    synflood_frames = [f for f in alert_frames if f["alert"]["label"] == "synflood"]
    # Verified baseline: Hybrid recovers Round 10 synflood from 0 -> 1,046
    assert len(synflood_frames) == 1046
    assert any(f["meta"].get("rule_fired") is True for f in synflood_frames)

    # Check stored context has rule feature win_half_open_10s for triage explain_flow
    sample_fid = synflood_frames[0]["meta"]["flow_id"]
    ctx = runtime_state.get_flow_context(sample_fid)
    assert ctx is not None
    assert "win_half_open_10s" in ctx["features"]
    assert ctx["rule_fired"] is True


def test_real_benign_holdout_specificity_and_timestamp_fallback(sim_client: TestClient):
    # First verify paced mode works without timestamps (has_timestamps=False)
    paced_resp = sim_client.post(
        "/api/simulation/start",
        json={
            "dataset_id": "real_benign_holdout_flows.csv",
            "mode": "hybrid",
            "speed": 50.0,
            "max_flows": 5,
        },
    )
    assert paced_resp.status_code == 200
    paced_done = _wait_until_completed(sim_client)
    assert paced_done["state"] == "completed"
    assert paced_done["stats"]["total_flows"] == 5

    # Now run full 2,300-flow holdout specificity evaluation
    full_resp = sim_client.post(
        "/api/simulation/start",
        json={
            "dataset_id": "real_benign_holdout_flows.csv",
            "split_filter": "test_unseen",  # safely ignored since holdout CSV has no split col
            "mode": "hybrid",
            "speed": 0.0,
            "max_flows": None,
        },
    )
    assert full_resp.status_code == 200
    final_status = _wait_until_completed(sim_client)

    assert final_status["state"] == "completed"
    assert final_status["stats"]["total_flows"] == 2300
    assert final_status["stats"]["total_alerts"] == 65
    assert final_status["stats"]["normal_flows"] == 2235

    specificity = final_status["stats"]["normal_flows"] / final_status["stats"]["total_flows"]
    assert specificity == pytest.approx(0.9717, abs=0.001)
