# COMPONENT_STRINGS.md — Project Baseline Snapshot

> **Purpose:** frozen "before" picture of CyberSentinel AI, taken **immediately before the v5
> specificity fix.** Every number here is measured, not estimated. This is the **improvement
> baseline** — the v5 work is judged by whether it moves these numbers, without breaking the others.
>
> **Snapshot date:** 11 December 2026 · **Team 10** · Prathamesh K Eedigi (01fe24bci006)
> **Dataset of record:** `all_flows_v4.csv` · **Model of record:** v4 XGBoost (4-class, `models/best_xgb.json`)

---

## 1. Component status (the "strings")

| Component | State | Baseline metric | v5 target |
|---|---|---|---|
| Data collection (attacks) | DONE — reasonable | 1 attacker IP, circular labels | unchanged (known limit) |
| Data collection (**normal**) | **DEFECTIVE** | 99% ports 80/22, scripted | add real HTTPS/DNS/QUIC |
| Dataset (`all_flows_v4.csv`) | DONE | 37,388 flows, 7 classes | → v5 with `real_benign` |
| Feature extraction (NFStream, 66 feat) | DONE — works | 66 features/flow | unchanged |
| Model (XGBoost) | DONE — sound | detection 98.6% (lab) | unchanged algorithm |
| Hybrid behaviour rules | DONE | lab combined F1 0.95 | unchanged |
| **Lab evaluation** | DONE but **self-referential** | FA 0.05%, macro-F1 0.80 | keep ≥ bar (no regression) |
| **Real-traffic evaluation** | **DEFECTIVE** | **specificity ~19%** | **≥ 80%** |
| Live detector (`detect_v2.py`) | WORKS live | 7 ms/flow, ~140 flows/s | + log every flow's features |
| React dashboard | NOT BUILT | — | out of scope for v5 |

---

## 2. Baseline numbers (the bar to beat)

### Class balance — `all_flows_v4.csv` (37,388 flows)
| Class | Flows | Share |
|---|---|---|
| normal | 21,678 | 58.0% |
| synflood | 9,369 | 25.1% |
| scan | 5,415 | 14.5% |
| bruteforce | 398 | 1.1% |
| slowloris | 300 | 0.8% |
| udpflood | 192 | 0.5% |
| webattack | 36 | 0.1% |

### Lab test split (held-out rounds) — looks excellent
| Metric | Value |
|---|---|
| Attack detection rate | 98.6% |
| False-alarm rate | 0.05% |
| Macro-F1 (XGBoost) | 0.80 |
| Macro-F1 (hybrid rules + ML) | 0.95 |

### Real internet traffic — the defect (reproduced twice)
| Run | Flows | Alerts (FP) | Specificity | False-alarm | Latency |
|---|---|---|---|---|---|
| Session 9 (hostel) | 7,022 | 5,528 | 21.3% | 78.7% | 4.19 ms/flow |
| In-class demo | 2,339 | 1,900 | 18.8% | 81.2% | 7.02 ms/flow |

**False-alarm concentration (Session 9):** by type — scan 65%, synflood 25%, bruteforce 9%;
by port — **443/HTTPS 60%, 53/DNS 25%** (exactly the traffic absent from training normal).

---

## 3. Root cause (confirmed by two RCA passes)

1. **Strawman normal class** — training normal was 99% ports 80/22; model never saw real
   HTTPS/DNS/QUIC → maps them to the nearest known pattern (an attack).
2. **Blind validation** — train & test shared the same unreal normal, so lab metrics could never
   reveal the gap; it only appeared on real traffic.

Ruled out with evidence: NOT too few classes · NOT too little data (50 rows → 99.8%) · NOT the
algorithm/code (same code: 0.05% FP lab vs 81% real).

---

## 4. Known defects carried into v5 work

- `HONEST_REPORT.md` still claims the replay demo "runs on Windows without VMs" — **false** (no NFStream on Windows).
- Some attack recalls (udpflood/synflood-r12) were **memorised near-duplicates**, not generalisation.
- Tiny classes (webattack 36, udpflood 192, slowloris 300) → fragile metrics.
- Round-12 scan produced 0 flows (`nmap -sF` needs root).

---

## 5. Definition of improvement (v5 acceptance — all must hold together)

1. **Specificity ≥ 0.80** on a held-out real-traffic capture (from ~19%).
2. **Lab attack detection ≥ 0.90** — no regression (did NOT fix specificity by going blind).
3. **No-leakage test passes** — held-out capture is a separate run from training.
4. Honest caveat recorded: fixes specificity only; attack-side realism (one IP, lab-generated)
   remains a known limitation — real-attack sensitivity still unproven.

---

## 6. v5 OUTCOME — ACHIEVED (11 December 2026)

Fix shipped: retrained on **real benign traffic** (added to the `normal` class, oversampled ×3) +
**re-grounded hybrid rule thresholds** on real normal (`scan` ports 10→50, flood half-open 20→60).
Both changes were needed — see the OHIVF note below. All driven test-first; **44 tests pass**.

| Metric | Baseline (v4) | **Achieved (v5 hybrid)** | Bar | Status |
|---|---|---|---|---|
| Specificity (held-out real traffic, n=2,300) | ~0.19 | **0.9717** | ≥0.80 | ✅ |
| Lab attack-detection (test_unseen) | 0.986 | **0.9656** | ≥0.90 | ✅ (no regression) |
| Lab round-10 slow synflood | 0.905 | **0.951** | — | recovered |
| Lab false-alarm (toy normal) | 0.0005 | **0.0011** | — | still tiny |

**OHIVF finding:** adding real normal alone fixed specificity (0.97) but dropped lab detection to
0.78 — isolated entirely to round-10 slow synflood, which overlaps real normal in the 22 features.
The hybrid rules recover it, BUT the old rule thresholds were *themselves* grounded in strawman
normal (assumed 0 half-open) and false-alarmed on real browsing. Re-grounding them on real normal
closed both gaps. **Lesson, proven twice: every "normal" assumption (ML's and the rules') had been
calibrated on toy traffic; the fix was to re-calibrate both against reality.**

**Artifacts:** `models_v5/` (promoted to `models/`; v4 saved in `models_v4_backup/`), `build_v5.py`,
`data/flows/real_benign_{train,holdout}_flows.csv`, `detect_core.FlowLogger` + `rule_label`,
hybrid wired into `detect_v2.py`, `tests/test_v5_acceptance.py` + `tests/test_flowlog.py`.

**Caveats unchanged:** one held-out capture, same day, one machine; attack-side realism (one IP,
lab-generated) and real-attack sensitivity remain unproven.
