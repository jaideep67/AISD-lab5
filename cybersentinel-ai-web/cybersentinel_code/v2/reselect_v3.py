"""
Step 2 rigor (runs on Windows, no VMs):
 1. RE-SELECT features on the v3 training data (the shipped 22 were chosen on the OLD easy
    rounds 3-5-6 and are stale). Selection uses TRAIN rounds only; test_unseen is never touched.
 2. Pick k with a proper VALIDATION split that mimics the real task: leave the LATEST train round
    out as validation (train on the earlier train rounds). No peeking at test_unseen.
 3. Document class imbalance and the small-sample (69 brute-force) caveat.
Writes results/selected_features_v3.json and results/rigor_report.json
"""
import os, json
import numpy as np, pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import f1_score
import features_v2 as fv
import select_features as sf
import shared_eval as se

HERE = os.path.dirname(os.path.abspath(__file__)); RES = os.path.join(HERE, "results")
TRAIN_ROUNDS = [3, 4, 5, 6, 7, 8]
VAL_ROUND = 8   # latest train round held out for validation (closest proxy to 'unseen next round')


def main():
    df = pd.read_csv(se.DEFAULT_CSV)
    df, n_fixed = se.clean_labels(df)
    train_all = df[df["split"] == "train"].copy()
    train_all = train_all[~train_all["is_duplicate"].astype(bool)]

    # ---- 1. class imbalance (documented) ----
    counts = train_all["label"].value_counts().to_dict()
    imbalance = {c: round(counts["normal"] / counts[c], 1) for c in counts}
    print("TRAIN class counts:", counts)
    print("Imbalance vs normal:", imbalance)
    test = df[df["split"] == "test_unseen"]
    test_counts = test["label"].value_counts().to_dict()
    print("TEST_UNSEEN counts:", test_counts, "-> brute force has only", test_counts.get("bruteforce"), "flows (fragile).")

    # ---- 2. feature selection on TRAIN ONLY ----
    sel = sf.select(train_all, corr_thresh=0.95)
    ranked = sel["selected"]
    print(f"\nSelection on v3 train: {sel['n_start']} -> dropped {len(sel['dropped_constant'])} constant,"
          f" {len(sel['dropped_correlated'])} correlated -> {len(ranked)} non-redundant ranked features")

    # ---- 3. choose k with a validation split (train earlier rounds -> validate on VAL_ROUND) ----
    tr = train_all[train_all["round"] != VAL_ROUND]
    va = train_all[train_all["round"] == VAL_ROUND]
    classes = sorted(train_all["label"].unique())
    f1_by_k = {}
    for k in range(3, len(ranked) + 1):
        feats = ranked[:k]
        m = RandomForestClassifier(200, class_weight="balanced", random_state=0, n_jobs=-1)
        m.fit(tr[feats].to_numpy(float), tr["label"])
        yp = m.predict(va[feats].to_numpy(float))
        f1_by_k[k] = round(f1_score(va["label"], yp, average="macro", labels=classes, zero_division=0), 4)
    best_k = max(f1_by_k, key=f1_by_k.get)
    # keep a robust set: smallest k within 0.5% of the best validation F1
    thresh = f1_by_k[best_k] - 0.005
    robust_k = min(k for k, v in f1_by_k.items() if v >= thresh)
    final = ranked[:max(robust_k, 12)]   # floor of 12 so we are not brittle
    print(f"\nValidation F1 by k (first few): {dict(list(f1_by_k.items())[:8])} ...")
    print(f"best_k={best_k} (F1 {f1_by_k[best_k]}) | robust_k={robust_k} | shipping {len(final)} features")

    # ---- compare OLD-22 vs NEW on the real test, via shared_eval ----
    old = None
    old_path = os.path.join(RES, "selected_features.json")
    if os.path.exists(old_path):
        old = [f for f in json.load(open(old_path))["final_features"] if f in fv.FEATURES]

    def test_f1(feats):
        r = se.evaluate_model("XGBoost", selected_features=feats)
        return r["flow_level"]["combined"]["macro_f1_mean"], r["flow_level"]["combined"]["attack_detection_recall_mean"]

    print("\n=== OLD-22 vs NEW-selection vs ALL, on test_unseen (XGBoost, macro_f1 / attack-detect) ===")
    if old:
        f, d = test_f1(old); print(f"  OLD 22 (stale)   : F1 {f}  detect {d}")
    f, d = test_f1(final); print(f"  NEW {len(final):2d} (v3)     : F1 {f}  detect {d}")
    fa, da = test_f1([c for c in fv.FEATURES if train_all[c].nunique() > 1]); print(f"  ALL 57           : F1 {fa}  detect {da}")

    json.dump({"train_rounds": TRAIN_ROUNDS, "val_round": VAL_ROUND,
               "final_features": final, "ranked": ranked, "f1_by_k": f1_by_k,
               "best_k": best_k, "robust_k": robust_k,
               "dropped_constant": sel["dropped_constant"],
               "n_dropped_correlated": len(sel["dropped_correlated"]),
               "mi_scores": sel["mi_scores"]},
              open(os.path.join(RES, "selected_features_v3.json"), "w"), indent=1)
    json.dump({"labels_fixed_by_cleaning": n_fixed,
               "train_counts": counts, "imbalance_vs_normal": imbalance,
               "test_unseen_counts": test_counts,
               "caveats": [
                   "bruteforce has only %d test flows -> per-class recall has a wide confidence interval"
                   % test_counts.get("bruteforce", 0),
                   "normal:bruteforce imbalance is %.0f:1 in training; handled with class_weight='balanced'"
                   % imbalance.get("bruteforce", 0),
                   "feature selection and k-choice use TRAIN rounds only (validation = round %d); "
                   "test_unseen (rounds 9,10) is untouched until final evaluation" % VAL_ROUND,
               ]},
              open(os.path.join(RES, "rigor_report.json"), "w"), indent=1)
    print("\nSaved results/selected_features_v3.json and results/rigor_report.json")


if __name__ == "__main__":
    main()
