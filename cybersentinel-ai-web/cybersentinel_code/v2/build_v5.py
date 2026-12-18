"""v5 fix: retrain with REAL benign traffic added to the 'normal' class, so the model stops
flagging real HTTPS/DNS as attacks. Same 22 features as the deployed model. Saves to models_v5/.

  python build_v5.py

Inputs : data/flows/all_flows_v4.csv  (lab: attacks + toy normal)
         data/flows/real_benign_train_flows.csv   (real normal, for training)
         data/flows/real_benign_holdout_flows.csv (real normal, held-out, for honest specificity)
Outputs: models_v5/best_xgb.json + best_meta.json ; prints specificity + lab no-regression.
"""
import os, json
import numpy as np
import pandas as pd
from xgboost import XGBClassifier
import detect_core as dc
import shared_eval as se

HERE = os.path.dirname(os.path.abspath(__file__))
V4 = os.path.join(HERE, "data", "flows", "all_flows_v4.csv")
REAL_TRAIN = os.path.join(HERE, "data", "flows", "real_benign_train_flows.csv")
REAL_HOLD = os.path.join(HERE, "data", "flows", "real_benign_holdout_flows.csv")
OUT = os.path.join(HERE, "models_v5")
OVERSAMPLE = 3  # replicate real normal so real traffic is a large share of the 'normal' class
SEED = 0


def main():
    _, feat_order, _ = dc.load_model()  # the 22 features the deployed model uses

    # --- lab data (existing attacks + toy normal), de-duplicated train + unseen test ---
    tr, te, _feats, _n = se.load_split(V4)
    Xtr_old = tr[feat_order].to_numpy(float)
    ytr_old = tr["label"].to_numpy()

    # --- real benign normal (oversampled) ---
    rb = pd.read_csv(REAL_TRAIN)
    rb_os = pd.concat([rb] * OVERSAMPLE, ignore_index=True)
    Xtr_real = rb_os[feat_order].to_numpy(float)
    ytr_real = np.array(["normal"] * len(rb_os))

    Xtr = np.vstack([Xtr_old, Xtr_real])
    ytr = np.concatenate([ytr_old, ytr_real])
    classes = sorted(set(ytr))
    enc = {c: i for i, c in enumerate(classes)}

    # balanced class weights (same scheme as shared_eval)
    vc = pd.Series(ytr).value_counts()
    w = pd.Series(ytr).map(len(ytr) / (len(classes) * vc)).to_numpy()

    m = XGBClassifier(n_estimators=200, max_depth=4, learning_rate=0.1,
                      tree_method="hist", random_state=SEED, verbosity=0)
    m.fit(Xtr, np.array([enc[c] for c in ytr]), sample_weight=w)

    os.makedirs(OUT, exist_ok=True)
    m.save_model(os.path.join(OUT, "best_xgb.json"))
    json.dump({"features": feat_order, "classes": classes},
              open(os.path.join(OUT, "best_meta.json"), "w"))

    def predict(df):
        X = df[feat_order].to_numpy(np.float32)
        return np.array([classes[int(i)] for i in m.predict_proba(X).argmax(1)])

    ho = pd.read_csv(REAL_HOLD)
    spec = float((predict(ho) == "normal").mean())
    mt = se.flow_metrics(te["label"].to_numpy(), predict(te), classes)

    print(f"v5 classes: {classes}")
    print(f"train rows: lab={len(ytr_old)}  real(x{OVERSAMPLE})={len(ytr_real)}  total={len(ytr)}")
    print(f"SPECIFICITY  (real holdout, n={len(ho)}): {spec:.4f}   [bar 0.80]")
    print(f"LAB detection (test_unseen, n={len(te)}): {mt['attack_detection_recall']:.4f}   [bar 0.90]")
    print(f"LAB false-alarm (toy normal): {mt['false_alarm_rate']}")
    print(f"saved -> {OUT}")


if __name__ == "__main__":
    main()
