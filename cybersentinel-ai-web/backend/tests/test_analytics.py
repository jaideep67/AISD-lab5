"""Unit and integration tests for the CyberSentinel AI Dataset & ML Analytics API."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.routers import analytics  # noqa: E402


def _reject_nan_constant(token: str) -> None:
    raise ValueError(f"Non-standard JSON constant found: {token!r}")


def _strict_json_loads(raw_text: str):
    """Parse JSON strictly, failing if NaN, Infinity, or -Infinity appear."""
    return json.loads(raw_text, parse_constant=_reject_nan_constant)


@pytest.fixture()
def analytics_client():
    app = FastAPI(title="CyberSentinel Analytics Test App")
    app.include_router(analytics.router)
    with TestClient(app) as client:
        yield client


def test_analytics_summary_verified_metrics_and_caching(analytics_client: TestClient):
    t0 = time.perf_counter()
    res1 = analytics_client.get("/api/analytics/summary")
    t1 = time.perf_counter()
    res2 = analytics_client.get("/api/analytics/summary")
    t2 = time.perf_counter()

    assert res1.status_code == 200
    assert res2.status_code == 200

    data = _strict_json_loads(res1.text)
    data2 = _strict_json_loads(res2.text)
    assert data == data2
    # Cached repeat call should be practically instant (< 50ms)
    assert (t2 - t1) < 0.05 or (t2 - t1) <= (t1 - t0)

    # Model metadata (models/best_meta.json)
    model = data["model"]
    assert model["version"] == "v5"
    assert model["algorithm"] == "XGBoost"
    assert model["features_count"] == 22
    assert model["engineered_features_total"] == 66
    assert model["classes_count"] == 7
    assert model["classes"] == [
        "bruteforce",
        "normal",
        "scan",
        "slowloris",
        "synflood",
        "udpflood",
        "webattack",
    ]

    # Dataset counts
    v4 = data["datasets"]["all_flows_v4"]
    assert v4["total_flows"] == 37388
    assert v4["splits"] == {"train": 28393, "test_unseen": 8995}
    assert v4["train_deduplicated_flows"] == 21840
    assert sum(v4["class_counts_total"].values()) == 37388
    assert sum(v4["class_counts_train"].values()) == 28393
    assert sum(v4["class_counts_test_unseen"].values()) == 8995
    assert v4["label_vs_original_diff_rows"] == 4

    assert data["datasets"]["real_benign_holdout"]["total_flows"] == 2300
    assert data["datasets"]["real_benign_train"]["total_flows"] == 4972

    # Verified headline metrics
    hm = data["headline_metrics"]
    assert hm["macro_f1"] == 0.948
    assert hm["attack_detection"] == 0.989
    assert hm["false_alarm_rate"] == 0.001
    assert hm["specificity"] == 0.97
    assert hm["specificity_exact"] == 0.9717
    assert hm["lab_detection"] == 0.966
    assert hm["lab_detection_exact"] == 0.9656
    assert hm["v4_baseline_specificity"] == 0.19

    # 5-version evolution narrative & 8 honest limitations
    assert len(data["evolution"]) == 5
    assert [s["version"] for s in data["evolution"]] == ["v1", "v2/v3", "hybrid", "v4", "v5"]
    assert len(data["honest_limitations"]) == 8


def test_analytics_results_sanitized_json_and_trap_warning(analytics_client: TestClient):
    res = analytics_client.get("/api/analytics/results")
    assert res.status_code == 200

    # Must be strictly valid RFC-8259 JSON with zero NaN/Infinity tokens
    data = _strict_json_loads(res.text)

    # rules_vs_ml.csv
    rules_vs_ml = data["rules_vs_ml"]
    assert len(rules_vs_ml) == 12
    hybrid_combined = [
        r for r in rules_vs_ml if r["model"] == "Hybrid (Rules+ML)" and r["split"] == "combined"
    ]
    assert len(hybrid_combined) == 1
    assert hybrid_combined[0]["macro_f1"] == 0.9482
    assert hybrid_combined[0]["attack_detection_recall"] == 0.9886
    assert hybrid_combined[0]["false_alarm_rate"] == 0.001

    # shared_eval.json (originally had NaN CIs on zero-support classes like slowloris in round9)
    shared_eval = data["shared_eval"]
    assert "LogisticRegression__selected22" in shared_eval
    round9 = shared_eval["LogisticRegression__selected22"]["flow_level"]["round9"]
    assert round9["recall_slowloris_ci"] == [None, None]

    # unseen_eval.csv
    assert len(data["unseen_eval"]) == 28

    # model_comparison.csv MUST be isolated inside trap_comparison with is_trap: true
    assert "model_comparison" not in data
    trap = data["trap_comparison"]
    assert trap["is_trap"] is True
    assert "warning" in trap and "trap" in trap["warning"].lower() or "fake" in trap["warning"].lower()
    assert len(trap["rows"]) == 6
    xgb_trap = [r for r in trap["rows"] if r["model"] == "XGBoost"][0]
    assert xgb_trap["macro_f1"] == 1.0


def test_analytics_features_and_thresholds(analytics_client: TestClient):
    res = analytics_client.get("/api/analytics/features")
    assert res.status_code == 200
    data = _strict_json_loads(res.text)

    sel = data["selection"]
    assert sel["n_start"] == 66
    assert sel["dropped_constant_count"] == 9
    assert sel["dropped_correlated_count"] == 35
    assert sel["selected_count"] == 22
    assert len(sel["mi_scores"]) == 22
    assert "3" in sel["f1_by_k"] and "22" in sel["f1_by_k"]

    thresh = data["thresholds"]
    assert thresh["SCAN_MIN_PORTS"] == 50
    assert thresh["FLOOD_MIN_HALFOPEN"] == 60
    assert thresh["FLOOD_MAX_PORTS"] == 3

    groups = data["feature_groups"]
    assert groups["counts"]["nfstream"] == 58
    assert groups["counts"]["engineered"] == 3
    assert groups["counts"]["window"] == 5
    assert groups["counts"]["total"] == 66
    assert groups["counts"]["envelope"] == 6


def test_analytics_confusion_matrix_and_assets_allowlist(analytics_client: TestClient):
    res = analytics_client.get("/api/analytics/confusion-matrix")
    assert res.status_code == 200
    data = _strict_json_loads(res.text)

    expected_files = {
        "confusion_unseen.png",
        "confusion_best.png",
        "class_counts.png",
        "correlation_top15.png",
        "f1_vs_k.png",
        "mutual_info_top20.png",
    }
    returned_files = {fig["filename"] for fig in data["figures"]}
    assert returned_files == expected_files
    for fig in data["figures"]:
        assert fig["exists"] is True
        assert fig["url"] == f"/api/analytics/assets/{fig['filename']}"
        asset_res = analytics_client.get(fig["url"])
        assert asset_res.status_code == 200
        assert asset_res.headers["content-type"].startswith("image/png")
        assert asset_res.content[:8] == b"\x89PNG\r\n\x1a\n"


@pytest.mark.parametrize(
    "bad_path",
    [
        "/api/analytics/assets/nonexistent.png",
        "/api/analytics/assets/model_comparison.csv",
        "/api/analytics/assets/best_meta.json",
        "/api/analytics/assets/..%2Fmodels%2Fbest_meta.json",
        "/api/analytics/assets/..%5Cresults%5Crules_vs_ml.csv",
        "/api/analytics/assets/eda%2Fclass_counts.png",
        "/api/analytics/assets/../confusion_best.png",
    ],
)
def test_analytics_assets_rejects_non_allowlisted_and_traversal(
    analytics_client: TestClient, bad_path: str
):
    res = analytics_client.get(bad_path)
    assert res.status_code == 404
