"""Phase 7 (fix for the 1.0 ceiling): evaluate on attack SETTINGS the model never saw.
Runs on Windows:  python eval_unseen.py
Rounds 3-6 = setting A (same run_round.sh). Round 7 (+8) = new train settings.
Round 9 (+10) = UNSEEN test settings (slow scan, FIN scan, hydra -t 2/-t 12, flood with payload/other port).
Writes results/unseen_eval.csv, results/unseen_eval.json, results/confusion_unseen.png
"""
import json, os
import numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier, IsolationForest
from sklearn.neural_network import MLPClassifier
from sklearn.tree import DecisionTreeClassifier
from sklearn.dummy import DummyClassifier
from sklearn.metrics import accuracy_score, f1_score, confusion_matrix
from xgboost import XGBClassifier
import features_v2 as fv
import train_lib as tl

HERE = os.path.dirname(os.path.abspath(__file__)); RES = os.path.join(HERE, "results")
SEED = 0
SETTING_A = [3, 4, 5, 6]
NEW_TRAIN = [r for r in [7, 8] ]
TEST = [9, 10]


def clean_labels(df):
    """All our attacks are TCP; brute force is SSH (port 22). Anything else in an attack
    window is background noise (e.g. mDNS UDP 5353) -> normal."""
    bad = (df.label != "normal") & ((df.protocol != 6) | ((df.label == "bruteforce") & (df.dst_port != 22)))
    out = df.copy(); out.loc[bad, "label"] = "normal"
    return out, int(bad.sum())


def wilson(k, n, z=1.96):
    if n == 0: return (float("nan"), float("nan"))
    p = k / n; d = 1 + z * z / n; c = p + z * z / (2 * n); r = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (round((c - r) / d, 3), round((c + r) / d, 3))


def models():
    return {
        "Dummy(majority)": DummyClassifier(strategy="most_frequent"),
        "DecisionTree(depth3)": DecisionTreeClassifier(max_depth=3, random_state=SEED, class_weight="balanced"),
        "LogisticRegression": make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, class_weight="balanced")),
        "RandomForest": RandomForestClassifier(200, class_weight="balanced", random_state=SEED, n_jobs=-1),
        "XGBoost": XGBClassifier(n_estimators=200, max_depth=4, learning_rate=0.1, tree_method="hist", verbosity=0),
        "MLP": make_pipeline(StandardScaler(), MLPClassifier((64, 32), max_iter=400, random_state=SEED)),
    }


def fit_predict(name, m, Xtr, ytr, Xte, classes):
    if name == "XGBoost":
        enc = {c: i for i, c in enumerate(classes)}
        w = pd.Series(ytr).map(len(ytr) / (len(classes) * pd.Series(ytr).value_counts())).to_numpy()
        m.fit(Xtr, np.array([enc[c] for c in ytr]), sample_weight=w)
        return np.array([classes[i] for i in m.predict(Xte)])
    m.fit(Xtr, ytr); return m.predict(Xte)


def score(yte, yp, classes):
    row = {"accuracy": round(accuracy_score(yte, yp), 4), "macro_f1": round(f1_score(yte, yp, average="macro", labels=classes, zero_division=0), 4)}
    for c in classes:
        n = int((yte == c).sum()); k = int(((yte == c) & (yp == c)).sum())
        row[f"recall_{c}"] = round(k / n, 4) if n else None
        row[f"ci95_{c}"] = wilson(k, n); row[f"n_{c}"] = n
    b = tl.binary_metrics(yte, yp)
    row["attack_recall"] = round(b["attack_recall"], 4); row["false_alarm"] = round(b["normal_false_alarm"], 4)
    return row


def run(df, train_rounds, test_rounds, feats, tag, dedup_train=True):
    tr = df[df["round"].isin(train_rounds)]; te = df[df["round"].isin(test_rounds)]
    if dedup_train:
        tr = tr.loc[~tr[feats].round(6).duplicated()]
    classes = sorted(df.label.unique())
    Xtr, ytr = tr[feats].to_numpy(float), tr.label.to_numpy()
    Xte, yte = te[feats].to_numpy(float), te.label.to_numpy()
    print(f"\n=== {tag}: train rounds {train_rounds} ({len(tr)} unique flows) -> test rounds {test_rounds} ({len(te)} flows), {len(feats)} features")
    rows, preds = [], {}
    for name, m in models().items():
        yp = fit_predict(name, m, Xtr, ytr, Xte, classes)
        r = {"experiment": tag, "model": name, **score(yte, yp, classes)}; rows.append(r); preds[name] = yp
        rec = "  ".join(f"{c[:5]} {r['recall_'+c]}" for c in classes)
        print(f"  {name:22s} acc {r['accuracy']:.4f}  macroF1 {r['macro_f1']:.4f}  falseAlarm {r['false_alarm']:.4f} | recall: {rec}")
    # Isolation Forest: trained on normal only (never sees an attack)
    sc = StandardScaler().fit(tr.loc[tr.label == "normal", feats])
    iso = IsolationForest(n_estimators=200, random_state=SEED).fit(sc.transform(tr.loc[tr.label == "normal", feats]))
    yp = np.where(iso.predict(sc.transform(te[feats])) == -1, "attack", "normal")
    b = tl.binary_metrics(np.where(yte == "normal", "normal", "attack"), yp)
    rows.append({"experiment": tag, "model": "IsolationForest(normal-only)", "attack_recall": round(b["attack_recall"], 4), "false_alarm": round(b["normal_false_alarm"], 4)})
    print(f"  {'IsolationForest':22s} attackRecall {b['attack_recall']:.4f}  falseAlarm {b['normal_false_alarm']:.4f}  (binary, never saw attacks)")
    return rows, preds, yte, classes


def leave_one_attack_out(df, train_rounds, test_rounds, feats):
    """Zero-day test: remove one attack type from training; is it still flagged as NOT normal?"""
    out = []
    print(f"\n=== Leave-one-attack-out (unknown attack): train {train_rounds} without X -> test {test_rounds}")
    for x in ["scan", "bruteforce", "synflood"]:
        tr = df[df["round"].isin(train_rounds) & (df.label != x)]; tr = tr.loc[~tr[feats].round(6).duplicated()]
        te = df[df["round"].isin(test_rounds) & (df.label == x)]
        classes = sorted(tr.label.unique())
        for name in ["RandomForest", "XGBoost"]:
            yp = fit_predict(name, models()[name], tr[feats].to_numpy(float), tr.label.to_numpy(), te[feats].to_numpy(float), classes)
            k = int((yp != "normal").sum()); n = len(te)
            out.append({"held_out": x, "model": name, "flagged_as_attack": round(k / n, 4), "ci95": wilson(k, n), "n": n,
                        "predicted_as": pd.Series(yp).value_counts().to_dict()})
            print(f"  unseen {x:10s} {name:12s} flagged {k}/{n} = {k/n:.4f}  predicted as {pd.Series(yp).value_counts().to_dict()}")
    return out


if __name__ == "__main__":
    df = tl.load_dataset()
    df, fixed = clean_labels(df)
    present = sorted(df["round"].unique())
    new_train = [r for r in NEW_TRAIN if r in present]; test = [r for r in TEST if r in present]
    print(f"rounds present {present} | labels cleaned: {fixed} flows -> normal")
    print(pd.crosstab(df["round"], df["label"]).to_string())
    f22 = tl.get_features(); f_all = [f for f in fv.FEATURES if df[f].nunique() > 1]

    allrows = []
    r, _, _, _ = run(df, [3, 4, 5], [6], f22, "E0 old protocol (ceiling)"); allrows += r
    r, _, _, _ = run(df, SETTING_A, test, f22, "E1 setting A only -> unseen"); allrows += r
    r, preds, yte, classes = run(df, SETTING_A + new_train, test, f22, "E2 A+new settings -> unseen (22 feat)"); allrows += r
    r, _, _, _ = run(df, SETTING_A + new_train, test, f_all, f"E3 A+new settings -> unseen ({len(f_all)} feat)"); allrows += r
    loao = leave_one_attack_out(df, SETTING_A + new_train, test, f22)

    pd.DataFrame(allrows).to_csv(os.path.join(RES, "unseen_eval.csv"), index=False)
    json.dump({"rounds_present": [int(x) for x in present], "labels_cleaned": fixed, "results": allrows,
               "leave_one_attack_out": loao}, open(os.path.join(RES, "unseen_eval.json"), "w"), indent=1, default=str)
    cm = confusion_matrix(yte, preds["XGBoost"], labels=classes)
    fig, ax = plt.subplots(figsize=(5, 4)); ax.imshow(cm, cmap="Blues")
    ax.set_xticks(range(len(classes)), classes, rotation=30); ax.set_yticks(range(len(classes)), classes)
    for i in range(len(classes)):
        for j in range(len(classes)): ax.text(j, i, cm[i, j], ha="center", va="center")
    ax.set_xlabel("predicted"); ax.set_ylabel("true"); ax.set_title(f"XGBoost, unseen test rounds {test}")
    fig.tight_layout(); fig.savefig(os.path.join(RES, "confusion_unseen.png"), dpi=150)
    print("\nsaved results/unseen_eval.csv, unseen_eval.json, confusion_unseen.png")
