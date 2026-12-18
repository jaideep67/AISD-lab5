"""Simulation & Replay service integrating detect_core.replay and hybrid detection."""
from __future__ import annotations

import asyncio
from pathlib import Path
import threading
import time
from typing import Any, Optional

import pandas as pd

from app.core.schemas import (
    AlertSchema,
    ProgressSchema,
    SimulationDatasetInfo,
    SimulationStartRequest,
    SimulationStatusResponse,
    StatsSchema,
    WsEnvelope,
)
from app.core.state import runtime_state
from app.core.v2_bridge import (
    DATA_FLOWS_DIR,
    PRIMARY_DATASETS,
    detect_core,
    get_model_bundle,
)
from app.core.ws_manager import ws_manager


class SimulationConflictError(RuntimeError):
    """Raised when an invalid simulation state transition is requested."""


class SimulationDatasetNotFoundError(FileNotFoundError):
    """Raised when the requested dataset CSV does not exist inside DATA_FLOWS_DIR."""


_DATASET_META: dict[str, dict[str, Any]] = {
    "all_flows_v4.csv": {
        "title": "Lab Attacks + Scripted Normal (all_flows_v4.csv)",
        "recommended_filter": {"split_filter": "test_unseen"},
        "description": (
            "Master 7-class dataset; test_unseen (rounds 9, 10, 12 = 8,995 flows) "
            "evaluates unseen attack settings."
        ),
    },
    "real_benign_holdout_flows.csv": {
        "title": "Real Internet Benign Holdout (real_benign_holdout_flows.csv)",
        "recommended_filter": {},
        "description": (
            "Held-out real browsing capture on enp0s3; demonstrates v5 97.17% specificity."
        ),
    },
    "real_benign_train_flows.csv": {
        "title": "Real Internet Benign Train (real_benign_train_flows.csv)",
        "recommended_filter": {},
        "description": (
            "Real internet browsing capture on enp0s3 used to ground v5 thresholds "
            "and normal traffic training."
        ),
    },
}

_EXTRA_FEATURE_COLS = ("win_rst_ratio_10s", "win_flows_10s")
_BURST_CHUNK_SIZE = 50
_STATUS_EMIT_EVERY = 20


def _public_stats_model(raw: dict[str, Any]) -> StatsSchema:
    return StatsSchema(
        total_flows=int(raw["total_flows"]),
        total_alerts=int(raw["total_alerts"]),
        malicious_flows=int(raw["malicious_flows"]),
        normal_flows=int(raw["normal_flows"]),
        avg_predict_ms=round(float(raw["avg_predict_ms"]), 3),
    )


def _extract_flow_snapshot(row: dict[str, Any], feat_order: list[str]) -> tuple[dict[str, float], dict[str, Any]]:
    feat_snapshot = {
        k: float(row[k])
        for k in (*feat_order, *_EXTRA_FEATURE_COLS)
        if k in row and pd.notna(row[k])
    }
    src_port = int(row["src_port"]) if "src_port" in row and pd.notna(row["src_port"]) else 0
    dst_port = int(row["dst_port"]) if "dst_port" in row and pd.notna(row["dst_port"]) else 0
    ident = {
        "src_ip": str(row.get("src_ip", "")),
        "src_port": src_port,
        "dst_ip": str(row.get("dst_ip", "")),
        "dst_port": dst_port,
    }
    return feat_snapshot, ident


class SimulationService:
    """Manages progressive CSV replay in hybrid or ml_only mode over WebSockets."""

    def __init__(self) -> None:
        self._stop_event = threading.Event()
        self._run_gate = threading.Event()
        self._run_gate.set()
        self._worker_thread: Optional[threading.Thread] = None
        self._active_run_id = 0
        self._dataset_cache: dict[str, tuple[tuple[int, int], SimulationDatasetInfo]] = {}

    # ------------------------------------------------------------------
    # Dataset discovery & loading
    # ------------------------------------------------------------------
    def _resolve_dataset_path(self, dataset_id: str) -> Path:
        base_dir = DATA_FLOWS_DIR.resolve()
        candidate = (DATA_FLOWS_DIR / dataset_id).resolve()
        if candidate.parent != base_dir or not candidate.is_file():
            raise SimulationDatasetNotFoundError(f"Dataset not found: {dataset_id}")
        return candidate

    def _inspect_dataset(self, dataset_id: str) -> SimulationDatasetInfo:
        path = self._resolve_dataset_path(dataset_id)
        stat = path.stat()
        sig = (stat.st_mtime_ns, stat.st_size)
        cached = self._dataset_cache.get(dataset_id)
        if cached is not None and cached[0] == sig:
            return cached[1]

        cols = list(pd.read_csv(path, nrows=0).columns)
        has_timestamps = "bidirectional_last_seen_ms" in cols
        usecols = [c for c in ("round", "split") if c in cols]

        rounds: list[int] = []
        splits: list[str] = []
        if usecols:
            meta_df = pd.read_csv(path, usecols=usecols)
            rows = int(len(meta_df))
            if "round" in meta_df.columns:
                rounds = sorted(int(r) for r in meta_df["round"].dropna().unique())
            if "split" in meta_df.columns:
                raw_splits = [str(s) for s in meta_df["split"].dropna().unique()]
                # Put 'train' before 'test_unseen' when both exist; sort any others.
                splits = sorted(raw_splits, key=lambda s: (0 if s == "train" else 1 if s == "test_unseen" else 2, s))
        else:
            with path.open("rb") as fh:
                rows = max(0, sum(1 for _ in fh) - 1)

        meta = _DATASET_META.get(dataset_id, {})
        info = SimulationDatasetInfo(
            dataset_id=dataset_id,
            title=meta.get("title", dataset_id),
            rows=rows,
            rounds=rounds,
            splits=splits,
            has_timestamps=has_timestamps,
            recommended_filter=dict(meta.get("recommended_filter", {})),
            description=meta.get("description", f"Flow dataset {dataset_id}"),
        )
        self._dataset_cache[dataset_id] = (sig, info)
        return info

    def list_datasets(self) -> list[SimulationDatasetInfo]:
        """List verified CSV datasets present in DATA_FLOWS_DIR."""
        if not DATA_FLOWS_DIR.exists():
            return []
        result: list[SimulationDatasetInfo] = []
        for dataset_id in PRIMARY_DATASETS:
            if (DATA_FLOWS_DIR / dataset_id).is_file():
                result.append(self._inspect_dataset(dataset_id))
        return result

    def _load_filtered_dataframe(self, req: SimulationStartRequest) -> pd.DataFrame:
        path = self._resolve_dataset_path(req.dataset_id)
        df = pd.read_csv(path)
        if req.split_filter and "split" in df.columns:
            df = df[df["split"] == req.split_filter]
        if req.round_filter is not None and "round" in df.columns:
            df = df[df["round"] == req.round_filter]
        if req.max_flows is not None and req.max_flows > 0:
            df = df.head(req.max_flows)
        return df.reset_index(drop=True)

    @staticmethod
    def _compute_pace_seconds(
        curr_ts: Optional[float],
        prev_ts: Optional[float],
        has_timestamps: bool,
        speed: float,
    ) -> float:
        if speed <= 0.0:
            return 0.0
        if has_timestamps:
            if prev_ts is None or curr_ts is None:
                return 0.0
            delta_s = (curr_ts - prev_ts) / 1000.0
            if delta_s < 0.0:
                delta_s = 0.02
            clamped = max(0.02, min(1.0, delta_s))
            return clamped / speed
        return 0.1 / speed

    # ------------------------------------------------------------------
    # State & Status helpers
    # ------------------------------------------------------------------
    def _build_status_unlocked(self) -> SimulationStatusResponse:
        return SimulationStatusResponse(
            state=runtime_state.sim_state,  # type: ignore[arg-type]
            dataset_id=runtime_state.sim_dataset_id,
            mode=runtime_state.sim_mode,
            speed=float(runtime_state.sim_speed),
            stats=_public_stats_model(runtime_state.sim_stats),
            progress=ProgressSchema(**runtime_state.sim_progress),
            incidents=runtime_state.sim_tracker.summary(),
            error=runtime_state.sim_error,
        )

    def get_status(self) -> SimulationStatusResponse:
        with runtime_state._lock:
            return self._build_status_unlocked()

    def _status_envelope(
        self,
        status: SimulationStatusResponse,
        env_type: str = "status",
        meta: Optional[dict[str, Any]] = None,
    ) -> WsEnvelope:
        return WsEnvelope(
            type=env_type,  # type: ignore[arg-type]
            source="simulation",
            alert=None,
            terminal_line=None,
            stats=status.stats,
            progress=status.progress,
            incidents=status.incidents,
            meta=meta,
        )

    # ------------------------------------------------------------------
    # Control plane: start / pause / resume / stop
    # ------------------------------------------------------------------
    async def start_simulation(self, req: SimulationStartRequest) -> SimulationStatusResponse:
        df = self._load_filtered_dataframe(req)
        total_flows = len(df)
        stale_thread: Optional[threading.Thread] = None

        with runtime_state._lock:
            if runtime_state.sim_state in {"running", "paused"}:
                raise SimulationConflictError(
                    f"Cannot start simulation while state is '{runtime_state.sim_state}'."
                )
            if self._worker_thread is not None and self._worker_thread.is_alive():
                stale_thread = self._worker_thread

        if stale_thread is not None:
            await asyncio.to_thread(stale_thread.join, 2.0)

        loop = asyncio.get_running_loop()

        with runtime_state._lock:
            if runtime_state.sim_state in {"running", "paused"}:
                raise SimulationConflictError(
                    f"Cannot start simulation while state is '{runtime_state.sim_state}'."
                )
            self._active_run_id += 1
            run_id = self._active_run_id
            self._stop_event.clear()
            self._run_gate.set()

            runtime_state._last_active_domain = "simulation"
            runtime_state.sim_state = "running"
            runtime_state.sim_dataset_id = req.dataset_id
            runtime_state.sim_mode = req.mode
            runtime_state.sim_speed = float(req.speed)
            runtime_state.sim_error = None
            runtime_state.sim_stats = {
                "total_flows": 0,
                "total_alerts": 0,
                "malicious_flows": 0,
                "normal_flows": 0,
                "sum_predict_ms": 0.0,
                "avg_predict_ms": 0.0,
            }
            runtime_state.sim_progress = {
                "processed_flows": 0,
                "total_flows": total_flows,
                "percent": 0.0 if total_flows > 0 else 100.0,
                "state": "running",
            }
            runtime_state.sim_tracker = detect_core.IncidentTracker()
            runtime_state.sim_alerts.clear()

            status = self._build_status_unlocked()
            worker = threading.Thread(
                target=self._run_worker,
                args=(run_id, df, req, loop),
                name=f"cybersentinel-sim-{run_id}",
                daemon=True,
            )
            self._worker_thread = worker
            worker.start()

        await ws_manager.broadcast(
            self._status_envelope(
                status,
                meta={
                    "state": "running",
                    "dataset": req.dataset_id,
                    "mode": req.mode,
                    "speed": req.speed,
                },
            )
        )
        return status

    async def pause_simulation(self) -> SimulationStatusResponse:
        with runtime_state._lock:
            if runtime_state.sim_state != "running":
                raise SimulationConflictError(
                    f"Cannot pause simulation from state '{runtime_state.sim_state}'."
                )
            self._run_gate.clear()
            runtime_state.sim_state = "paused"
            runtime_state.sim_progress["state"] = "paused"
            status = self._build_status_unlocked()

        await ws_manager.broadcast(
            self._status_envelope(
                status,
                meta={"state": "paused", "dataset": status.dataset_id, "mode": status.mode},
            )
        )
        return status

    async def resume_simulation(self) -> SimulationStatusResponse:
        with runtime_state._lock:
            if runtime_state.sim_state != "paused":
                raise SimulationConflictError(
                    f"Cannot resume simulation from state '{runtime_state.sim_state}'."
                )
            runtime_state._last_active_domain = "simulation"
            runtime_state.sim_state = "running"
            runtime_state.sim_progress["state"] = "running"
            self._run_gate.set()
            status = self._build_status_unlocked()

        await ws_manager.broadcast(
            self._status_envelope(
                status,
                meta={"state": "running", "dataset": status.dataset_id, "mode": status.mode},
            )
        )
        return status

    async def stop_simulation(self) -> SimulationStatusResponse:
        with runtime_state._lock:
            if runtime_state.sim_state not in {"running", "paused"}:
                raise SimulationConflictError(
                    f"Cannot stop simulation from state '{runtime_state.sim_state}'."
                )
            self._stop_event.set()
            self._run_gate.set()
            runtime_state.sim_state = "stopped"
            runtime_state.sim_progress["state"] = "stopped"
            worker = self._worker_thread

        if worker is not None and worker.is_alive():
            await asyncio.to_thread(worker.join, 5.0)

        with runtime_state._lock:
            status = self._build_status_unlocked()

        await ws_manager.broadcast(
            self._status_envelope(
                status,
                meta={
                    "state": "stopped",
                    "stopped": True,
                    "dataset": status.dataset_id,
                    "mode": status.mode,
                },
            )
        )
        return status

    async def force_stop_if_active(self) -> None:
        """Stop any active simulation cleanly (used by test/shutdown cleanup)."""
        with runtime_state._lock:
            is_active = runtime_state.sim_state in {"running", "paused"}
            self._stop_event.set()
            self._run_gate.set()
            if is_active:
                runtime_state.sim_state = "stopped"
                runtime_state.sim_progress["state"] = "stopped"
            worker = self._worker_thread

        if worker is not None and worker.is_alive():
            await asyncio.to_thread(worker.join, 5.0)

    # ------------------------------------------------------------------
    # Worker execution (background thread)
    # ------------------------------------------------------------------
    def _wait_gate_and_pace(self, run_id: int, pace_s: float) -> bool:
        """Wait for pause gate and pace interval; returns False if stopped or superseded."""
        while True:
            if self._stop_event.is_set() or run_id != self._active_run_id:
                return False
            if runtime_state.sim_state == "idle":
                return False
            if not self._run_gate.is_set():
                self._run_gate.wait(timeout=0.05)
                continue
            break

        if pace_s <= 0.0:
            return True

        deadline = time.monotonic() + pace_s
        while True:
            if self._stop_event.is_set() or run_id != self._active_run_id:
                return False
            if runtime_state.sim_state == "idle":
                return False
            if not self._run_gate.is_set():
                self._run_gate.wait(timeout=0.05)
                # Shift deadline forward while paused so remaining pace resumes cleanly
                deadline = time.monotonic() + pace_s
                continue
            remaining = deadline - time.monotonic()
            if remaining <= 0.0:
                return True
            if self._stop_event.wait(timeout=min(remaining, 0.05)):
                return False

    def _record_step_and_emit(
        self,
        run_id: int,
        loop: asyncio.AbstractEventLoop,
        dataset_id: str,
        mode: str,
        processed_flows: int,
        total_rows: int,
        predict_ms: float,
        alert: Optional[dict[str, Any]] = None,
        feat_snapshot: Optional[dict[str, float]] = None,
        ident: Optional[dict[str, Any]] = None,
        rule_fired: bool = False,
        ml_label: Optional[str] = None,
        emit_status_if_normal: bool = False,
    ) -> bool:
        envelope: Optional[WsEnvelope] = None
        with runtime_state._lock:
            if (
                self._stop_event.is_set()
                or run_id != self._active_run_id
                or runtime_state.sim_state in {"idle", "stopped"}
            ):
                return False

            st = runtime_state.sim_stats
            st["total_flows"] += 1
            st["sum_predict_ms"] += float(predict_ms)
            st["avg_predict_ms"] = st["sum_predict_ms"] / max(st["total_flows"], 1)

            item: Optional[dict[str, Any]] = None
            if alert is not None:
                st["total_alerts"] += 1
                st["malicious_flows"] += 1
                fid = runtime_state.next_flow_id("sim")
                item = runtime_state.record_sim_alert(
                    alert=alert,
                    flow_id=fid,
                    flow_features=feat_snapshot,
                    ident=ident,
                    rule_fired=rule_fired,
                    ml_label=ml_label,
                    dataset=dataset_id,
                    mode=mode,
                )
            else:
                st["normal_flows"] += 1

            pct = round((processed_flows / total_rows) * 100.0, 2) if total_rows > 0 else 100.0
            runtime_state.sim_progress = {
                "processed_flows": int(processed_flows),
                "total_flows": int(total_rows),
                "percent": pct,
                "state": runtime_state.sim_state,
            }
            stats_model = _public_stats_model(st)
            progress_model = ProgressSchema(**runtime_state.sim_progress)
            incidents = runtime_state.sim_tracker.summary()

            if item is not None:
                envelope = WsEnvelope(
                    type="alert",
                    source="simulation",
                    alert=AlertSchema(**item["alert"]),
                    terminal_line=item["terminal_line"],
                    stats=stats_model,
                    progress=progress_model,
                    incidents=incidents,
                    meta={
                        "flow_id": item["flow_id"],
                        "dataset": dataset_id,
                        "mode": mode,
                        "rule_fired": rule_fired,
                        "ml_label": ml_label,
                    },
                )
            elif emit_status_if_normal:
                envelope = WsEnvelope(
                    type="status",
                    source="simulation",
                    alert=None,
                    terminal_line=None,
                    stats=stats_model,
                    progress=progress_model,
                    incidents=incidents,
                    meta={"dataset": dataset_id, "mode": mode},
                )

        if envelope is not None:
            ws_manager.broadcast_from_thread(loop, envelope)
        return True

    def _run_hybrid_loop(
        self,
        run_id: int,
        df: pd.DataFrame,
        req: SimulationStartRequest,
        loop: asyncio.AbstractEventLoop,
        model: Any,
        feat_order: list[str],
        classes: list[str],
    ) -> None:
        has_timestamps = "bidirectional_last_seen_ms" in df.columns
        total_rows = len(df)
        prev_ts: Optional[float] = None

        for idx, row_tuple in enumerate(df.itertuples(index=False)):
            row = row_tuple._asdict()
            curr_ts: Optional[float] = None
            if has_timestamps:
                raw_ts = row.get("bidirectional_last_seen_ms")
                if raw_ts is not None and pd.notna(raw_ts):
                    curr_ts = float(raw_ts)

            pace_s = self._compute_pace_seconds(curr_ts, prev_ts, has_timestamps, req.speed)
            if curr_ts is not None:
                prev_ts = curr_ts

            if not self._wait_gate_and_pace(run_id, pace_s):
                return

            ml_label, conf, ms = detect_core.predict_row(model, feat_order, classes, row)
            label = ml_label
            rule_fired = False
            rl = detect_core.rule_label(row)
            if rl != detect_core.NORMAL:
                label = rl
                rule_fired = True

            processed = idx + 1
            if label != detect_core.NORMAL:
                alert = detect_core.make_alert(
                    {
                        "src_ip": row["src_ip"],
                        "dst_ip": row["dst_ip"],
                        "dst_port": row["dst_port"],
                    },
                    label,
                    conf,
                    ms,
                    delay_s=0.0,
                )
                feat_snap, ident = _extract_flow_snapshot(row, feat_order)
                ok = self._record_step_and_emit(
                    run_id=run_id,
                    loop=loop,
                    dataset_id=req.dataset_id,
                    mode=req.mode,
                    processed_flows=processed,
                    total_rows=total_rows,
                    predict_ms=ms,
                    alert=alert,
                    feat_snapshot=feat_snap,
                    ident=ident,
                    rule_fired=rule_fired,
                    ml_label=ml_label,
                )
            else:
                emit_status = (processed % _STATUS_EMIT_EVERY == 0) or (processed == total_rows)
                ok = self._record_step_and_emit(
                    run_id=run_id,
                    loop=loop,
                    dataset_id=req.dataset_id,
                    mode=req.mode,
                    processed_flows=processed,
                    total_rows=total_rows,
                    predict_ms=ms,
                    emit_status_if_normal=emit_status,
                )
            if not ok:
                return
            if req.speed <= 0.0 and processed % _BURST_CHUNK_SIZE == 0:
                time.sleep(0.005)

    def _run_ml_only_loop(
        self,
        run_id: int,
        df: pd.DataFrame,
        req: SimulationStartRequest,
        loop: asyncio.AbstractEventLoop,
        model: Any,
        feat_order: list[str],
        classes: list[str],
    ) -> None:
        """Integrate detect_core.replay(df) directly over slices for progressive streaming."""
        has_timestamps = "bidirectional_last_seen_ms" in df.columns
        total_rows = len(df)
        chunk_size = _BURST_CHUNK_SIZE if req.speed <= 0.0 else 1
        prev_ts: Optional[float] = None

        for start in range(0, total_rows, chunk_size):
            end = min(start + chunk_size, total_rows)
            slice_df = df.iloc[start:end]

            pace_s = 0.0
            if req.speed > 0.0:
                curr_ts: Optional[float] = None
                if has_timestamps:
                    raw_ts = slice_df.iloc[0].get("bidirectional_last_seen_ms")
                    if raw_ts is not None and pd.notna(raw_ts):
                        curr_ts = float(raw_ts)
                pace_s = self._compute_pace_seconds(curr_ts, prev_ts, has_timestamps, req.speed)
                if curr_ts is not None:
                    prev_ts = curr_ts

            if not self._wait_gate_and_pace(run_id, pace_s):
                return

            t0 = time.perf_counter()
            slice_alerts, _ = detect_core.replay(
                slice_df,
                model=model,
                feat_order=feat_order,
                classes=classes,
            )
            chunk_elapsed_ms = (time.perf_counter() - t0) * 1000.0

            slice_rows = [r._asdict() for r in slice_df.itertuples(index=False)]
            alert_by_rel_idx: dict[int, dict[str, Any]] = {}
            scan_idx = 0
            for alert in slice_alerts:
                target = (
                    str(alert["attacker_ip"]),
                    str(alert["victim_ip"]),
                    int(alert["dst_port"]),
                )
                while scan_idx < len(slice_rows):
                    cand = slice_rows[scan_idx]
                    cand_key = (
                        str(cand["src_ip"]),
                        str(cand["dst_ip"]),
                        int(cand["dst_port"]),
                    )
                    if cand_key == target:
                        alert_by_rel_idx[scan_idx] = alert
                        scan_idx += 1
                        break
                    scan_idx += 1

            per_normal_ms = chunk_elapsed_ms / max(len(slice_rows), 1)
            for rel_idx, row in enumerate(slice_rows):
                processed = start + rel_idx + 1
                alert = alert_by_rel_idx.get(rel_idx)
                if alert is not None:
                    feat_snap, ident = _extract_flow_snapshot(row, feat_order)
                    ok = self._record_step_and_emit(
                        run_id=run_id,
                        loop=loop,
                        dataset_id=req.dataset_id,
                        mode=req.mode,
                        processed_flows=processed,
                        total_rows=total_rows,
                        predict_ms=float(alert["predict_ms"]),
                        alert=alert,
                        feat_snapshot=feat_snap,
                        ident=ident,
                        rule_fired=False,
                        ml_label=alert["label"],
                    )
                else:
                    emit_status = (
                        (chunk_size > 1 and rel_idx == len(slice_rows) - 1)
                        or (processed % _STATUS_EMIT_EVERY == 0)
                        or (processed == total_rows)
                    )
                    ok = self._record_step_and_emit(
                        run_id=run_id,
                        loop=loop,
                        dataset_id=req.dataset_id,
                        mode=req.mode,
                        processed_flows=processed,
                        total_rows=total_rows,
                        predict_ms=per_normal_ms,
                        emit_status_if_normal=emit_status,
                    )
                if not ok:
                    return
            if req.speed <= 0.0:
                time.sleep(0.005)

    def _run_worker(
        self,
        run_id: int,
        df: pd.DataFrame,
        req: SimulationStartRequest,
        loop: asyncio.AbstractEventLoop,
    ) -> None:
        try:
            model, feat_order, classes = get_model_bundle()
            if req.mode == "ml_only":
                self._run_ml_only_loop(run_id, df, req, loop, model, feat_order, classes)
            else:
                self._run_hybrid_loop(run_id, df, req, loop, model, feat_order, classes)
        except Exception as exc:
            err_status: Optional[SimulationStatusResponse] = None
            with runtime_state._lock:
                if run_id == self._active_run_id and runtime_state.sim_state != "idle":
                    runtime_state.sim_state = "error"
                    runtime_state.sim_error = str(exc)
                    runtime_state.sim_progress["state"] = "error"
                    err_status = self._build_status_unlocked()
            if err_status is not None:
                ws_manager.broadcast_from_thread(
                    loop,
                    self._status_envelope(
                        err_status,
                        env_type="error",
                        meta={"error": str(exc), "dataset": req.dataset_id, "mode": req.mode},
                    ),
                )
            return

        done_status: Optional[SimulationStatusResponse] = None
        with runtime_state._lock:
            if (
                not self._stop_event.is_set()
                and run_id == self._active_run_id
                and runtime_state.sim_state in {"running", "paused"}
            ):
                runtime_state.sim_state = "completed"
                runtime_state.sim_progress["state"] = "completed"
                if runtime_state.sim_progress["total_flows"] == 0:
                    runtime_state.sim_progress["percent"] = 100.0
                done_status = self._build_status_unlocked()

        if done_status is not None:
            ws_manager.broadcast_from_thread(
                loop,
                self._status_envelope(
                    done_status,
                    meta={
                        "state": "completed",
                        "completed": True,
                        "dataset": req.dataset_id,
                        "mode": req.mode,
                    },
                ),
            )


simulation_service = SimulationService()
