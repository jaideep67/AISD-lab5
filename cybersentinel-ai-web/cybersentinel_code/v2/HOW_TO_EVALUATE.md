# Shared evaluation — read before reporting any result (Team 10)

All four groups (G2/G3/G4/G5) must report numbers from the **same** data, split and metrics,
or the comparison is meaningless. Use `shared_eval.py`.

## The rules (enforced by the script)
- **Dataset:** `data/flows/all_flows_v3.csv` (36,249 flows, 8 rounds, 5 columns of metadata + 66 features).
- **Train** on `split == "train"` with duplicate rows removed.
- **Test** on `split == "test_unseen"` — attack *settings* the model never saw (rounds 9 and 10).
- **Target** = `label`. Never feed IPs, ports, timestamps, `round`, `setting` or `split` to a model.
- Report **round 9 and round 10 separately and combined** (each round is one unseen setting).
- Report over **5 seeds** (mean ± std), with per-class recall + 95% confidence intervals.

## Run the built-in baselines
```
python shared_eval.py
```
Outputs `results/shared_eval.json` and a summary table.

## Plug in YOUR model (G2 LSTM / G3 stacking / G5 SHAP ...)
```python
from shared_eval import evaluate_model

def my_predict(Xtr, ytr, Xte, classes, seed):
    # train your model on (Xtr, ytr), return predicted labels for Xte
    ...
    return y_pred

res = evaluate_model("G2-LSTM-Attention", predict_fn=my_predict)
print(res["flow_level"]["combined"])     # macro-F1, attack-detection recall, false-alarm rate
print(res["incident_level"]["round10"])  # per-attacker-IP detection
```

## Two numbers that matter (don't confuse them)
- **macro_f1** = did we name the *exact* attack type. The closed-port flood (round 10) looks
  identical to a scan per flow, so this is ~0.72 for every supervised model. That is the honest weakness.
- **attack_detection_recall** = did we raise *any* alarm (attack vs normal). This is **~99.7%**
  with <0.15% false alarms — the real NIDS headline, because a flood called "scan" is still caught.
