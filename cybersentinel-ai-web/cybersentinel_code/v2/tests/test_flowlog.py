"""Increment 1 test (written BEFORE wiring detect_v2.py): the flow logger must record EVERY
flow's full feature row + prediction, with a schema that is directly mergeable into training.
Runs on Windows because detect_core has no nfstream dependency."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd
import detect_core as dc

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _feat_order():
    _, feat_order, _ = dc.load_model()
    return feat_order


def test_flowlog_schema_and_every_row(tmp_path):
    feat_order = _feat_order()
    out = str(tmp_path / "flows_log.csv")
    fl = dc.FlowLogger(out, feat_order, label="normal")

    # three flows, including NORMAL ones that the alert path would DROP — they must still be logged.
    ident = {"src_ip": "10.0.2.15", "src_port": 51000, "dst_ip": "142.250.0.1", "dst_port": 443}
    base = {k: 0.0 for k in feat_order}
    fl.log(base, ident, "normal", 0.99)
    fl.log(base, ident, "scan", 0.80)
    fl.log(base, ident, "normal", 0.95)
    fl.close()

    df = pd.read_csv(out)
    # every flow logged, not just the one alert
    assert len(df) == 3, f"expected 3 logged flows, got {len(df)}"
    # schema: identifiers + all 66 model features + pred/conf/label
    for c in dc.IDENT_COLS + ["pred_label", "confidence", "label"]:
        assert c in df.columns, f"missing column {c}"
    missing_feats = [f for f in feat_order if f not in df.columns]
    assert not missing_feats, f"missing feature columns: {missing_feats[:8]}"
    # ground-truth label fixed for the capture (mergeable as normal)
    assert (df["label"] == "normal").all()
    # predictions preserved verbatim (so we can measure specificity from this file)
    assert list(df["pred_label"]) == ["normal", "scan", "normal"]
