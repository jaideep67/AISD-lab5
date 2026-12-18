"""Grounded investigation tools and sample alert seeding for Agentic AI Triage."""
from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
import json
import threading
from typing import Any, Optional

import pandas as pd

from app.core.state import runtime_state
from app.core.v2_bridge import (
    DATA_FLOWS_DIR,
    RESULTS_DIR,
    detect_core,
    get_model_bundle,
    get_thresholds,
)

ATTACK_CLASSES_ORDER = (
    "synflood",
    "scan",
    "bruteforce",
    "slowloris",
    "udpflood",
    "webattack",
)

_SAMPLE_LOCK = threading.Lock()
_SAMPLE_ALERTS_CACHE: Optional[list[dict[str, Any]]] = None
_SAMPLE_FLOW_CONTEXTS: dict[str, dict[str, Any]] = {}


def _format_ms_timestamp(ms_value: Any, fallback: str = "dataset_test_unseen") -> str:
    try:
        if ms_value is None or pd.isna(ms_value):
            return fallback
        ts_sec = float(ms_value) / 1000.0
        return datetime.fromtimestamp(ts_sec, tz=timezone.utc).strftime("%H:%M:%S")
    except Exception:
        return fallback


@lru_cache(maxsize=1)
def _load_test_unseen_df() -> pd.DataFrame:
    """Load and cache the test_unseen split of all_flows_v4.csv."""
    path = DATA_FLOWS_DIR / "all_flows_v4.csv"
    if not path.is_file():
        return pd.DataFrame()
    df = pd.read_csv(path)
    if "split" in df.columns:
        df = df[df["split"] == "test_unseen"]
    return df


@lru_cache(maxsize=1)
def _load_mi_scores() -> dict[str, float]:
    """Load mutual information scores from results/selected_features.json."""
    path = RESULTS_DIR / "selected_features.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        raw = data.get("mi_scores", {})
        return {str(k): float(v) for k, v in raw.items()}
    except Exception:
        return {}


@lru_cache(maxsize=1)
def _compute_normal_feature_stats() -> tuple[dict[str, float], dict[str, float]]:
    """Compute normal-class medians and IQRs across the 22 model features from verified CSVs."""
    _, feat_order, _ = get_model_bundle()
    frames: list[pd.DataFrame] = []

    for filename in ("all_flows_v4.csv", "real_benign_holdout_flows.csv"):
        path = DATA_FLOWS_DIR / filename
        if not path.is_file():
            continue
        df = pd.read_csv(path)
        if "label" in df.columns:
            df = df[df["label"] == detect_core.NORMAL]
        cols = [c for c in feat_order if c in df.columns]
        if cols:
            frames.append(df[cols])

    if not frames:
        return {}, {}

    combined = pd.concat(frames, ignore_index=True)
    medians: dict[str, float] = {}
    iqrs: dict[str, float] = {}
    for feat in feat_order:
        if feat not in combined.columns:
            continue
        series = pd.to_numeric(combined[feat], errors="coerce").dropna()
        if series.empty:
            continue
        med = float(series.median())
        q75 = float(series.quantile(0.75))
        q25 = float(series.quantile(0.25))
        medians[feat] = med
        iqrs[feat] = max(0.0, q75 - q25)
    return medians, iqrs


def _build_sample_alerts() -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Generate 6 representative sample alerts (one per attack class) from test_unseen via detect_core."""
    df = _load_test_unseen_df()
    if df.empty:
        return [], {}

    model, feat_order, classes = get_model_bundle()
    sample_items: list[dict[str, Any]] = []
    sample_contexts: dict[str, dict[str, Any]] = {}

    for seq, target_cls in enumerate(ATTACK_CLASSES_ORDER, start=1):
        sub = df[df["label"] == target_cls].head(250)
        chosen: Optional[tuple[int, dict[str, Any], str, str, float, float, bool]] = None

        for idx, row_series in sub.iterrows():
            row = row_series.to_dict()
            ml_label, conf, ms = detect_core.predict_row(model, feat_order, classes, row)
            rl = detect_core.rule_label(row)
            final_label = rl if rl != detect_core.NORMAL else ml_label
            if final_label == target_cls:
                chosen = (int(idx), row, final_label, ml_label, float(conf), float(ms), rl != detect_core.NORMAL)
                break

        if chosen is None:
            continue

        row_idx, row, final_label, ml_label, conf, ms, rule_fired = chosen
        flow_id = f"sample-{seq:06d}"
        alert = detect_core.make_alert(
            {
                "src_ip": str(row["src_ip"]),
                "dst_ip": str(row["dst_ip"]),
                "dst_port": int(row["dst_port"]),
            },
            final_label,
            conf,
            ms,
            delay_s=0.0,
        )
        # Prefer dataset timestamp if available so sample times remain grounded in the capture.
        if "bidirectional_last_seen_ms" in row and pd.notna(row["bidirectional_last_seen_ms"]):
            alert["time"] = _format_ms_timestamp(row["bidirectional_last_seen_ms"], fallback=alert["time"])

        terminal_line = detect_core.alert_text(alert)
        features = {
            feat: float(row[feat])
            for feat in feat_order
            if feat in row and pd.notna(row[feat])
        }
        ident = {
            "src_ip": str(row.get("src_ip", "")),
            "src_port": int(row["src_port"]) if pd.notna(row.get("src_port")) else 0,
            "dst_ip": str(row.get("dst_ip", "")),
            "dst_port": int(row.get("dst_port", 0)),
        }

        sample_items.append(
            {
                "flow_id": flow_id,
                "source": "sample_test_unseen",
                "origin": "sample",
                "alert": alert,
                "terminal_line": terminal_line,
                "rule_fired": rule_fired,
                "ml_label": ml_label,
                "interface": "enp0s8",
                "dataset_row": row_idx,
            }
        )
        sample_contexts[flow_id] = {
            "flow_id": flow_id,
            "source": "sample_test_unseen",
            "origin": "sample",
            "alert": dict(alert),
            "features": features,
            "ident": ident,
            "rule_fired": rule_fired,
            "ml_label": ml_label,
            "dataset": "all_flows_v4.csv",
            "dataset_row": row_idx,
            "split": "test_unseen",
            "interface": "enp0s8",
        }

    return sample_items, sample_contexts


def _ensure_samples_loaded() -> None:
    global _SAMPLE_ALERTS_CACHE, _SAMPLE_FLOW_CONTEXTS
    if _SAMPLE_ALERTS_CACHE is not None:
        return
    with _SAMPLE_LOCK:
        if _SAMPLE_ALERTS_CACHE is None:
            items, contexts = _build_sample_alerts()
            _SAMPLE_ALERTS_CACHE = items
            _SAMPLE_FLOW_CONTEXTS = contexts


def get_sample_alerts(limit: int = 6) -> list[dict[str, Any]]:
    """Return cached representative sample alerts from test_unseen."""
    _ensure_samples_loaded()
    assert _SAMPLE_ALERTS_CACHE is not None
    return [dict(item) for item in _SAMPLE_ALERTS_CACHE[: max(0, limit)]]


def get_sample_flow_context(flow_id: str) -> Optional[dict[str, Any]]:
    """Look up a seeded sample alert's full flow context by flow_id."""
    _ensure_samples_loaded()
    ctx = _SAMPLE_FLOW_CONTEXTS.get(flow_id)
    return dict(ctx) if ctx is not None else None


def get_incident(attacker_ip: str, source_domain: Optional[str] = None) -> dict[str, Any]:
    """Tool 1: Query runtime_state incident summary for attacker_ip, falling back to all_flows_v4.csv."""
    ip = (attacker_ip or "").strip()
    if not ip:
        return {
            "found": False,
            "attacker_ip": "",
            "flows": 0,
            "distinct_ports": 0,
            "victims": 0,
            "attacks": "",
            "data_source": "insufficient_data",
            "note": "insufficient data: attacker_ip was not provided",
        }

    runtime_inc = runtime_state.get_incidents_for_ip(ip, source_domain=source_domain)
    if runtime_inc is not None:
        return {
            **runtime_inc,
            "found": True,
            "data_source": "runtime",
        }

    # Fall back to reference dataset (prefer test_unseen; if absent, check entire all_flows_v4.csv).
    df = _load_test_unseen_df()
    if not df.empty and "src_ip" in df.columns:
        ip_rows = df[df["src_ip"] == ip]
        if ip_rows.empty:
            full_path = DATA_FLOWS_DIR / "all_flows_v4.csv"
            if full_path.is_file():
                full_df = pd.read_csv(full_path)
                ip_rows = full_df[full_df["src_ip"] == ip]

        if not ip_rows.empty:
            atk_rows = ip_rows[ip_rows["label"] != detect_core.NORMAL]
            if not atk_rows.empty:
                attacks = ",".join(sorted(str(x) for x in atk_rows["label"].dropna().unique()))
                first_ms = atk_rows["bidirectional_first_seen_ms"].min() if "bidirectional_first_seen_ms" in atk_rows.columns else None
                last_ms = atk_rows["bidirectional_last_seen_ms"].max() if "bidirectional_last_seen_ms" in atk_rows.columns else None
                return {
                    "attacker_ip": ip,
                    "first_seen": _format_ms_timestamp(first_ms),
                    "last_seen": _format_ms_timestamp(last_ms),
                    "attacks": attacks,
                    "flows": int(len(atk_rows)),
                    "distinct_ports": int(atk_rows["dst_port"].nunique()),
                    "victims": int(atk_rows["dst_ip"].nunique()),
                    "found": True,
                    "data_source": "dataset_reference",
                }
            return {
                "attacker_ip": ip,
                "first_seen": None,
                "last_seen": None,
                "attacks": "",
                "flows": 0,
                "normal_flows_observed": int(len(ip_rows)),
                "distinct_ports": int(ip_rows["dst_port"].nunique()),
                "victims": int(ip_rows["dst_ip"].nunique()),
                "found": False,
                "data_source": "dataset_reference",
                "note": "No attack flows found for this IP in reference dataset (only normal flows observed).",
            }

    return {
        "found": False,
        "attacker_ip": ip,
        "flows": 0,
        "distinct_ports": 0,
        "victims": 0,
        "attacks": "",
        "data_source": "insufficient_data",
        "note": f"insufficient data: IP {ip} not found in runtime incidents or reference dataset",
    }


def query_flows(
    src_ip: str,
    label: Optional[str] = None,
    dst_port: Optional[int] = None,
    limit: int = 10,
    source_domain: Optional[str] = None,
) -> dict[str, Any]:
    """Tool 2: Query matching flows from runtime_state or test_unseen reference dataset."""
    ip = (src_ip or "").strip()
    safe_limit = max(1, min(int(limit), 100))
    label_norm = label.strip().lower() if isinstance(label, str) and label.strip() else None

    if not ip:
        return {
            "matched": 0,
            "returned": 0,
            "data_source": "insufficient_data",
            "sample_ports": [],
            "flows": [],
            "note": "insufficient data: src_ip was not provided",
        }

    runtime_matches = runtime_state.query_flows_by_ip(ip, limit=500, source_domain=source_domain)
    if runtime_matches:
        filtered: list[dict[str, Any]] = []
        for ctx in runtime_matches:
            alert = ctx.get("alert", {})
            if label_norm and str(alert.get("label", "")).lower() != label_norm:
                continue
            if dst_port is not None and int(alert.get("dst_port", -1)) != int(dst_port):
                continue
            filtered.append(ctx)

        if filtered:
            ports = sorted(
                {
                    int(ctx["alert"]["dst_port"])
                    for ctx in filtered
                    if ctx.get("alert", {}).get("dst_port") is not None
                }
            )
            flows_out: list[dict[str, Any]] = []
            for ctx in filtered[:safe_limit]:
                alert = ctx.get("alert", {})
                feats = ctx.get("features", {})
                entry: dict[str, Any] = {
                    "flow_id": ctx.get("flow_id"),
                    "source": ctx.get("source"),
                    "time": alert.get("time"),
                    "src_ip": alert.get("attacker_ip") or ctx.get("ident", {}).get("src_ip"),
                    "dst_ip": alert.get("victim_ip") or ctx.get("ident", {}).get("dst_ip"),
                    "dst_port": alert.get("dst_port"),
                    "label": alert.get("label"),
                    "confidence": alert.get("confidence"),
                    "rule_fired": ctx.get("rule_fired"),
                    "ml_label": ctx.get("ml_label"),
                }
                for key in ("win_dst_ports_10s", "win_half_open_10s", "src2dst_bytes", "packets_per_s"):
                    if key in feats:
                        entry[key] = float(feats[key])
                flows_out.append(entry)

            return {
                "matched": len(filtered),
                "returned": len(flows_out),
                "data_source": "runtime",
                "sample_ports": ports[:15],
                "flows": flows_out,
            }

    # Fall back to all_flows_v4.csv test_unseen split
    df = _load_test_unseen_df()
    if not df.empty and "src_ip" in df.columns:
        sub = df[df["src_ip"] == ip]
        if label_norm:
            sub = sub[sub["label"].astype(str).str.lower() == label_norm]
        if dst_port is not None:
            sub = sub[sub["dst_port"] == int(dst_port)]

        if not sub.empty:
            ports = sorted({int(p) for p in sub["dst_port"].dropna().unique()[:50]})
            flows_out = []
            for idx, row_series in sub.head(safe_limit).iterrows():
                row = row_series.to_dict()
                flows_out.append(
                    {
                        "flow_id": f"ds-unseen-{int(idx)}",
                        "source": "all_flows_v4.csv:test_unseen",
                        "time": _format_ms_timestamp(row.get("bidirectional_last_seen_ms")),
                        "src_ip": str(row["src_ip"]),
                        "dst_ip": str(row["dst_ip"]),
                        "dst_port": int(row["dst_port"]),
                        "label": str(row["label"]),
                        "round": int(row["round"]) if pd.notna(row.get("round")) else None,
                        "win_dst_ports_10s": float(row["win_dst_ports_10s"]),
                        "win_half_open_10s": float(row["win_half_open_10s"]),
                        "src2dst_bytes": float(row["src2dst_bytes"]),
                        "packets_per_s": float(row["packets_per_s"]),
                    }
                )
            return {
                "matched": int(len(sub)),
                "returned": len(flows_out),
                "data_source": "dataset_reference",
                "sample_ports": ports[:15],
                "flows": flows_out,
            }

    return {
        "matched": 0,
        "returned": 0,
        "data_source": "insufficient_data",
        "sample_ports": [],
        "flows": [],
        "note": "insufficient data",
    }


def _resolve_ds_unseen_context(flow_id: str) -> Optional[dict[str, Any]]:
    if not flow_id.startswith("ds-unseen-"):
        return None
    suffix = flow_id.removeprefix("ds-unseen-")
    try:
        idx = int(suffix)
    except ValueError:
        return None
    df = _load_test_unseen_df()
    if df.empty or idx not in df.index:
        return None

    row = df.loc[idx].to_dict()
    model, feat_order, classes = get_model_bundle()
    ml_label, conf, ms = detect_core.predict_row(model, feat_order, classes, row)
    rl = detect_core.rule_label(row)
    final_label = rl if rl != detect_core.NORMAL else ml_label
    features = {f: float(row[f]) for f in feat_order if f in row and pd.notna(row[f])}
    return {
        "flow_id": flow_id,
        "source": "dataset_reference",
        "alert": {
            "time": _format_ms_timestamp(row.get("bidirectional_last_seen_ms")),
            "attacker_ip": str(row["src_ip"]),
            "victim_ip": str(row["dst_ip"]),
            "dst_port": int(row["dst_port"]),
            "label": final_label if final_label != detect_core.NORMAL else str(row["label"]),
            "confidence": round(float(conf), 3),
            "predict_ms": round(float(ms), 3),
            "delay_s": 0.0,
        },
        "features": features,
        "rule_fired": rl != detect_core.NORMAL,
        "ml_label": ml_label,
    }


def _evaluate_behaviour_rules(features: dict[str, Any], thresholds: dict[str, int]) -> tuple[bool, str, str]:
    scan_min = thresholds["scan_min_ports"]
    flood_min = thresholds["flood_min_halfopen"]
    flood_max = thresholds["flood_max_ports"]

    has_ports = "win_dst_ports_10s" in features and features["win_dst_ports_10s"] is not None
    has_half = "win_half_open_10s" in features and features["win_half_open_10s"] is not None

    if has_ports and has_half:
        ports_val = float(features["win_dst_ports_10s"])
        half_val = float(features["win_half_open_10s"])
        rl = detect_core.rule_label({"win_dst_ports_10s": ports_val, "win_half_open_10s": half_val})
        if rl == "scan":
            return (
                True,
                "scan",
                f"win_dst_ports_10s={ports_val:g} >= SCAN_MIN_PORTS={scan_min}",
            )
        if rl == "synflood":
            return (
                True,
                "synflood",
                (
                    f"win_half_open_10s={half_val:g} >= FLOOD_MIN_HALFOPEN={flood_min} "
                    f"and win_dst_ports_10s={ports_val:g} <= FLOOD_MAX_PORTS={flood_max}"
                ),
            )
        return (
            False,
            detect_core.NORMAL,
            (
                f"No behaviour rule fired (win_dst_ports_10s={ports_val:g} < {scan_min}, "
                f"win_half_open_10s={half_val:g} < {flood_min})"
            ),
        )

    if has_ports:
        ports_val = float(features["win_dst_ports_10s"])
        if ports_val >= scan_min:
            return True, "scan", f"win_dst_ports_10s={ports_val:g} >= SCAN_MIN_PORTS={scan_min}"

    return False, "unknown", "Window rule features (win_dst_ports_10s, win_half_open_10s) not available"


def explain_flow(
    flow_id: Optional[str] = None,
    alert: Optional[dict[str, Any]] = None,
    flow_features: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Tool 3: Explain flow using the 22 model features, normal medians, and rule thresholds."""
    thresholds = get_thresholds()
    _, feat_order, _ = get_model_bundle()
    medians, iqrs = _compute_normal_feature_stats()
    mi_scores = _load_mi_scores()

    ctx: Optional[dict[str, Any]] = None
    data_source = "insufficient_feature_data"

    if flow_id:
        ctx = runtime_state.get_flow_context(flow_id)
        if ctx is not None:
            data_source = "runtime"
        else:
            ctx = get_sample_flow_context(flow_id)
            if ctx is not None:
                data_source = "dataset_reference"
            else:
                ctx = _resolve_ds_unseen_context(flow_id)
                if ctx is not None:
                    data_source = "dataset_reference"

    merged_features: dict[str, float] = {}
    if ctx and isinstance(ctx.get("features"), dict):
        for k, v in ctx["features"].items():
            if v is not None:
                merged_features[str(k)] = float(v)

    if flow_features:
        for k, v in flow_features.items():
            if v is not None:
                merged_features[str(k)] = float(v)
        if data_source == "insufficient_feature_data" and merged_features:
            data_source = "provided_features"

    # If no flow_id was supplied and no features yet, try matching alert in runtime_state.
    if not merged_features and not flow_id and alert:
        ip = str(alert.get("attacker_ip", "")).strip()
        if ip:
            for candidate in runtime_state.query_flows_by_ip(ip, limit=50):
                c_alert = candidate.get("alert", {})
                c_feats = candidate.get("features") or {}
                if not c_feats:
                    continue
                if (
                    c_alert.get("dst_port") == alert.get("dst_port")
                    and c_alert.get("label") == alert.get("label")
                ):
                    ctx = candidate
                    merged_features = {str(k): float(v) for k, v in c_feats.items() if v is not None}
                    data_source = "runtime"
                    flow_id = candidate.get("flow_id")
                    break

    effective_alert = alert or (ctx.get("alert") if ctx else None)
    ml_label = (ctx or {}).get("ml_label") or (effective_alert or {}).get("label")
    confidence = (effective_alert or {}).get("confidence")

    if not merged_features:
        return {
            "flow_id": flow_id,
            "data_source": "insufficient_feature_data",
            "features_available": False,
            "model_features_inspected": 0,
            "rule_thresholds": thresholds,
            "rule_fired": False,
            "rule_label": "unknown",
            "rule_reason": "insufficient data: no flow feature vector available for rule evaluation",
            "ml_label": ml_label,
            "confidence": confidence,
            "top_features": [],
            "normal_baseline_sources": [
                "all_flows_v4.csv (normal)",
                "real_benign_holdout_flows.csv (normal)",
            ],
            "note": "insufficient feature data",
        }

    rule_fired, rule_lbl, rule_reason = _evaluate_behaviour_rules(merged_features, thresholds)
    detection_mode = (ctx or {}).get("mode")
    if detection_mode == "ml_only":
        rule_fired = False
        rule_lbl = "disabled_in_ml_only"
        rule_reason = "Hybrid behaviour rules disabled in ml_only mode (detection driven by XGBoost)"

    scored_features: list[tuple[float, dict[str, Any]]] = []
    inspected_count = 0
    for feat in feat_order:
        if feat not in merged_features:
            continue
        inspected_count += 1
        val = float(merged_features[feat])
        med = medians.get(feat)
        iqr = iqrs.get(feat, 0.0)
        if med is None:
            continue

        diff = val - med
        scale = max(iqr, abs(med) * 0.25, 1.0)
        norm_dev = abs(diff) / scale
        mi_weight = 1.0 + 0.5 * mi_scores.get(feat, 0.0)
        score = norm_dev * mi_weight

        # Ensure rule-triggering features always rank at the top with exact threshold reasons.
        reason: str
        if feat == "win_dst_ports_10s" and val >= thresholds["scan_min_ports"]:
            score += 1000.0
            reason = f"Exceeds SCAN_MIN_PORTS={thresholds['scan_min_ports']} (normal median={med:g})"
        elif feat == "win_half_open_10s" and val >= thresholds["flood_min_halfopen"]:
            score += 1000.0
            reason = (
                f"Exceeds FLOOD_MIN_HALFOPEN={thresholds['flood_min_halfopen']} "
                f"(normal median={med:g})"
            )
        elif med > 0.0:
            ratio = val / med
            if ratio >= 2.0:
                reason = f"{ratio:.1f}x normal median ({val:g} vs {med:g})"
            elif ratio <= 0.5:
                reason = f"Below normal median ({val:g} vs {med:g})"
            else:
                reason = f"Near normal median ({val:g} vs {med:g})"
        else:
            if val > 0.0:
                reason = f"Elevated above 0.0 normal median (value={val:g})"
            else:
                reason = f"Matches normal median ({med:g})"

        ratio_to_median = round(val / med, 2) if med != 0.0 else None
        scored_features.append(
            (
                score,
                {
                    "feature": feat,
                    "value": round(val, 4),
                    "normal_median": round(med, 4),
                    "ratio_to_median": ratio_to_median,
                    "mi_score": round(mi_scores.get(feat, 0.0), 4),
                    "reason": reason,
                },
            )
        )

    scored_features.sort(key=lambda pair: pair[0], reverse=True)
    top_features = [item for _, item in scored_features[:6]]

    return {
        "flow_id": flow_id,
        "data_source": data_source,
        "features_available": inspected_count > 0,
        "model_features_inspected": inspected_count,
        "rule_thresholds": thresholds,
        "rule_fired": rule_fired,
        "rule_label": rule_lbl,
        "rule_reason": rule_reason,
        "ml_label": ml_label,
        "confidence": confidence,
        "top_features": top_features,
        "normal_baseline_sources": [
            "all_flows_v4.csv (normal)",
            "real_benign_holdout_flows.csv (normal)",
        ],
    }
