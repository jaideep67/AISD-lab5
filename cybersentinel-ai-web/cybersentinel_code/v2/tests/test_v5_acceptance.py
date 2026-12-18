"""
v5 ACCEPTANCE TESTS (Increment 0 of the specificity fix) — written BEFORE the fix.

These define the bar the v5 work must clear:
  1. test_real_specificity   -> specificity >= 0.80 on a HELD-OUT real-traffic capture.
     Starts RED: the held-out capture does not exist yet (Increment 2 produces it), and the
     current v4 model scores ~0.19 on real traffic. Goes GREEN only after the real-benign
     retrain (v5) AND when pointed at the v5 model.
  2. test_no_regression      -> lab attack-detection recall >= 0.90 on the dataset of record.
     A GUARD: green now (v4 ~0.986); must STAY green after retraining, so we don't "fix"
     specificity by making the model blind to attacks.

Override paths via env vars so Increment 5 can point these at the v5 artifacts without edits:
  CYBER_DATASET    - flows CSV for the lab no-regression check   (default: all_flows_v4.csv)
  CYBER_HOLDOUT    - held-out real-traffic feature CSV            (default: real_benign_holdout_flows.csv)
  CYBER_MODEL_DIR  - dir with best_xgb.json/best_meta.json        (default: models/)
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import pandas as pd
import pytest
import detect_core as dc
import shared_eval as se
import behaviour_rules as br

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SPEC_BAR = 0.80      # specificity target on real traffic
DETECT_BAR = 0.90    # lab attack-detection floor (no-regression)

DATASET = os.environ.get("CYBER_DATASET",
                         os.path.join(HERE, "data", "flows", "all_flows_v4.csv"))
HOLDOUT = os.environ.get("CYBER_HOLDOUT",
                         os.path.join(HERE, "data", "flows", "real_benign_holdout_flows.csv"))
MODEL_DIR = os.environ.get("CYBER_MODEL_DIR", os.path.join(HERE, "models"))


def test_real_specificity():
    """TARGET (RED until v5): on held-out REAL normal traffic, the model must leave >=80% alone."""
    if not os.path.exists(HOLDOUT):
        pytest.fail(
            f"RED (expected until Increment 2): no held-out real-traffic capture at {HOLDOUT}. "
            f"Produce it with the flow-logging detector on enp0s3, then re-run.")
    model, feat_order, classes = dc.load_model(MODEL_DIR)
    df = pd.read_csv(HOLDOUT)
    missing = [c for c in feat_order if c not in df.columns]
    assert not missing, f"held-out capture missing model feature columns: {missing[:8]}"
    preds = br.hybrid_predict(df, model, feat_order, classes)  # the deployed system = ML + rules
    specificity = float((preds == dc.NORMAL).mean())
    print(f"\n[real_specificity] n={len(df)}  specificity={specificity:.4f}  bar={SPEC_BAR}")
    assert specificity >= SPEC_BAR, (
        f"specificity {specificity:.3f} < {SPEC_BAR} on {len(df)} real normal flows "
        f"(false-alarm {1-specificity:.3f}). v5 retrain on real benign not yet sufficient.")


def test_no_regression():
    """GUARD: the DEPLOYED model (MODEL_DIR) must still raise an alarm on >=90% of unseen lab
    attacks. Tests the actual saved artifact, so it catches a v5 model that went blind."""
    assert os.path.exists(DATASET), f"dataset of record not found: {DATASET}"
    model, feat_order, classes = dc.load_model(MODEL_DIR)
    _tr, te, _feats, _n = se.load_split(DATASET)
    preds = br.hybrid_predict(te, model, feat_order, classes)  # the deployed system = ML + rules
    mt = se.flow_metrics(te["label"].to_numpy(), preds, classes)
    det = mt["attack_detection_recall"]
    assert det is not None, "no attack_detection_recall computed"
    print(f"\n[no_regression] MODEL_DIR={os.path.basename(MODEL_DIR)}  "
          f"lab attack-detection recall={det:.4f}  floor={DETECT_BAR}")
    assert det >= DETECT_BAR, (
        f"REGRESSION: lab attack-detection {det:.3f} < {DETECT_BAR} — the model went blind to "
        f"attacks. A specificity gain that breaks this is not acceptable.")
