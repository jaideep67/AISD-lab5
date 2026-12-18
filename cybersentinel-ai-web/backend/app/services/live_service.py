"""Live monitoring orchestrator: simulated-live replay, VM ingest, and optional CSV tailing."""
from __future__ import annotations

import asyncio
import csv
import os
from pathlib import Path
from typing import Any, Optional

import pandas as pd

from app.core.schemas import (
    AlertSchema,
    LiveIngestRequest,
    LiveIngestResponse,
    LiveStartRequest,
    LiveStatusResponse,
    WsEnvelope,
)
from app.core.state import runtime_state
from app.core.v2_bridge import DATA_FLOWS_DIR, detect_core, get_model_bundle
from app.core.ws_manager import ws_manager


class LiveStreamConflictError(RuntimeError):
    """Raised when starting a simulated-live stream while another live stream is active."""


class LiveDatasetNotFoundError(FileNotFoundError):
    """Raised when the requested dataset CSV does not exist inside DATA_FLOWS_DIR."""


class LiveStreamService:
    """Coordinates simulated-live paced streaming, VM alert ingestion, and CSV tailing."""

    def __init__(self) -> None:
        self._task: Optional[asyncio.Task[Any]] = None
        self._stop_event: Optional[asyncio.Event] = None
        self._tail_task: Optional[asyncio.Task[Any]] = None
        self._tail_stop: Optional[asyncio.Event] = None
        self._lock = asyncio.Lock()

    def _resolve_scenario(self, req: LiveStartRequest) -> tuple[str, Optional[str], str]:
        if req.scenario == "real_benign":
            dataset_id = req.dataset_id or "real_benign_holdout_flows.csv"
            split_filter = req.split_filter
            interface = "enp0s3"
        else:
            dataset_id = req.dataset_id or "all_flows_v4.csv"
            if req.split_filter is not None:
                split_filter = req.split_filter
            else:
                split_filter = "test_unseen" if dataset_id == "all_flows_v4.csv" else None
            interface = "enp0s8"
        return dataset_id, split_filter, interface

    def _load_filtered_dataframe(
        self,
        dataset_id: str,
        split_filter: Optional[str],
        round_filter: Optional[int],
        max_flows: Optional[int],
    ) -> pd.DataFrame:
        base_dir = DATA_FLOWS_DIR.resolve()
        candidate = (DATA_FLOWS_DIR / dataset_id).resolve()
        if candidate.parent != base_dir or not candidate.is_file():
            raise LiveDatasetNotFoundError(f"Dataset not found: {dataset_id}")

        df = pd.read_csv(candidate)
        if split_filter and "split" in df.columns:
            df = df[df["split"] == split_filter]
        if round_filter is not None and "round" in df.columns:
            df = df[df["round"] == round_filter]
        if max_flows is not None and max_flows > 0:
            df = df.head(max_flows)
        return df.reset_index(drop=True)

    @staticmethod
    def _compute_pace_seconds(
        curr_ts: Optional[float],
        prev_ts: Optional[float],
        has_timestamps: bool,
        speed: float,
        flows_per_sec: float,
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
        return (1.0 / max(flows_per_sec, 0.1)) / speed

    async def start_simulated_live(self, req: LiveStartRequest) -> LiveStatusResponse:
        async with self._lock:
            if runtime_state.live_running:
                if not req.replace:
                    raise LiveStreamConflictError(
                        "A live stream is already running. Stop it or set replace=true."
                    )
                await self._stop_unlocked()

            dataset_id, split_filter, interface = self._resolve_scenario(req)
            df = self._load_filtered_dataframe(
                dataset_id=dataset_id,
                split_filter=split_filter,
                round_filter=req.round_filter,
                max_flows=req.max_flows,
            )

            runtime_state.start_simulated_live_session(
                scenario=req.scenario,
                interface=interface,
                mode=req.mode,
                dataset_id=dataset_id,
                total_flows=len(df),
            )

            stop_event = asyncio.Event()
            self._stop_event = stop_event
            self._task = asyncio.create_task(
                self._run_simulated_loop(
                    df=df,
                    req=req,
                    dataset_id=dataset_id,
                    interface=interface,
                    stop_event=stop_event,
                )
            )

            status = runtime_state.get_live_status_dict()
            await ws_manager.broadcast(
                WsEnvelope(
                    type="status",
                    source="simulated_live",
                    alert=None,
                    terminal_line=None,
                    stats=status["stats"],
                    progress=status["progress"],
                    incidents=[],
                    meta={
                        "scenario": req.scenario,
                        "dataset": dataset_id,
                        "mode": req.mode,
                        "interface": interface,
                    },
                )
            )
            return LiveStatusResponse(**status)

    async def _run_simulated_loop(
        self,
        df: pd.DataFrame,
        req: LiveStartRequest,
        dataset_id: str,
        interface: str,
        stop_event: asyncio.Event,
    ) -> None:
        model, feat_order, classes = get_model_bundle()
        has_timestamps = "bidirectional_last_seen_ms" in df.columns
        total_rows = len(df)
        prev_ts: Optional[float] = None
        extra_cols = ("win_rst_ratio_10s", "win_flows_10s")

        try:
            for idx, row_tuple in enumerate(df.itertuples(index=False)):
                if stop_event.is_set():
                    break

                row = row_tuple._asdict()
                curr_ts: Optional[float] = None
                if has_timestamps:
                    raw_ts = row.get("bidirectional_last_seen_ms")
                    if raw_ts is not None and pd.notna(raw_ts):
                        curr_ts = float(raw_ts)

                pace_s = self._compute_pace_seconds(
                    curr_ts=curr_ts,
                    prev_ts=prev_ts,
                    has_timestamps=has_timestamps,
                    speed=req.speed,
                    flows_per_sec=req.flows_per_sec,
                )
                if curr_ts is not None:
                    prev_ts = curr_ts

                if pace_s > 0.0:
                    try:
                        await asyncio.wait_for(stop_event.wait(), timeout=pace_s)
                        break
                    except asyncio.TimeoutError:
                        pass
                elif idx % 25 == 0:
                    await asyncio.sleep(0)

                if stop_event.is_set():
                    break

                ml_label, conf, ms = detect_core.predict_row(model, feat_order, classes, row)
                label = ml_label
                rule_fired = False
                if req.mode == "hybrid":
                    rl = detect_core.rule_label(row)
                    if rl != detect_core.NORMAL:
                        label = rl
                        rule_fired = True

                is_alert = label != detect_core.NORMAL
                if is_alert:
                    alert = detect_core.make_alert(
                        {
                            "src_ip": row["src_ip"],
                            "dst_ip": row["dst_ip"],
                            "dst_port": row["dst_port"],
                        },
                        label,
                        conf,
                        ms,
                        delay_s=round(pace_s, 2),
                    )
                    tline = detect_core.alert_text(alert)
                    fid = runtime_state.next_flow_id("simlive")
                    feat_snapshot = {
                        k: float(row[k])
                        for k in (*feat_order, *extra_cols)
                        if k in row and pd.notna(row[k])
                    }
                    ident = {
                        "src_ip": str(row["src_ip"]),
                        "src_port": int(row.get("src_port", 0)),
                        "dst_ip": str(row["dst_ip"]),
                        "dst_port": int(row["dst_port"]),
                    }
                    snap = runtime_state.record_live_flow_step(
                        is_alert=True,
                        predict_ms=ms,
                        processed_flows=idx + 1,
                        total_flows=total_rows,
                        alert=alert,
                        terminal_line=tline,
                        flow_id=fid,
                        flow_features=feat_snapshot,
                        ident=ident,
                        rule_fired=rule_fired,
                        ml_label=ml_label,
                        mode=req.mode,
                    )
                    await ws_manager.broadcast(
                        WsEnvelope(
                            type="alert",
                            source="simulated_live",
                            alert=AlertSchema(**alert),
                            terminal_line=tline,
                            stats=snap["stats"],
                            progress=snap["progress"],
                            incidents=snap["incidents"],
                            meta={
                                "flow_id": fid,
                                "dataset": dataset_id,
                                "mode": req.mode,
                                "rule_fired": rule_fired,
                                "ml_label": ml_label,
                                "interface": interface,
                            },
                        )
                    )
                else:
                    snap = runtime_state.record_live_flow_step(
                        is_alert=False,
                        predict_ms=ms,
                        processed_flows=idx + 1,
                        total_flows=total_rows,
                        mode=req.mode,
                    )
                    if (idx + 1) % 20 == 0 or (idx + 1) == total_rows:
                        await ws_manager.broadcast(
                            WsEnvelope(
                                type="status",
                                source="simulated_live",
                                alert=None,
                                terminal_line=None,
                                stats=snap["stats"],
                                progress=snap["progress"],
                                incidents=snap["incidents"],
                                meta={
                                    "dataset": dataset_id,
                                    "mode": req.mode,
                                    "interface": interface,
                                },
                            )
                        )
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            status = runtime_state.stop_live_session(final_state="error")
            await ws_manager.broadcast(
                WsEnvelope(
                    type="error",
                    source="simulated_live",
                    alert=None,
                    terminal_line=None,
                    stats=status["stats"],
                    progress=status["progress"],
                    incidents=runtime_state.get_live_incidents(),
                    meta={"error": str(exc)},
                )
            )
            return
        finally:
            if not stop_event.is_set() and runtime_state.live_running:
                status = runtime_state.stop_live_session(final_state="completed")
                await ws_manager.broadcast(
                    WsEnvelope(
                        type="status",
                        source="simulated_live",
                        alert=None,
                        terminal_line=None,
                        stats=status["stats"],
                        progress=status["progress"],
                        incidents=runtime_state.get_live_incidents(),
                        meta={
                            "dataset": dataset_id,
                            "mode": req.mode,
                            "interface": interface,
                            "completed": True,
                        },
                    )
                )

    async def _stop_unlocked(self) -> LiveStatusResponse:
        if self._stop_event is not None:
            self._stop_event.set()
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        self._stop_event = None

        status = runtime_state.stop_live_session(final_state="stopped")
        src = status["source"] or "simulated_live"
        await ws_manager.broadcast(
            WsEnvelope(
                type="status",
                source=src,
                alert=None,
                terminal_line=None,
                stats=status["stats"],
                progress=status["progress"],
                incidents=runtime_state.get_live_incidents(),
                meta={
                "stopped": True,
                "running": False,
                "interface": status.get("interface"),
            },
            )
        )
        return LiveStatusResponse(**status)

    async def stop_live(self) -> LiveStatusResponse:
        async with self._lock:
            return await self._stop_unlocked()

    async def ingest_vm_alerts(self, req: LiveIngestRequest) -> LiveIngestResponse:
        # Cancel any running simulated-live stream if real VM alerts arrive
        if runtime_state.live_running and runtime_state.live_source == "simulated_live":
            await self.stop_live()

        alert_dicts = [a.model_dump() for a in req.alerts]
        res = runtime_state.record_vm_ingest(
            interface=req.interface,
            alerts=alert_dicts,
            total_flows_seen=req.total_flows_seen,
            flow_features_list=req.flow_features,
        )

        for item in res["items"]:
            await ws_manager.broadcast(
                WsEnvelope(
                    type="alert",
                    source="live_vm",
                    alert=AlertSchema(**item["alert"]),
                    terminal_line=item["terminal_line"],
                    stats=res["stats"],
                    progress=None,
                    incidents=res["incidents"],
                    meta={
                        "flow_id": item["flow_id"],
                        "interface": req.interface,
                        "mode": "hybrid",
                        "vm_last_heartbeat": res["vm_last_heartbeat"],
                    },
                )
            )

        if not res["items"]:
            await ws_manager.broadcast(
                WsEnvelope(
                    type="heartbeat",
                    source="live_vm",
                    alert=None,
                    terminal_line=None,
                    stats=res["stats"],
                    progress=None,
                    incidents=res["incidents"],
                    meta={
                        "interface": req.interface,
                        "vm_last_heartbeat": res["vm_last_heartbeat"],
                    },
                )
            )

        return LiveIngestResponse(
            accepted=len(res["items"]),
            total_alerts=res["stats"]["total_alerts"],
            incidents_count=len(res["incidents"]),
        )

    async def start_csv_tailer(self, csv_path: str, interface: str = "enp0s8") -> None:
        """Optionally tail CYBERSENTINEL_LIVE_CSV and ingest new rows into live_vm."""
        if not csv_path:
            return
        await self.stop_csv_tailer()
        stop_ev = asyncio.Event()
        self._tail_stop = stop_ev
        self._tail_task = asyncio.create_task(
            self._tail_csv_loop(Path(csv_path), interface, stop_ev)
        )

    async def stop_csv_tailer(self) -> None:
        if self._tail_stop is not None:
            self._tail_stop.set()
        if self._tail_task is not None and not self._tail_task.done():
            self._tail_task.cancel()
            try:
                await self._tail_task
            except asyncio.CancelledError:
                pass
        self._tail_task = None
        self._tail_stop = None

    async def _tail_csv_loop(
        self,
        path: Path,
        interface: str,
        stop_event: asyncio.Event,
    ) -> None:
        offset = 0
        header: Optional[list[str]] = None
        partial = ""

        if path.exists():
            with path.open("r", encoding="utf-8", errors="replace") as fh:
                first = fh.readline()
                if first:
                    header = next(csv.reader([first]))
                fh.seek(0, os.SEEK_END)
                offset = fh.tell()

        while not stop_event.is_set():
            if path.exists():
                size = path.stat().st_size
                if size < offset:
                    offset = 0
                    header = None
                    partial = ""
                if size > offset:
                    with path.open("r", encoding="utf-8", errors="replace") as fh:
                        fh.seek(offset)
                        chunk = fh.read()
                        offset = fh.tell()
                    lines = (partial + chunk).splitlines(keepends=True)
                    partial = ""
                    if lines and not lines[-1].endswith(("\n", "\r")):
                        partial = lines.pop()

                    parsed_alerts: list[AlertSchema] = []
                    for line in lines:
                        stripped = line.strip()
                        if not stripped:
                            continue
                        vals = next(csv.reader([stripped]))
                        if header is None or vals[:4] == ["time", "attacker_ip", "victim_ip", "dst_port"]:
                            header = vals
                            continue
                        if len(vals) != len(header):
                            continue
                        row = dict(zip(header, vals))
                        try:
                            parsed_alerts.append(
                                AlertSchema(
                                    time=str(row["time"]).strip(),
                                    attacker_ip=str(row["attacker_ip"]).strip(),
                                    victim_ip=str(row["victim_ip"]).strip(),
                                    dst_port=int(row["dst_port"]),
                                    label=str(row["label"]).strip().lower(),
                                    confidence=round(float(row["confidence"]), 3),
                                    predict_ms=round(float(row["predict_ms"]), 3),
                                    delay_s=round(float(row["delay_s"]), 2),
                                )
                            )
                        except Exception:
                            continue
                    if parsed_alerts:
                        await self.ingest_vm_alerts(
                            LiveIngestRequest(interface=interface, alerts=parsed_alerts)
                        )
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=0.25)
                break
            except asyncio.TimeoutError:
                pass


live_service = LiveStreamService()
