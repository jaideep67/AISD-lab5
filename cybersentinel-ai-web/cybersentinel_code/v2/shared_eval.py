"""
CyberSentinel AI - SHARED evaluation harness (Team 10).
Every group (G2/G3/G4/G5) imports THIS so all results use the same data, split, cleaning and metrics.

Rules enforced here (do not change per group):
  - TRAIN on rows where split == "train", with duplicate rows removed.
  - TEST on rows where split == "test_unseen" (attack SETTINGS never seen in training).
  - Target column = "label" (cleaned). Never use IPs/ports/timestamps/round/setting/split as features.
  - Report: macro-F1 (mean +/- std over seeds), per-class recall with 95% Wilson CI,
            normal false-alarm rate, AND per-attacker incident detection.
            Round 9 and round 10 are reported separately AND combined, because each is one
            unseen attack setting; a single combined number can hide a setting the model misses.

CLI:  python shared_eval.py [path/to/all_flows_v3.csv]
API:  from shared_eval import load_split, evaluate_model, feature_columns
"""
import os, sys, json
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CSV = os.path.join(HERE, "data", "flows", "all_flows_v3.csv")
SEEDS = [0, 1, 2, 3, 4]
ATTACKER_IP = "10.10.10.1"

# Columns that identify a flow but must never be used as model inputs.
NON_FEATURES = {
    "round", "src_ip", "src_port", "dst_ip", "dst_port",
    "bidirectional_first_seen_ms", "bidirectional_last_seen_ms",
    "label", "label_original", "split", "setting", "is_duplicate",
}


# ---------------------------------------------------------------- data

def clean_labels(df):
    """A flow keeps its attack label only if it matches that attack's transport signature.
    udpflood is UDP (proto 17); every other attack is TCP (proto 6); bruteforce must be SSH/22.
    Anything else inside an attack window (e.g. mDNS UDP 5353 background noise the attacker host
    emitted) is relabelled normal. Returns (df, n_fixed).

    NOTE: the old rule relabelled *every* non-TCP attack flow to normal, which silently deleted
    the entire udpflood class. The per-label protocol map below is what keeps UDP attacks alive."""
    proto = df["protocol"]
    is_udp_attack = df["label"] == "udpflood"
    bad = (df["label"] != "normal") & (
        (is_udp_attack & (proto != 17))                                  # udpflood must be UDP
        | (~is_udp_attack & (proto != 6))                                # all other attacks TCP
        | ((df["label"] == "bruteforce") & (df["dst_port"] != 22))       # bruteforce is SSH/22
    )
    out = df.copy()
    out.loc[bad, "label"] = "normal"
    return out, int(bad.sum())


def feature_columns(df, drop_constant=True):
    """The model-input columns. drop_constant removes always-0 flags (CWR/ECE/URG etc.)."""
    feats = [c for c in df.columns if c not in NON_FEATURES]
    if drop_constant:
        feats = [c for c in feats if df[c].nunique() > 1]
    return feats


def load_split(csv_path=DEFAULT_CSV, selected_features=None, drop_constant=True):
    """Returns (train_df, test_df, feature_list, n_labels_fixed). Train is de-duplicated."""
    df = pd.read_csv(csv_path)
    df, n_fixed = clean_labels(df)
    feats = selected_features or feature_columns(df, drop_constant=drop_constant)
    train = df[df["split"] == "train"].copy()
    if "is_duplicate" in train.columns:
        train = train[~train["is_duplicate"].astype(bool)]
    else:
        train = train.loc[~train[feats].round(6).duplicated()]
    test = df[df["split"] == "test_unseen"].copy()
    return train, test, feats, n_fixed


# ---------------------------------------------------------------- metrics

def wilson(k, n, z=1.96):
    """95% confidence interval for a proportion k/n (small-sample safe)."""
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    centre = p + z * z / (2 * n)
    half = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (round((centre - half) / d, 4), round((centre + half) / d, 4))


def _macro_f1(y_true, y_pred, classes):
    f1s = []
    for c in classes:
        tp = int(((y_true == c) & (y_pred == c)).sum())
        fp = int(((y_true != c) & (y_pred == c)).sum())
        fn = int(((y_true == c) & (y_pred != c)).sum())
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1s.append(2 * prec * rec / (prec + rec) if prec + rec else 0.0)
    return float(np.mean(f1s))


def flow_metrics(y_true, y_pred, classes, normal="normal"):
    """Per-split flow-level metrics for one prediction vector."""
    y_true = np.asarray(y_true); y_pred = np.asarray(y_pred)
    out = {
        "n": int(len(y_true)),
        "accuracy": round(float((y_true == y_pred).mean()), 4),
        "macro_f1": round(_macro_f1(y_true, y_pred, classes), 4),
    }
    for c in classes:
        n = int((y_true == c).sum())
        k = int(((y_true == c) & (y_pred == c)).sum())
        out[f"recall_{c}"] = round(k / n, 4) if n else None
        out[f"recall_{c}_ci"] = wilson(k, n)
        out[f"support_{c}"] = n
    tn = int(((y_true == normal) & (y_pred == normal)).sum())
    fp = int(((y_true == normal) & (y_pred != normal)).sum())
    out["false_alarm_rate"] = round(fp / (tn + fp), 4) if (tn + fp) else None
    # Binary attack-vs-normal detection: did we RAISE AN ALARM at all (ignoring which attack type)?
    # This is the headline NIDS number: detection can be near-perfect even when type-classification errs.
    na = int((y_true != normal).sum())
    da = int(((y_true != normal) & (y_pred != normal)).sum())
    out["attack_detection_recall"] = round(da / na, 4) if na else None
    out["attack_detection_ci"] = wilson(da, na)
    return out


def incident_metrics(test_df, y_pred, normal="normal"):
    """Per-attacker-IP detection: proven NIDS judge a SOURCE over time, not one flow.
    An attacker IP is 'detected' if ANY of its flows in an attack window is flagged non-normal."""
    t = test_df.copy()
    t["_pred"] = y_pred
    atk = t[t["src_ip"] == ATTACKER_IP]
    per_type = {}
    for label, g in atk.groupby("label"):
        if label == normal:
            continue
        flagged = int((g["_pred"] != normal).sum())
        per_type[label] = {
            "attacker_flows": int(len(g)),
            "flows_flagged": flagged,
            "flagged_rate": round(flagged / len(g), 4),
        }
    detected = int((atk["_pred"] != normal).any()) if len(atk) else 0
    return {"attacker_ip": ATTACKER_IP, "attacker_detected": bool(detected), "per_attack_type": per_type}


# ---------------------------------------------------------------- model runner

def _make_model(name, seed):
    """Built-in baselines. Teammates can instead pass their own predict function to evaluate_model."""
    from sklearn.preprocessing import StandardScaler
    from sklearn.pipeline import make_pipeline
    from sklearn.linear_model import LogisticRegression
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.tree import DecisionTreeClassifier
    from sklearn.neural_network import MLPClassifier
    if name == "LogisticRegression":
        return make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, class_weight="balanced"))
    if name == "DecisionTree":
        return DecisionTreeClassifier(max_depth=6, random_state=seed, class_weight="balanced")
    if name == "RandomForest":
        return RandomForestClassifier(200, class_weight="balanced", random_state=seed, n_jobs=-1)
    if name == "MLP":
        return make_pipeline(StandardScaler(), MLPClassifier((64, 32), max_iter=400, random_state=seed))
    if name == "XGBoost":
        from xgboost import XGBClassifier
        return XGBClassifier(n_estimators=200, max_depth=4, learning_rate=0.1,
                             tree_method="hist", random_state=seed, verbosity=0)
    raise ValueError(f"unknown model {name}")


def _fit_predict_builtin(name, seed, Xtr, ytr, Xte, classes):
    m = _make_model(name, seed)
    if name == "XGBoost":
        enc = {c: i for i, c in enumerate(classes)}
        w = pd.Series(ytr).map(len(ytr) / (len(classes) * pd.Series(ytr).value_counts())).to_numpy()
        m.fit(Xtr, np.array([enc[c] for c in ytr]), sample_weight=w)
        return np.array([classes[i] for i in m.predict(Xte)])
    m.fit(Xtr, ytr)
    return m.predict(Xte)


def evaluate_model(model_name, csv_path=DEFAULT_CSV, selected_features=None,
                   seeds=SEEDS, predict_fn=None):
    """Evaluate one model over several seeds on the shared split.

    predict_fn (optional): a callable(Xtr, ytr, Xte, classes, seed) -> y_pred array, so a group can
    plug in its OWN model (LSTM, stacking, SHAP pipeline) and get identical metrics. If None, a
    built-in baseline named by model_name is used.

    Returns a dict with per-seed and averaged metrics for round 9, round 10 and combined.
    """
    train, test, feats, n_fixed = load_split(csv_path, selected_features)
    feats = [f for f in (selected_features or feats) if f in train.columns]
    classes = sorted(train["label"].unique())
    Xtr, ytr = train[feats].to_numpy(float), train["label"].to_numpy()

    # One subset per unseen round (each round is one unseen attack SETTING), plus combined.
    # Dynamic so new unseen rounds (e.g. round 12, setting B) are reported without code changes.
    subsets = {f"round{r}": test[test["round"] == r] for r in sorted(test["round"].unique())}
    subsets["combined"] = test
    per_seed = {k: [] for k in subsets}
    incidents = {k: [] for k in subsets}

    for seed in seeds:
        preds = {}
        for key, sub in subsets.items():
            if len(sub) == 0:
                continue
            Xte = sub[feats].to_numpy(float)
            if predict_fn is not None:
                yp = np.asarray(predict_fn(Xtr, ytr, Xte, classes, seed))
            else:
                yp = _fit_predict_builtin(model_name, seed, Xtr, ytr, Xte, classes)
            preds[key] = yp
            per_seed[key].append(flow_metrics(sub["label"].to_numpy(), yp, classes))
            incidents[key].append(incident_metrics(sub, yp))

    def summarise(rows):
        if not rows:
            return {}
        agg = {"n": rows[0]["n"], "seeds": len(rows)}
        for metric in ["accuracy", "macro_f1", "false_alarm_rate", "attack_detection_recall"]:
            vals = [r[metric] for r in rows if r[metric] is not None]
            agg[metric + "_mean"] = round(float(np.mean(vals)), 4) if vals else None
            agg[metric + "_std"] = round(float(np.std(vals)), 4) if vals else None
        for c in classes:
            vals = [r[f"recall_{c}"] for r in rows if r.get(f"recall_{c}") is not None]
            agg[f"recall_{c}_mean"] = round(float(np.mean(vals)), 4) if vals else None
            agg[f"support_{c}"] = rows[0].get(f"support_{c}")
            agg[f"recall_{c}_ci"] = rows[0].get(f"recall_{c}_ci")
        return agg

    return {
        "model": model_name,
        "n_features": len(feats),
        "labels_fixed": n_fixed,
        "train_rows": int(len(train)),
        "seeds": list(seeds),
        "classes": classes,
        "flow_level": {k: summarise(v) for k, v in per_seed.items()},
        "incident_level": {k: (v[0] if v else {}) for k, v in incidents.items()},
    }


# ---------------------------------------------------------------- CLI

def main():
    csv_path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_CSV
    import argparse
    sel = None
    sel_path = os.path.join(HERE, "results", "selected_features.json")
    if os.path.exists(sel_path):
        sel = json.load(open(sel_path)).get("final_features")

    train, test, feats_all, n_fixed = load_split(csv_path)
    print(f"Dataset: {csv_path}")
    print(f"Labels fixed by cleaning: {n_fixed}")
    print(f"Train rows (de-duplicated): {len(train)} | test_unseen rows: {len(test)}")
    print(pd.crosstab(test["round"], test["label"]).to_string())

    feature_sets = {"selected22": [f for f in (sel or []) if f in train.columns] or feats_all,
                    "all": feats_all}
    all_results = {}
    print(f"\n{'model':<16}{'feats':<7}{'combined F1':<16}{'attack-detect':<14}{'false-alarm':<12}")
    print("(macro-F1 = did we name the RIGHT attack type; attack-detect = did we raise ANY alarm)")
    for fs_name, feats in feature_sets.items():
        for model_name in ["LogisticRegression", "DecisionTree", "RandomForest", "XGBoost"]:
            res = evaluate_model(model_name, csv_path, selected_features=feats)
            all_results[f"{model_name}__{fs_name}"] = res
            comb = res["flow_level"].get("combined", {})
            f1 = comb.get("macro_f1_mean"); f1s = comb.get("macro_f1_std")
            det = comb.get("attack_detection_recall_mean"); fa = comb.get("false_alarm_rate_mean")
            print(f"{model_name:<16}{fs_name:<7}{f'{f1:.3f}+/-{f1s:.3f}':<16}"
                  f"{(f'{det:.3f}' if det is not None else '-'):<14}{(f'{fa:.4f}' if fa is not None else '-'):<12}")

    out = os.path.join(HERE, "results", "shared_eval.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump(all_results, open(out, "w"), indent=1, default=str)
    print(f"\nSaved {out}")
    # Incident view for the strongest baseline
    inc = all_results["XGBoost__selected22"]["incident_level"]
    print("\nIncident detection (XGBoost, 22 feat) per unseen round:")
    for split in sorted(k for k in inc if k != "combined"):
        d = inc.get(split, {})
        if d:
            print(f"  {split}: attacker_detected={d['attacker_detected']} | " +
                  " ".join(f"{k}:{v['flows_flagged']}/{v['attacker_flows']}" for k, v in d["per_attack_type"].items()))


if __name__ == "__main__":
    main()
