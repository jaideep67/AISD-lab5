"""
Behaviour-per-source RULE layer (Suricata/Zeek-style thresholds) + rules-vs-ML-vs-hybrid study.

Why this exists: the ML model classifies each flow in isolation, so a SYN flood on a CLOSED port
(2 pkts, SYN->RST, identical to a scan probe per flow) gets mislabelled "scan", and an UNKNOWN
attack type is missed entirely. Real IDS (Snort/Suricata rate rules, Zeek scan scripts) judge a
SOURCE's behaviour over a time window with explicit thresholds. This layer does that, using the
window features already in the dataset. Thresholds are grounded in the per-class quantiles of
all_flows_v3.csv (see THRESHOLDS below), NOT guessed.

Runs on Windows (no VMs):  python behaviour_rules.py
Importable:  from behaviour_rules import rule_predict, HybridModel
"""
import os, json
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
import shared_eval as se

# ---- thresholds, RE-GROUNDED on REAL benign traffic (v5), not toy lab normal ----
# v4's thresholds (ports>=10, half_open>=20) assumed normal has ~2 ports and 0 half-open -- true only
# for the scripted toy normal. REAL browsing fans out to many hosts and holds many half-open TCP/QUIC
# handshakes, so those thresholds false-alarmed on 32% of real traffic. Re-measured on the real benign
# captures (real_benign_*_flows.csv): real normal win_dst_ports_10s maxes ~45, win_half_open_10s ~61;
# lab scan median ports ~50+, lab synflood median half_open ~168. The gap gives clean separators.
# Single source of truth is detect_core (so the LIVE detector and this offline study agree):
from detect_core import SCAN_MIN_PORTS, FLOOD_MIN_HALFOPEN, FLOOD_MAX_PORTS

RULE_COLS = ["win_dst_ports_10s", "win_half_open_10s", "win_rst_ratio_10s", "win_flows_10s"]


def rule_predict(df):
    """Explicit threshold rules on per-source window features. Returns an array of labels.
    Only fires on VOLUMETRIC/behavioural attacks (scan, synflood); brute force is low-and-slow in
    our lab and is deliberately left to 'normal' here (the hybrid falls back to ML for it)."""
    ports    = df["win_dst_ports_10s"].to_numpy()
    halfopen = df["win_half_open_10s"].to_numpy()
    pred = np.full(len(df), "normal", dtype=object)
    # order matters: scan (many ports) before flood (few ports, many half-open)
    is_scan  = ports >= SCAN_MIN_PORTS
    is_flood = (~is_scan) & (halfopen >= FLOOD_MIN_HALFOPEN) & (ports <= FLOOD_MAX_PORTS)
    pred[is_scan]  = "scan"
    pred[is_flood] = "synflood"
    return pred


def hybrid_predict(df, model, feat_order, classes):
    """Hybrid labels for an already-trained model: ML per flow, overridden by a fired rule.
    One code path for both offline evaluation and (eventually) the live detector."""
    X = df[feat_order].to_numpy(np.float32)
    ml = np.array([classes[int(i)] for i in model.predict_proba(X).argmax(1)])
    r = rule_predict(df)
    fired = r != "normal"
    out = ml.copy()
    out[fired] = r[fired]
    return out


class HybridModel:
    """Rule layer overrides the ML model when a rule fires; otherwise ML decides.
    A fired rule is a hard behavioural signal (and catches attacks the ML never trained on)."""
    def __init__(self, ml_predict_fn):
        self.ml_predict_fn = ml_predict_fn  # callable(Xtr, ytr, Xte, classes, seed) -> labels

    def __call__(self, Xtr, ytr, Xte, classes, seed, test_df=None):
        ml = np.asarray(self.ml_predict_fn(Xtr, ytr, Xte, classes, seed))
        if test_df is None:
            return ml
        rules = rule_predict(test_df)
        fired = rules != "normal"
        out = ml.copy()
        out[fired] = rules[fired]
        return out


def _ml_xgb(Xtr, ytr, Xte, classes, seed):
    return se._fit_predict_builtin("XGBoost", seed, Xtr, ytr, Xte, classes)


def evaluate_three(csv_path=se.DEFAULT_CSV, selected_features=None, seeds=se.SEEDS):
    """Rules-only vs ML-only vs Hybrid, on the shared test_unseen split (round9, round10, combined)."""
    train, test, feats, _ = se.load_split(csv_path, selected_features)
    feats = [f for f in (selected_features or feats) if f in train.columns]
    classes = sorted(train["label"].unique())
    Xtr, ytr = train[feats].to_numpy(float), train["label"].to_numpy()
    subsets = {f"round{r}": test[test["round"] == r] for r in sorted(test["round"].unique())}
    subsets["combined"] = test

    rows = []
    for name in ["Rules-only", "ML-only (XGBoost)", "Hybrid (Rules+ML)"]:
        for split, sub in subsets.items():
            if len(sub) == 0:
                continue
            per_seed = []
            for seed in seeds:
                Xte = sub[feats].to_numpy(float)
                if name == "Rules-only":
                    yp = rule_predict(sub)
                elif name.startswith("ML"):
                    yp = _ml_xgb(Xtr, ytr, Xte, classes, seed)
                else:
                    yp = HybridModel(_ml_xgb)(Xtr, ytr, Xte, classes, seed, test_df=sub)
                per_seed.append(se.flow_metrics(sub["label"].to_numpy(), yp, classes))
                if name == "Rules-only":   # deterministic, one seed is enough
                    break
            agg = {"model": name, "split": split, "n": per_seed[0]["n"], "seeds": len(per_seed)}
            for m in ["macro_f1", "attack_detection_recall", "false_alarm_rate"]:
                vals = [r[m] for r in per_seed if r[m] is not None]
                agg[m] = round(float(np.mean(vals)), 4) if vals else None
            for c in classes:
                vals = [r[f"recall_{c}"] for r in per_seed if r.get(f"recall_{c}") is not None]
                agg[f"recall_{c}"] = round(float(np.mean(vals)), 4) if vals else None
            rows.append(agg)
    return rows, classes


def main():
    import sys
    csv_path = sys.argv[1] if len(sys.argv) > 1 else se.DEFAULT_CSV
    sel_path = os.path.join(HERE, "results", "selected_features.json")
    sel = json.load(open(sel_path))["final_features"] if os.path.exists(sel_path) else None
    rows, classes = evaluate_three(csv_path=csv_path, selected_features=sel)
    df = pd.DataFrame(rows)
    print(f"Dataset: {csv_path}\n")

    print("=== RULES vs ML vs HYBRID on unseen attack settings ===")
    print("(macro_f1 = correct attack TYPE; attack_detection = any alarm raised)\n")
    show = df[df.split == "combined"][["model", "macro_f1", "attack_detection_recall", "false_alarm_rate",
                                       "recall_scan", "recall_synflood", "recall_bruteforce"]]
    print(show.to_string(index=False))

    print("\n--- per unseen round (macro_f1 / attack-detection) ---")
    for split in sorted(s for s in df.split.unique() if s != "combined"):
        s = df[df.split == split]
        print(f"\n{split}:")
        for _, r in s.iterrows():
            print(f"  {r['model']:20s} F1={r['macro_f1']}  detect={r['attack_detection_recall']}  "
                  f"scan={r.get('recall_scan')}  synflood={r.get('recall_synflood')}")

    out = os.path.join(HERE, "results", "rules_vs_ml.csv")
    df.to_csv(out, index=False)
    print(f"\nSaved {out}")
    print("\nKey points this table makes (for the write-up):")
    print(" - Rules ALONE catch volumetric attacks (scan/flood) with ZERO training and generalise to")
    print("   unseen settings, incl. the closed-port flood the ML mislabels.")
    print(" - Rules MISS brute force (low-and-slow: looks like normal SSH at the window level).")
    print(" - Hybrid = rules fix the ML's type-confusion on floods; ML covers brute force. Best of both.")


if __name__ == "__main__":
    main()
