"""Single sys.path bridge to the read-only cybersentinel_code/v2 package."""
from __future__ import annotations

import threading
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]  # Network_Intrusion_AISD/
V2_DIR = REPO_ROOT / "cybersentinel_code" / "v2"
DATA_FLOWS_DIR = V2_DIR / "data" / "flows"
MODELS_DIR = V2_DIR / "models"
RESULTS_DIR = V2_DIR / "results"
EDA_RESULTS_DIR = RESULTS_DIR / "eda"


def ensure_v2_on_path() -> Path:
    v2_str = str(V2_DIR)
    if v2_str not in sys.path:
        sys.path.insert(0, v2_str)
    return V2_DIR


ensure_v2_on_path()
import detect_core  # noqa: E402
import features_v2  # noqa: E402
import behaviour_rules  # noqa: E402

_MODEL_LOCK = threading.Lock()
_MODEL_BUNDLE: tuple[Any, list[str], list[str]] | None = None

PRIMARY_DATASETS = (
    "all_flows_v4.csv",
    "real_benign_holdout_flows.csv",
    "real_benign_train_flows.csv",
)


def get_model_bundle() -> tuple[Any, list[str], list[str]]:
    """Load and cache (model, feat_order, classes) from cybersentinel_code/v2/models."""
    global _MODEL_BUNDLE
    if _MODEL_BUNDLE is not None:
        return _MODEL_BUNDLE
    with _MODEL_LOCK:
        if _MODEL_BUNDLE is None:
            model, feat_order, classes = detect_core.load_model(str(MODELS_DIR))
            _MODEL_BUNDLE = (model, list(feat_order), list(classes))
    return _MODEL_BUNDLE


def get_thresholds() -> dict[str, int]:
    """Return authoritative v5 hybrid behaviour-rule thresholds from detect_core."""
    return {
        "scan_min_ports": int(detect_core.SCAN_MIN_PORTS),
        "flood_min_halfopen": int(detect_core.FLOOD_MIN_HALFOPEN),
        "flood_max_ports": int(detect_core.FLOOD_MAX_PORTS),
    }


def list_available_datasets() -> list[str]:
    """List verified flow datasets present on disk."""
    if not DATA_FLOWS_DIR.exists():
        return []
    found = [name for name in PRIMARY_DATASETS if (DATA_FLOWS_DIR / name).is_file()]
    return found


__all__ = [
    "REPO_ROOT",
    "V2_DIR",
    "DATA_FLOWS_DIR",
    "MODELS_DIR",
    "RESULTS_DIR",
    "EDA_RESULTS_DIR",
    "ensure_v2_on_path",
    "detect_core",
    "features_v2",
    "behaviour_rules",
    "get_model_bundle",
    "get_thresholds",
    "list_available_datasets",
]
