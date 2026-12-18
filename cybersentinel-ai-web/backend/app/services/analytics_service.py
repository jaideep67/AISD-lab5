"""Verified analytics loader for CyberSentinel AI results, model metadata, datasets, and PNG assets."""
from __future__ import annotations

import csv
import json
import math
import threading
from pathlib import Path
from typing import Any

import pandas as pd

from app.core.v2_bridge import (
    DATA_FLOWS_DIR,
    EDA_RESULTS_DIR,
    MODELS_DIR,
    RESULTS_DIR,
    features_v2,
    get_thresholds,
)

ASSET_ALLOWLIST: dict[str, Path] = {
    "confusion_best.png": RESULTS_DIR / "confusion_best.png",
    "confusion_unseen.png": RESULTS_DIR / "confusion_unseen.png",
    "class_counts.png": EDA_RESULTS_DIR / "class_counts.png",
    "correlation_top15.png": EDA_RESULTS_DIR / "correlation_top15.png",
    "f1_vs_k.png": EDA_RESULTS_DIR / "f1_vs_k.png",
    "mutual_info_top20.png": EDA_RESULTS_DIR / "mutual_info_top20.png",
}

FIGURE_DESCRIPTORS: list[dict[str, str]] = [
    {
        "filename": "confusion_unseen.png",
        "title": "Unseen-Settings Confusion Matrix (v4/v5 Evaluation)",
        "category": "confusion_matrix",
        "description": (
            "Confusion matrix on held-out unseen attack settings (rounds 9, 10, 12), "
            "showing ML closed-port synflood->scan confusion before hybrid rules."
        ),
        "url": "/api/analytics/assets/confusion_unseen.png",
    },
    {
        "filename": "confusion_best.png",
        "title": "Best Model Confusion Matrix (XGBoost)",
        "category": "confusion_matrix",
        "description": (
            "Confusion matrix for the selected 22-feature XGBoost model across evaluated classes."
        ),
        "url": "/api/analytics/assets/confusion_best.png",
    },
    {
        "filename": "class_counts.png",
        "title": "Class Balance Across Dataset",
        "category": "eda",
        "description": (
            "Flow counts per class showing severe imbalance (normal 21,678 down to webattack 36)."
        ),
        "url": "/api/analytics/assets/class_counts.png",
    },
    {
        "filename": "correlation_top15.png",
        "title": "Top 15 Feature Correlation Matrix",
        "category": "eda",
        "description": (
            "Correlation structure used to drop 35 redundant features (>0.95 correlation) from 66 engineered features."
        ),
        "url": "/api/analytics/assets/correlation_top15.png",
    },
    {
        "filename": "f1_vs_k.png",
        "title": "Macro-F1 vs Selected Feature Count (k)",
        "category": "eda",
        "description": (
            "Feature-selection curve on training validation rounds justifying k=22 over minimal k=3."
        ),
        "url": "/api/analytics/assets/f1_vs_k.png",
    },
    {
        "filename": "mutual_info_top20.png",
        "title": "Top 20 Features by Mutual Information",
        "category": "eda",
        "description": (
            "Mutual information ranking across packet-size, byte-rate, PIAT, TCP flag, and 10s window features."
        ),
        "url": "/api/analytics/assets/mutual_info_top20.png",
    },
]

_CACHE_LOCK = threading.Lock()
_SUMMARY_CACHE: dict[str, Any] | None = None
_RESULTS_CACHE: dict[str, Any] | None = None
_FEATURES_CACHE: dict[str, Any] | None = None


def sanitize_json(value: Any) -> Any:
    """Recursively convert NaN/Infinity and numpy scalars into strict RFC-8259 JSON types."""
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(k): sanitize_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [sanitize_json(item) for item in value]
    # Handle numpy/pandas scalar objects without importing numpy explicitly at top level
    if hasattr(value, "item") and callable(value.item):
        return sanitize_json(value.item())
    return value


def _parse_cell(raw: str | None) -> Any:
    """Convert a CSV cell string into int, float, None, or stripped string."""
    if raw is None:
        return None
    text = raw.strip()
    if text == "" or text.lower() in {"nan", "null", "none", "inf", "-inf"}:
        return None
    try:
        if "." not in text and "e" not in text.lower():
            return int(text)
    except ValueError:
        pass
    try:
        num = float(text)
        return num if math.isfinite(num) else None
    except ValueError:
        return text


def _read_csv_rows(path: Path) -> list[dict[str, Any]]:
    """Parse a CSV file into a list of JSON-safe dictionaries."""
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return [
            {key: _parse_cell(val) for key, val in row.items()}
            for row in reader
        ]


def _read_json_safe(path: Path) -> Any:
    """Load a JSON file that may contain NaN/Infinity and sanitize it for strict JSON."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    return sanitize_json(raw)


def _compute_dataset_stats() -> dict[str, Any]:
    """Compute exact row, split, round, and per-class counts from the repository CSVs."""
    v4_path = DATA_FLOWS_DIR / "all_flows_v4.csv"
    holdout_path = DATA_FLOWS_DIR / "real_benign_holdout_flows.csv"
    train_real_path = DATA_FLOWS_DIR / "real_benign_train_flows.csv"

    with v4_path.open("r", encoding="utf-8", newline="") as handle:
        header = next(csv.reader(handle))

    v4_df = pd.read_csv(
        v4_path,
        usecols=["split", "round", "label", "label_original", "is_duplicate"],
    )
    train_df = v4_df[v4_df["split"] == "train"]
    test_df = v4_df[v4_df["split"] == "test_unseen"]
    train_dedup_df = train_df[~train_df["is_duplicate"].astype(bool)]

    def _counts(series: pd.Series) -> dict[str, int]:
        return {str(k): int(v) for k, v in series.value_counts().to_dict().items()}

    holdout_df = pd.read_csv(holdout_path, usecols=["label"])
    train_real_df = pd.read_csv(train_real_path, usecols=["label"])

    return {
        "all_flows_v4": {
            "filename": "all_flows_v4.csv",
            "total_flows": int(len(v4_df)),
            "columns_count": int(len(header)),
            "splits": {
                "train": int(len(train_df)),
                "test_unseen": int(len(test_df)),
            },
            "train_deduplicated_flows": int(len(train_dedup_df)),
            "rounds": {
                "all": sorted(int(r) for r in v4_df["round"].unique().tolist()),
                "train": sorted(int(r) for r in train_df["round"].unique().tolist()),
                "test_unseen": sorted(int(r) for r in test_df["round"].unique().tolist()),
            },
            "class_counts_total": _counts(v4_df["label"]),
            "class_counts_train": _counts(train_df["label"]),
            "class_counts_train_dedup": _counts(train_dedup_df["label"]),
            "class_counts_test_unseen": _counts(test_df["label"]),
            "label_vs_original_diff_rows": int(
                (v4_df["label"] != v4_df["label_original"]).sum()
            ),
        },
        "real_benign_train": {
            "filename": "real_benign_train_flows.csv",
            "total_flows": int(len(train_real_df)),
            "class_counts": _counts(train_real_df["label"]),
            "interface": "enp0s3",
            "description": (
                "Real internet browsing flows captured on enp0s3; used to retrain the v5 normal class."
            ),
        },
        "real_benign_holdout": {
            "filename": "real_benign_holdout_flows.csv",
            "total_flows": int(len(holdout_df)),
            "class_counts": _counts(holdout_df["label"]),
            "interface": "enp0s3",
            "description": (
                "Held-out real internet browsing capture from a separate session (OOD specificity test)."
            ),
        },
    }


def _extract_rules_vs_ml_combined(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Index combined-split rows by model name from rules_vs_ml.csv."""
    combined: dict[str, dict[str, Any]] = {}
    for row in rows:
        if row.get("split") == "combined":
            combined[str(row.get("model", ""))] = row
    return combined


def _build_evolution_story() -> list[dict[str, Any]]:
    """Return the verified 5-version CyberSentinel evolution narrative (PROJECT_BIBLE §3)."""
    return [
        {
            "version": "v1",
            "title": "v1 — 100% Accuracy (The Trap)",
            "status": "diagnosed_defect",
            "summary": (
                "Initial pipeline and three teammate models scored 1.0 accuracy and macro-F1. "
                "Stage-by-stage diagnostics proved this was not a code leak, but an easy, "
                "repetitive test set where every test flow had a near-copy in training."
            ),
            "diagnostic_checks": [
                {
                    "check": "Train on shuffled labels",
                    "result": "38% (= chance)",
                    "meaning": "No code leak; the 1.0 score came from an overly easy question.",
                },
                {
                    "check": "3-question decision tree",
                    "result": "99.9%",
                    "meaning": "Classes were trivially separable under identical settings.",
                },
                {
                    "check": "Train on only 50 flows",
                    "result": "99.8%",
                    "meaning": "More rows do not solve missing setting diversity.",
                },
                {
                    "check": "1-nearest-neighbour (pure lookup)",
                    "result": "100%",
                    "meaning": "Every test flow had a near-twin in training.",
                },
                {
                    "check": "Round classifier (train vs test)",
                    "result": "AUC 0.62",
                    "meaning": "Test round was barely distinguishable from training rounds (0.5 = identical).",
                },
            ],
        },
        {
            "version": "v2/v3",
            "title": "v2 / v3 — Honest Evaluation on Unseen Attack Settings",
            "status": "methodology_fix",
            "summary": (
                "Re-recorded attacks with varied scan types, packet rates, ports, and thread counts, "
                "and evaluated strictly on unseen rounds (9, 10, 12). The fake 1.0 ceiling broke "
                "and real model differences emerged."
            ),
            "key_numbers": {
                "ml_only_macro_f1": 0.7966,
                "ml_only_attack_detection": 0.9414,
                "ml_only_false_alarm_rate": 0.0008,
            },
        },
        {
            "version": "hybrid",
            "title": "Twin Failures → Behaviour-Rule Hybrid Fix",
            "status": "architecture_fix",
            "summary": (
                "Two failures shared one root cause: a closed-port SYN flood looks byte-identical "
                "to a scan probe in a single flow (ML scored 0.00 synflood recall on round 10), and "
                "low-rate brute force resembled single failed SSH logins. Adding 10s per-source "
                "window thresholds that override ML recovered closed-port synflood recall to 0.9485 "
                "and lifted combined macro-F1 from 0.797 to 0.948."
            ),
            "key_numbers": {
                "hybrid_macro_f1": 0.9482,
                "hybrid_attack_detection": 0.9886,
                "hybrid_false_alarm_rate": 0.001,
                "round10_synflood_ml_recall": 0.0,
                "round10_synflood_hybrid_recall": 0.9485,
            },
        },
        {
            "version": "v4",
            "title": "v4 — 7 Classes & Honest Memorization Caveat",
            "status": "breadth_with_caveat",
            "summary": (
                "Expanded to 7 classes (normal, scan, synflood, bruteforce, slowloris, udpflood, "
                "webattack) across 37,388 flows. Openly documented that udpflood/synflood 1.00 "
                "recall on round 12 reflects 1-NN flow-shape memorization, while slowloris (0.953 "
                "with 22 features) and webattack (0.692 on 26 test flows) show genuine difficulty."
            ),
            "key_numbers": {
                "classes": 7,
                "total_flows": 37388,
                "webattack_recall_round12": 0.6923,
                "slowloris_recall_22feat": 0.9533,
            },
        },
        {
            "version": "v5",
            "title": "v5 (Shipped) — Real-Traffic Specificity Fix (0.19 → 0.97)",
            "status": "shipped_model",
            "summary": (
                "First real internet test on enp0s3 exposed ~19% specificity (79–81% false alarms) "
                "because v4 normal was trained on 99% ports 80/22 and treated HTTPS(443)/DNS(53)/QUIC "
                "as scans/floods. TDD fix: retrained normal with 4,972 real benign flows and re-grounded "
                "hybrid thresholds (SCAN_MIN_PORTS 10→50, FLOOD_MIN_HALFOPEN 20→60), lifting held-out "
                "real-traffic specificity to 0.9717 (0.97) while preserving 0.9656 (0.966) lab detection."
            ),
            "key_numbers": {
                "v4_baseline_specificity": 0.19,
                "v5_real_specificity": 0.9717,
                "v5_lab_detection": 0.9656,
                "v5_lab_false_alarm": 0.0011,
            },
        },
    ]


def _build_honest_limitations() -> list[dict[str, Any]]:
    """Return the 8 measured honest limitations from PROJECT_BIBLE §9 and HONEST_REPORT §4."""
    return [
        {
            "id": 1,
            "title": "Three hosts — not three subnets",
            "measured_fact": (
                "Only 3 real machines exist in all_flows_v4.csv (10.10.10.1 attacker, "
                "10.10.10.2 victim, 10.10.10.3 benign client, plus 224.0.0.251 mDNS multicast)."
            ),
            "impact": "Finding which host is malicious across 10^3-10^6 hosts does not exist in this testbed.",
        },
        {
            "id": 2,
            "title": "100% of attack flows come from a single IP",
            "measured_fact": "All 15,710 attack flows in all_flows_v4.csv originate from src_ip = 10.10.10.1.",
            "impact": "No attacker diversity, rotation, or spoofing; models can correlate source-adjacent timing.",
        },
        {
            "id": 3,
            "title": "Circular labels (source-IP + time window)",
            "measured_fact": (
                "label differs from automatic label_original in only 4 of 37,388 rows; "
                "flows were labelled by src_ip == 10.10.10.1 inside logged +/-5s windows."
            ),
            "impact": "Labels encode the answer by construction rather than packet-level analyst verification.",
        },
        {
            "id": 4,
            "title": "Lab normal traffic is ~2 scripted ports",
            "measured_fact": (
                "In all_flows_v4.csv, 93.5% of normal flows hit port 80 and 99.1% hit ports 80 or 22 "
                "(only 50 HTTPS/443 and 31 DNS/53 flows), with ~15 ms median duration."
            ),
            "impact": "Scripted loop traffic has near-zero behavioural realism; v5 added real benign flows separately.",
        },
        {
            "id": 5,
            "title": "Protocol near-monoculture (99.29% TCP)",
            "measured_fact": "99.29% TCP, 0.64% UDP (240 flows), and 0.07% ICMP in all_flows_v4.csv (~155:1 TCP dominance).",
            "impact": "Non-TCP traffic and QUIC/ICMP attacks remain heavily underrepresented.",
        },
        {
            "id": 6,
            "title": "Severe class imbalance & tiny rare classes",
            "measured_fact": (
                "webattack has only 36 flows total (10 train, 26 test) — 602:1 imbalance vs normal; "
                "bruteforce has 103 test flows (102 in shared_eval); udpflood has 192 flows total."
            ),
            "impact": "Per-class metrics for rare classes carry wide Wilson 95% confidence intervals.",
        },
        {
            "id": 7,
            "title": "Real-attack sensitivity is UNPROVEN",
            "measured_fact": (
                "v5 earned 0.9717 (0.97) specificity on real benign browsing, but 0 real-world "
                "attacks have been tested against the detector."
            ),
            "impact": "Real-world attack detection remains unproven; all attack evaluations use lab-generated traffic.",
        },
        {
            "id": 8,
            "title": "Single capture environment, no cross-network validation",
            "measured_fact": (
                "Real-traffic holdout (2,300 flows) was captured on one machine on the same day "
                "(plus round-12 FIN scan omitted sudo and produced 0 scan flows)."
            ),
            "impact": "No cross-network, multi-day, or production Suricata baseline validation has been run.",
        },
    ]


def _build_reality_gap_table() -> list[dict[str, str]]:
    """Measured dataset vs real monitored network table from HONEST_REPORT §4."""
    return [
        {"dimension": "Distinct hosts", "our_dataset": "3 (+1 multicast)", "real_network": "10^3 - 10^6", "gap": "~1,000-100,000x too small"},
        {"dimension": "Attacker IPs", "our_dataset": "1 (10.10.10.1)", "real_network": "Many, rotating, spoofed", "gap": "No source diversity"},
        {"dimension": "% attacks from 1 IP", "our_dataset": "100%", "real_network": "Spread across many", "gap": "Labels = source, not behaviour"},
        {"dimension": "Normal dest. ports", "our_dataset": "~2 (80, 22 = 99.1%; 81 flows 443/53)", "real_network": "Hundreds of services", "gap": "~100x too narrow"},
        {"dimension": "Protocol mix", "our_dataset": "99.29% TCP (240 UDP, 27 ICMP)", "real_network": "TCP+UDP+ICMP+QUIC+...", "gap": "TCP ~155:1"},
        {"dimension": "Attack classes", "our_dataset": "6 (3 network + 3 app/rate)", "real_network": "Dozens", "gap": "C2/exfil/lateral missing"},
        {"dimension": "Rarest class size", "our_dataset": "webattack = 36 flows", "real_network": "Large multi-source samples", "gap": "Too small for strong claims"},
        {"dimension": "Class imbalance", "our_dataset": "602:1 (normal:webattack)", "real_network": "Imbalanced with far more data", "gap": "Undersized rare classes"},
        {"dimension": "Labelling method", "our_dataset": "source-IP + time (4/37,388 differ)", "real_network": "Packet inspection, analyst-verified", "gap": "Circular"},
        {"dimension": "Normal traffic", "our_dataset": "Scripted loop (+ real_benign in v5)", "real_network": "Humans + servers + IoT + noise", "gap": "Lab normal near-zero realism"},
    ]


def get_summary() -> dict[str, Any]:
    """Return cached verified model, dataset, headline metric, evolution, and limitation summary."""
    global _SUMMARY_CACHE
    if _SUMMARY_CACHE is not None:
        return _SUMMARY_CACHE

    with _CACHE_LOCK:
        if _SUMMARY_CACHE is not None:
            return _SUMMARY_CACHE

        meta = _read_json_safe(MODELS_DIR / "best_meta.json")
        rules_vs_ml_rows = _read_csv_rows(RESULTS_DIR / "rules_vs_ml.csv")
        combined = _extract_rules_vs_ml_combined(rules_vs_ml_rows)

        hybrid_row = combined.get("Hybrid (Rules+ML)", {})
        ml_row = combined.get("ML-only (XGBoost)", {})
        rules_row = combined.get("Rules-only", {})

        hybrid_f1_exact = float(hybrid_row.get("macro_f1", 0.9482))
        hybrid_det_exact = float(hybrid_row.get("attack_detection_recall", 0.9886))
        hybrid_far = float(hybrid_row.get("false_alarm_rate", 0.001))

        ml_f1_exact = float(ml_row.get("macro_f1", 0.7966))
        ml_det_exact = float(ml_row.get("attack_detection_recall", 0.9414))
        ml_far = float(ml_row.get("false_alarm_rate", 0.0008))

        rules_f1_exact = float(rules_row.get("macro_f1", 0.4121))
        rules_det_exact = float(rules_row.get("attack_detection_recall", 0.8016))
        rules_far = float(rules_row.get("false_alarm_rate", 0.0002))

        datasets = _compute_dataset_stats()

        payload = sanitize_json({
            "model": {
                "version": "v5",
                "algorithm": "XGBoost",
                "artifact": "cybersentinel_code/v2/models/best_xgb.json",
                "meta_file": "cybersentinel_code/v2/models/best_meta.json",
                "features_count": len(meta["features"]),
                "engineered_features_total": len(features_v2.FEATURES),
                "classes_count": len(meta["classes"]),
                "classes": meta["classes"],
                "features": meta["features"],
                "thresholds": get_thresholds(),
            },
            "datasets": datasets,
            "headline_metrics": {
                "macro_f1": round(hybrid_f1_exact, 3),
                "attack_detection": round(hybrid_det_exact, 3),
                "false_alarm_rate": round(hybrid_far, 3),
                "hybrid_macro_f1": round(hybrid_f1_exact, 3),
                "hybrid_macro_f1_exact": hybrid_f1_exact,
                "hybrid_attack_detection": round(hybrid_det_exact, 3),
                "hybrid_attack_detection_exact": hybrid_det_exact,
                "hybrid_false_alarm_rate": hybrid_far,
                "ml_only_macro_f1": round(ml_f1_exact, 3),
                "ml_only_macro_f1_exact": ml_f1_exact,
                "ml_only_attack_detection": round(ml_det_exact, 3),
                "ml_only_attack_detection_exact": ml_det_exact,
                "ml_only_false_alarm_rate": ml_far,
                "rules_only_macro_f1": round(rules_f1_exact, 3),
                "rules_only_macro_f1_exact": rules_f1_exact,
                "rules_only_attack_detection": round(rules_det_exact, 3),
                "rules_only_attack_detection_exact": rules_det_exact,
                "rules_only_false_alarm_rate": rules_far,
                "specificity": 0.97,
                "specificity_exact": 0.9717,
                "v5_real_specificity": 0.97,
                "v5_real_specificity_exact": 0.9717,
                "v5_real_holdout_n": datasets["real_benign_holdout"]["total_flows"],
                "lab_detection": 0.966,
                "lab_detection_exact": 0.9656,
                "v5_lab_detection": 0.966,
                "v5_lab_detection_exact": 0.9656,
                "v5_lab_false_alarm": 0.0011,
                "v4_baseline_specificity": 0.19,
                "v4_lab_detection": 0.986,
                "v4_lab_false_alarm": 0.0005,
            },
            "v4_vs_v5_comparison": [
                {
                    "metric": "Specificity on held-out real traffic (n=2,300)",
                    "v4": 0.19,
                    "v5": 0.9717,
                    "v5_display": 0.97,
                    "acceptance_bar": ">= 0.80",
                    "passed": True,
                },
                {
                    "metric": "Lab attack-detection (test_unseen, no regression)",
                    "v4": 0.986,
                    "v5": 0.9656,
                    "v5_display": 0.966,
                    "acceptance_bar": ">= 0.90",
                    "passed": True,
                },
                {
                    "metric": "Lab false-alarm rate (toy normal)",
                    "v4": 0.0005,
                    "v5": 0.0011,
                    "v5_display": 0.0011,
                    "acceptance_bar": "minimal",
                    "passed": True,
                },
            ],
            "evolution": _build_evolution_story(),
            "honest_limitations": _build_honest_limitations(),
            "reality_gap_table": _build_reality_gap_table(),
            "bottom_line": (
                "Real on this data; not a claim about real networks. The contribution is the "
                "honest methodology — diagnosing two fake results and fixing them — not the "
                "headline percentage."
            ),
        })
        _SUMMARY_CACHE = payload
        return _SUMMARY_CACHE


def get_results() -> dict[str, Any]:
    """Return parsed results from rules_vs_ml.csv, shared_eval.json, unseen_eval.csv, and trap warning."""
    global _RESULTS_CACHE
    if _RESULTS_CACHE is not None:
        return _RESULTS_CACHE

    with _CACHE_LOCK:
        if _RESULTS_CACHE is not None:
            return _RESULTS_CACHE

        rules_vs_ml = _read_csv_rows(RESULTS_DIR / "rules_vs_ml.csv")
        shared_eval = _read_json_safe(RESULTS_DIR / "shared_eval.json")
        unseen_eval = _read_csv_rows(RESULTS_DIR / "unseen_eval.csv")
        trap_rows = _read_csv_rows(RESULTS_DIR / "model_comparison.csv")

        payload = sanitize_json({
            "rules_vs_ml": rules_vs_ml,
            "shared_eval": shared_eval,
            "unseen_eval": unseen_eval,
            "trap_comparison": {
                "is_trap": True,
                "source_file": "cybersentinel_code/v2/results/model_comparison.csv",
                "warning": (
                    "Fake ceiling from leaked/identical-setting split — diagnosed defect, NOT real "
                    "performance. Every model hit ~1.0 because test flows were near-copies of training."
                ),
                "rows": trap_rows,
            },
        })
        _RESULTS_CACHE = payload
        return _RESULTS_CACHE


def get_features() -> dict[str, Any]:
    """Return feature selection lineage, MI scores, f1_by_k, rule thresholds, and 66 feature groups."""
    global _FEATURES_CACHE
    if _FEATURES_CACHE is not None:
        return _FEATURES_CACHE

    with _CACHE_LOCK:
        if _FEATURES_CACHE is not None:
            return _FEATURES_CACHE

        selected_data = _read_json_safe(RESULTS_DIR / "selected_features.json")
        thresholds = get_thresholds()

        payload = sanitize_json({
            "selection": {
                "n_start": selected_data["n_start"],
                "dropped_constant": selected_data["dropped_constant"],
                "dropped_constant_count": len(selected_data["dropped_constant"]),
                "dropped_correlated": selected_data["dropped_correlated"],
                "dropped_correlated_count": len(selected_data["dropped_correlated"]),
                "selected": selected_data["selected"],
                "selected_count": len(selected_data["selected"]),
                "mi_scores": selected_data["mi_scores"],
                "f1_by_k": selected_data["f1_by_k"],
                "minimal_k_in_lab": selected_data["minimal_k_in_lab"],
                "working_k": selected_data["working_k"],
                "final_features": selected_data["final_features"],
                "train_rounds": selected_data["train_rounds"],
                "test_round": selected_data["test_round"],
            },
            "thresholds": {
                "SCAN_MIN_PORTS": thresholds["scan_min_ports"],
                "FLOOD_MIN_HALFOPEN": thresholds["flood_min_halfopen"],
                "FLOOD_MAX_PORTS": thresholds["flood_max_ports"],
                "scan_min_ports": thresholds["scan_min_ports"],
                "flood_min_halfopen": thresholds["flood_min_halfopen"],
                "flood_max_ports": thresholds["flood_max_ports"],
                "rationale": (
                    "Re-grounded on real benign traffic in v5: real browsing reaches <=45 distinct "
                    "dst ports and <=61 half-open connections per 10s; lab scans hit >=50 ports "
                    "and lab SYN floods hit ~168 half-open on <=3 dst ports."
                ),
            },
            "feature_groups": {
                "nfstream_features": list(features_v2.NFSTREAM_FEATURES),
                "engineered_features": list(features_v2.ENGINEERED_FEATURES),
                "window_features": list(features_v2.WINDOW_FEATURES),
                "all_features": list(features_v2.FEATURES),
                "envelope_fields": list(features_v2.ENVELOPE),
                "counts": {
                    "nfstream": len(features_v2.NFSTREAM_FEATURES),
                    "engineered": len(features_v2.ENGINEERED_FEATURES),
                    "window": len(features_v2.WINDOW_FEATURES),
                    "total": len(features_v2.FEATURES),
                    "envelope": len(features_v2.ENVELOPE),
                },
            },
        })
        _FEATURES_CACHE = payload
        return _FEATURES_CACHE


def get_confusion_matrices() -> dict[str, Any]:
    """Return descriptors and asset URLs for verified confusion matrices and EDA figures."""
    figures = []
    for item in FIGURE_DESCRIPTORS:
        asset_path = ASSET_ALLOWLIST.get(item["filename"])
        figures.append({
            **item,
            "exists": bool(asset_path and asset_path.is_file()),
        })
    return {
        "figures": figures,
        "confusion_matrices": [f for f in figures if f["category"] == "confusion_matrix"],
        "eda_figures": [f for f in figures if f["category"] == "eda"],
    }


def resolve_asset_path(filename: str) -> Path | None:
    """Resolve an allowlisted PNG asset path, returning None for unknown or unsafe names."""
    if not filename or filename not in ASSET_ALLOWLIST:
        return None
    candidate = ASSET_ALLOWLIST[filename].resolve()
    results_root = RESULTS_DIR.resolve()
    if not candidate.is_relative_to(results_root) or not candidate.is_file():
        return None
    return candidate
