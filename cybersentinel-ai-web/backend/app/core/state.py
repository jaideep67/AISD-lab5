"""Thread-safe and async-safe runtime state, ring buffers, and flow context store."""
from __future__ import annotations

from collections import OrderedDict, deque
from datetime import datetime, timezone
import threading
from typing import Any, Optional

from app.core.v2_bridge import detect_core


def _empty_stats() -> dict[str, Any]:
    return {
        "total_flows": 0,
        "total_alerts": 0,
        "malicious_flows": 0,
        "normal_flows": 0,
        "sum_predict_ms": 0.0,
        "avg_predict_ms": 0.0,
    }


def _public_stats(raw: dict[str, Any]) -> dict[str, Any]:
    return {
        "total_flows": int(raw["total_flows"]),
        "total_alerts": int(raw["total_alerts"]),
        "malicious_flows": int(raw["malicious_flows"]),
        "normal_flows": int(raw["normal_flows"]),
        "avg_predict_ms": round(float(raw["avg_predict_ms"]), 3),
    }


def _empty_progress(state: str = "idle", total_flows: int = 0) -> dict[str, Any]:
    return {
        "processed_flows": 0,
        "total_flows": int(total_flows),
        "percent": 0.0,
        "state": state,
    }


class RuntimeState:
    """Shared in-memory runtime state across Live, Simulation, WebSocket, and Triage."""

    def __init__(self, max_alerts: int = 500, max_flow_contexts: int = 2000) -> None:
        self._lock = threading.RLock()
        self.max_alerts = max_alerts
        self.max_flow_contexts = max_flow_contexts
        self._flow_seq = 0
        self.reset_all()

    def reset_all(self) -> None:
        with self._lock:
            self.live_running: bool = False
            self.live_source: Optional[str] = None
            self.live_scenario: Optional[str] = None
            self.live_interface: Optional[str] = None
            self.live_mode: Optional[str] = None
            self.live_dataset: Optional[str] = None
            self.live_stats: dict[str, Any] = _empty_stats()
            self.live_progress: Optional[dict[str, Any]] = None
            self.live_vm_last_heartbeat: Optional[str] = None
            self.live_tracker = detect_core.IncidentTracker()
            self.live_alerts: deque[dict[str, Any]] = deque(maxlen=self.max_alerts)

            self.sim_state: str = "idle"
            self.sim_dataset_id: Optional[str] = None
            self.sim_mode: str = "hybrid"
            self.sim_speed: float = 10.0
            self.sim_stats: dict[str, Any] = _empty_stats()
            self.sim_progress: dict[str, Any] = _empty_progress("idle", 0)
            self.sim_tracker = detect_core.IncidentTracker()
            self.sim_alerts: deque[dict[str, Any]] = deque(maxlen=self.max_alerts)
            self.sim_error: Optional[str] = None
            self._last_active_domain: Optional[str] = None

            self.flow_contexts: OrderedDict[str, dict[str, Any]] = OrderedDict()

    def next_flow_id(self, prefix: str = "flow") -> str:
        with self._lock:
            self._flow_seq += 1
            return f"{prefix}-{self._flow_seq:06d}"

    def _store_flow_context(self, flow_id: str, ctx: dict[str, Any]) -> None:
        self.flow_contexts[flow_id] = ctx
        self.flow_contexts.move_to_end(flow_id)
        while len(self.flow_contexts) > self.max_flow_contexts:
            self.flow_contexts.popitem(last=False)

    # ------------------------------------------------------------------
    # Live session lifecycle
    # ------------------------------------------------------------------
    def start_simulated_live_session(
        self,
        scenario: str,
        interface: str,
        mode: str,
        dataset_id: str,
        total_flows: int,
    ) -> None:
        with self._lock:
            self._last_active_domain = "live"
            self.live_running = True
            self.live_source = "simulated_live"
            self.live_scenario = scenario
            self.live_interface = interface
            self.live_mode = mode
            self.live_dataset = dataset_id
            self.live_stats = _empty_stats()
            self.live_progress = _empty_progress("running", total_flows)
            self.live_vm_last_heartbeat = None
            self.live_tracker = detect_core.IncidentTracker()
            self.live_alerts.clear()

    def ensure_live_vm_session(self, interface: str) -> None:
        with self._lock:
            self._last_active_domain = "live"
            now_iso = datetime.now(timezone.utc).isoformat()
            if self.live_source != "live_vm":
                self.live_source = "live_vm"
                self.live_scenario = "live_vm_capture"
                self.live_mode = "hybrid"
                self.live_dataset = None
                self.live_stats = _empty_stats()
                self.live_progress = None
                self.live_tracker = detect_core.IncidentTracker()
                self.live_alerts.clear()
            self.live_running = True
            self.live_interface = interface
            self.live_progress = None
            self.live_vm_last_heartbeat = now_iso

    def stop_live_session(self, final_state: str = "stopped") -> dict[str, Any]:
        with self._lock:
            self.live_running = False
            if self.live_progress is not None:
                self.live_progress["state"] = final_state
                if final_state == "completed" and self.live_progress.get("total_flows", 0) == 0:
                    self.live_progress["percent"] = 100.0
            return self.get_live_status_dict()

    def record_live_flow_step(
        self,
        is_alert: bool,
        predict_ms: float,
        processed_flows: int,
        total_flows: int,
        alert: Optional[dict[str, Any]] = None,
        terminal_line: Optional[str] = None,
        flow_id: Optional[str] = None,
        flow_features: Optional[dict[str, Any]] = None,
        ident: Optional[dict[str, Any]] = None,
        rule_fired: Optional[bool] = None,
        ml_label: Optional[str] = None,
        mode: Optional[str] = None,
    ) -> dict[str, Any]:
        with self._lock:
            st = self.live_stats
            st["total_flows"] += 1
            st["sum_predict_ms"] += float(predict_ms)
            st["avg_predict_ms"] = st["sum_predict_ms"] / max(st["total_flows"], 1)
            if is_alert and alert is not None:
                st["total_alerts"] += 1
                st["malicious_flows"] += 1
                self.live_tracker.add(alert)
                fid = flow_id or self.next_flow_id("simlive")
                item = {
                    "flow_id": fid,
                    "source": "simulated_live",
                    "alert": dict(alert),
                    "terminal_line": terminal_line or detect_core.alert_text(alert),
                    "rule_fired": rule_fired,
                    "ml_label": ml_label,
                    "interface": self.live_interface,
                }
                self.live_alerts.appendleft(item)
                self._store_flow_context(
                    fid,
                    {
                        "flow_id": fid,
                        "source": "simulated_live",
                        "alert": dict(alert),
                        "features": dict(flow_features or {}),
                        "ident": dict(ident or {}),
                        "rule_fired": rule_fired,
                        "ml_label": ml_label,
                        "mode": mode or self.live_mode,
                        "dataset": self.live_dataset,
                        "interface": self.live_interface,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    },
                )
            else:
                st["normal_flows"] += 1

            pct = round((processed_flows / total_flows) * 100.0, 2) if total_flows > 0 else 100.0
            self.live_progress = {
                "processed_flows": int(processed_flows),
                "total_flows": int(total_flows),
                "percent": pct,
                "state": "running" if self.live_running else "completed",
            }
            return {
                "stats": _public_stats(st),
                "progress": dict(self.live_progress),
                "incidents": self.live_tracker.summary(),
            }

    def record_vm_ingest(
        self,
        interface: str,
        alerts: list[dict[str, Any]],
        total_flows_seen: Optional[int] = None,
        flow_features_list: Optional[list[dict[str, Any]]] = None,
    ) -> dict[str, Any]:
        with self._lock:
            self.ensure_live_vm_session(interface)
            st = self.live_stats
            recorded_items: list[dict[str, Any]] = []

            for idx, alert in enumerate(alerts):
                fid = self.next_flow_id("vm")
                tline = detect_core.alert_text(alert)
                self.live_tracker.add(alert)
                st["total_alerts"] += 1
                st["malicious_flows"] += 1
                st["sum_predict_ms"] += float(alert["predict_ms"])

                feats = (
                    flow_features_list[idx]
                    if flow_features_list and idx < len(flow_features_list)
                    else {}
                )
                item = {
                    "flow_id": fid,
                    "source": "live_vm",
                    "alert": dict(alert),
                    "terminal_line": tline,
                    "rule_fired": None,
                    "ml_label": alert["label"],
                    "interface": interface,
                }
                self.live_alerts.appendleft(item)
                self._store_flow_context(
                    fid,
                    {
                        "flow_id": fid,
                        "source": "live_vm",
                        "alert": dict(alert),
                        "features": dict(feats or {}),
                        "ident": {
                            "src_ip": alert["attacker_ip"],
                            "dst_ip": alert["victim_ip"],
                            "dst_port": alert["dst_port"],
                        },
                        "rule_fired": None,
                        "ml_label": alert["label"],
                        "mode": "hybrid",
                        "dataset": None,
                        "interface": interface,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    },
                )
                recorded_items.append(item)

            if total_flows_seen is not None:
                st["total_flows"] = max(int(st["total_flows"]), int(total_flows_seen))
            else:
                st["total_flows"] += len(alerts)

            st["total_flows"] = max(st["total_flows"], st["malicious_flows"])
            st["normal_flows"] = max(0, st["total_flows"] - st["malicious_flows"])
            if st["total_alerts"] > 0:
                st["avg_predict_ms"] = st["sum_predict_ms"] / st["total_alerts"]

            incidents = self.live_tracker.summary()
            return {
                "items": recorded_items,
                "stats": _public_stats(st),
                "incidents": incidents,
                "vm_last_heartbeat": self.live_vm_last_heartbeat,
            }

    # ------------------------------------------------------------------
    # Simulation helpers (usable by Agent 3 simulation_service)
    # ------------------------------------------------------------------
    def record_sim_alert(
        self,
        alert: dict[str, Any],
        flow_id: Optional[str] = None,
        flow_features: Optional[dict[str, Any]] = None,
        ident: Optional[dict[str, Any]] = None,
        rule_fired: Optional[bool] = None,
        ml_label: Optional[str] = None,
        dataset: Optional[str] = None,
        mode: Optional[str] = None,
    ) -> dict[str, Any]:
        with self._lock:
            self._last_active_domain = "simulation"
            fid = flow_id or self.next_flow_id("sim")
            tline = detect_core.alert_text(alert)
            self.sim_tracker.add(alert)
            item = {
                "flow_id": fid,
                "source": "simulation",
                "alert": dict(alert),
                "terminal_line": tline,
                "rule_fired": rule_fired,
                "ml_label": ml_label,
                "interface": None,
            }
            self.sim_alerts.appendleft(item)
            self._store_flow_context(
                fid,
                {
                    "flow_id": fid,
                    "source": "simulation",
                    "alert": dict(alert),
                    "features": dict(flow_features or {}),
                    "ident": dict(ident or {}),
                    "rule_fired": rule_fired,
                    "ml_label": ml_label,
                    "mode": mode or self.sim_mode,
                    "dataset": dataset or self.sim_dataset_id,
                    "interface": None,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                },
            )
            return item

    # ------------------------------------------------------------------
    # Read accessors
    # ------------------------------------------------------------------
    def get_live_status_dict(self) -> dict[str, Any]:
        with self._lock:
            return {
                "running": self.live_running,
                "source": self.live_source,
                "scenario": self.live_scenario,
                "interface": self.live_interface,
                "mode": self.live_mode,
                "stats": _public_stats(self.live_stats),
                "progress": dict(self.live_progress) if self.live_progress is not None else None,
                "vm_last_heartbeat": self.live_vm_last_heartbeat,
            }

    def get_live_incidents(self) -> list[dict[str, Any]]:
        with self._lock:
            return self.live_tracker.summary()

    def get_live_alerts(self, limit: int = 100) -> tuple[list[dict[str, Any]], int]:
        with self._lock:
            items = list(self.live_alerts)[: max(0, limit)]
            return items, int(self.live_stats["total_alerts"])

    def get_sim_alerts(self, limit: int = 100) -> tuple[list[dict[str, Any]], int]:
        with self._lock:
            items = list(self.sim_alerts)[: max(0, limit)]
            return items, int(self.sim_stats["total_alerts"])

    def get_recent_alerts(self, limit: int = 100, source: Optional[str] = None) -> list[dict[str, Any]]:
        with self._lock:
            if source == "simulation":
                combined = list(self.sim_alerts)
            elif source in ("simulated_live", "live_vm"):
                combined = [a for a in self.live_alerts if a.get("source") == source]
            elif self._last_active_domain == "simulation" and self.sim_alerts:
                combined = list(self.sim_alerts) + list(self.live_alerts)
            else:
                combined = list(self.live_alerts) + list(self.sim_alerts)
            if source:
                combined = [a for a in combined if a.get("source") == source]
            return combined[: max(0, limit)]

    def get_flow_context(self, flow_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            ctx = self.flow_contexts.get(flow_id)
            return dict(ctx) if ctx is not None else None

    def query_flows_by_ip(
        self,
        src_ip: str,
        limit: int = 10,
        source_domain: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        with self._lock:
            all_matched = [
                dict(ctx)
                for ctx in reversed(self.flow_contexts.values())
                if ctx.get("alert", {}).get("attacker_ip") == src_ip
                or ctx.get("ident", {}).get("src_ip") == src_ip
            ]
            if source_domain == "simulation":
                scoped = [c for c in all_matched if c.get("source") == "simulation"]
                if scoped:
                    return scoped[: max(0, limit)]
            elif source_domain == "live":
                scoped = [c for c in all_matched if c.get("source") in ("simulated_live", "live_vm")]
                if scoped:
                    return scoped[: max(0, limit)]
            elif self._last_active_domain == "simulation":
                scoped = [c for c in all_matched if c.get("source") == "simulation"]
                if scoped:
                    return scoped[: max(0, limit)]
            elif self._last_active_domain == "live":
                scoped = [c for c in all_matched if c.get("source") in ("simulated_live", "live_vm")]
                if scoped:
                    return scoped[: max(0, limit)]
            return all_matched[: max(0, limit)]

    def get_incidents_for_ip(
        self,
        attacker_ip: str,
        source_domain: Optional[str] = None,
    ) -> Optional[dict[str, Any]]:
        with self._lock:
            domain = source_domain or self._last_active_domain
            if domain == "simulation":
                rows = self.sim_tracker.summary() + self.live_tracker.summary()
            else:
                rows = self.live_tracker.summary() + self.sim_tracker.summary()
            for row in rows:
                if row["attacker_ip"] == attacker_ip:
                    return row
            return None

    def get_ws_snapshot_dict(self) -> dict[str, Any]:
        with self._lock:
            sim_active = self.sim_state in ("running", "paused")
            live_present = self.live_running or self.live_source is not None
            sim_present = self.sim_state != "idle"

            prefer_live = (
                self.live_running
                or (not sim_active and live_present and (self._last_active_domain != "simulation" or not sim_present))
            )
            prefer_sim = (
                (not self.live_running and sim_active)
                or (not self.live_running and sim_present and self._last_active_domain == "simulation")
            )

            if prefer_live and live_present:
                src = self.live_source or "simulated_live"
                progress = None if src == "live_vm" else (
                    dict(self.live_progress) if self.live_progress is not None else _empty_progress("idle", 0)
                )
                return {
                    "type": "snapshot",
                    "source": src,
                    "alert": None,
                    "terminal_line": None,
                    "stats": _public_stats(self.live_stats),
                    "progress": progress,
                    "incidents": self.live_tracker.summary(),
                    "meta": {
                        "running": self.live_running,
                        "scenario": self.live_scenario,
                        "interface": self.live_interface,
                        "mode": self.live_mode,
                        "vm_last_heartbeat": self.live_vm_last_heartbeat,
                    },
                }

            if prefer_sim and sim_present:
                return {
                    "type": "snapshot",
                    "source": "simulation",
                    "alert": None,
                    "terminal_line": None,
                    "stats": _public_stats(self.sim_stats),
                    "progress": dict(self.sim_progress),
                    "incidents": self.sim_tracker.summary(),
                    "meta": {
                        "state": self.sim_state,
                        "dataset_id": self.sim_dataset_id,
                        "mode": self.sim_mode,
                    },
                }

            if live_present:
                src = self.live_source or "simulated_live"
                progress = None if src == "live_vm" else (
                    dict(self.live_progress) if self.live_progress is not None else _empty_progress("idle", 0)
                )
                return {
                    "type": "snapshot",
                    "source": src,
                    "alert": None,
                    "terminal_line": None,
                    "stats": _public_stats(self.live_stats),
                    "progress": progress,
                    "incidents": self.live_tracker.summary(),
                    "meta": {
                        "running": self.live_running,
                        "scenario": self.live_scenario,
                        "interface": self.live_interface,
                        "mode": self.live_mode,
                        "vm_last_heartbeat": self.live_vm_last_heartbeat,
                    },
                }

            if sim_present:
                return {
                    "type": "snapshot",
                    "source": "simulation",
                    "alert": None,
                    "terminal_line": None,
                    "stats": _public_stats(self.sim_stats),
                    "progress": dict(self.sim_progress),
                    "incidents": self.sim_tracker.summary(),
                    "meta": {
                        "state": self.sim_state,
                        "dataset_id": self.sim_dataset_id,
                        "mode": self.sim_mode,
                    },
                }

            return {
                "type": "snapshot",
                "source": "simulated_live",
                "alert": None,
                "terminal_line": None,
                "stats": _public_stats(_empty_stats()),
                "progress": _empty_progress("idle", 0),
                "incidents": [],
                "meta": {"running": False},
            }


runtime_state = RuntimeState()


def get_runtime_state() -> RuntimeState:
    return runtime_state
