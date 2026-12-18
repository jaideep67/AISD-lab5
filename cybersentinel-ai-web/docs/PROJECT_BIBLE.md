# CyberSentinel AI — PROJECT BIBLE

**The single complete-context handover for the website build.**
Team 10 · AI-Assisted Software Development · Owner: Prathamesh K Eedigi (SRN 01fe24bci006)
Written: 17 Dec 2026 · Repo: `github.com/prathameshkeedigi/Network_Intrusion_AISD`

---

## 0. READ THIS FIRST — instructions for the builder (and for Antigravity)

> **You (the teammate / the Antigravity agent) are inheriting a project you did not build.**
> This document exists so you have the ENTIRE context — the wins, the failures, and *why* every
> design choice was made — and so you **make no silent decisions**.

Rules for this handover:

1. **Read this whole file before writing a single line of the website.** The project's value is not
   the code; it is a *story of diagnosing and fixing two fake results*. If you present numbers without
   understanding that story, you will state something false and it will be caught.
2. **Do not invent or round up numbers.** Every number you show in the UI must come from a file named
   in §6–§8 of this document. If a number is not in a result file, it does not get shown.
3. **When a decision is ambiguous, STOP and ask Prathamesh.** §13 lists the decisions that are *his*,
   not yours. Pick nothing from that list on your own.
4. **The one hard technical constraint:** the live packet *capture* (NFStream) runs ONLY inside the
   Linux Mint VM, which only Prathamesh has. **You build and test 100% of the website without a VM**
   using the recorded data in the repo + a simulated live feed (see §10–§11). The VM is only touched
   at the final live demo, on Prathamesh's machine.
5. **Honesty is the product.** This project's grade comes from being brutally honest about its limits
   (§9). Do not hide them in the UI — *feature* them.

---

## 1. What this project IS (and is NOT)

**IS:** a working, live, parallel **Network Intrusion Detection System (IDS) demonstration** in a
controlled 3-host VirtualBox lab. It captures real packets off a private network, turns them into
"flows" in real time, and raises alerts naming the **attacker IP, attack type, timing, and confidence**
— using a **behaviour-rule (threshold) engine + a machine-learning model (XGBoost) + a measured
comparison of the two (a "hybrid")**. It is evaluated honestly, on attack settings the model never
trained on, and on **real internet traffic**.

**IS NOT:** a production or research-grade NIDS. It is not trained/tested on real enterprise traffic;
its "normal" is mostly scripted; all attacks come from a single lab IP. **No number here should be read
as "this works on real networks."** §9 is the full limits list — and it is the most important section.

---

## 2. The cast — hosts, roles, IPs

Private VirtualBox internal network `labnet` (exists only inside Prathamesh's laptop; **no attacks ever
touch the hostel/college/real network** — IT Act 2000 §43/§66):

| IP | Role | Tools |
|----|------|-------|
| `10.10.10.1` | **Attacker** | nmap, hydra, hping3, slowhttptest, gobuster, ab/curl |
| `10.10.10.2` | **Victim** (Linux Mint; SSH + Apache) — **the detector runs here** | NFStream detector |
| `10.10.10.3` | **Innocent user** (scripted benign browsing, SSH, wrong-password logins, downloads) | curl, ab, ssh |

- Interface inside the VM: **`enp0s8`** = labnet (attacks); **`enp0s3`** = NAT/internet (real traffic).
- **Login is always lowercase `prathamesh`** in both VMs (capital `Prathamesh` fails).
- Labelling rule: a flow is an attack **only if** it comes from `10.10.10.1` inside a logged attack
  time window (±5 s); everything else is normal. (This is also the project's biggest weakness — see §9.)

---

## 3. THE EVOLUTION — the full story (this is what you present)

This is the spine of the presentation. Five versions, two major crises, two fixes.

### v1 — "100% accuracy" (the trap)
Early pipeline scored **1.0** accuracy and macro-F1. Three *other* teams' models (LSTM-Attention,
stacking/voting, 2-stage XGBoost+SHAP) also hit 1.0. **A 100% result is a red flag, not a trophy.**

### The diagnosis (the core intellectual work)
Prathamesh refused to trust the 1.0 and tested it **stage by stage** (~20 checks). The decisive ones:

| Check | Result | Meaning |
|-------|--------|---------|
| Train on **shuffled labels** | 38% (= chance) | No code bug/leak — the 1.0 was "real", just measuring an easy question |
| **3-question decision tree** | 99.9% | The task is trivially separable |
| Train on only **50 flows** | 99.8% | More data does NOT help (killed the "need more rows" hypothesis) |
| **1-nearest-neighbour** (pure lookup) | 100% | Every test flow had a near-copy in training |
| Can a model tell the test round from train rounds? | AUC **0.62** (0.5 = identical) | The test was NOT new behaviour |

**Root cause:** every recording round used the *same* attack commands, so the test round was a near-copy
of training. The dataset wasn't *broken* — it was **incomplete** (one fixed setting per attack, only easy
normal traffic). SMOTE/noise can't fix that; only new, *varied* captures can.

### v2 / v3 — the honest fix: test on unseen settings
Re-recorded attacks with **varied settings** (different scan types, rates, ports, thread counts) and
**tested on settings never seen in training** (rounds 9, 10, 12). The fake ceiling broke and models
finally *differed*. This is when the numbers became trustworthy.

### The TWO twin failures → the behaviour-rule hybrid (the key engineering)
Two independent failures turned out to have the **same root cause**:
1. A **SYN flood on a *closed* port** is byte-identical to a **scan probe** in a single flow
   (2 packets, ~114 bytes, SYN→RST). ML calls the flood "scan". (Detection still fires — it's an
   attack either way — but the *type* is wrong.)
2. An **unknown brute force** was caught only ~1/69 times, because one failed SSH login looks exactly
   like the innocent user mistyping a password.

**The insight:** in both cases the distinguishing information **does not exist inside one flow** — only
*across a source's flows over time* (distinct ports / failed logins per 10 s). This is exactly how real
IDS (Snort/Suricata rate rules, Zeek scan scripts) work. So we added a **behaviour-window layer**:
per-source counts over a 10-second window, and **threshold rules that override the ML when they fire**.
Result = the **hybrid** (§5). On the hardest unseen round, SYN-flood type recall went **0.00 → 0.95**.

### v4 — 7 classes (breadth), with an honest memorization caveat
Added 3 new attack families → **7 classes** (normal, scan, synflood, bruteforce, slowloris, udpflood,
webattack). **Honest caveat Prathamesh caught himself:** udpflood/synflood "perfect" recall on the
unseen round was **memorization** — a 1-nearest-neighbour check showed near-twin flows in training
(varying port/rate didn't change the *shape* features the model uses). This is stated openly; it is not
hidden. slowloris (0.80) and webattack (0.69–0.73) are the genuinely-earned, honestly-weak classes.

### v5 — the second crisis: 21% specificity on REAL traffic → fixed to 97%
First-ever test on **real internet traffic** (browsing via NAT `enp0s3`): the detector cried wolf on
**79% of normal traffic** (specificity **~19–21%**). Cause: `normal` was trained on toy 2-port traffic
(99% ports 80/22), so real **HTTPS(443) / DNS(53) / QUIC** were out-of-distribution and got flagged as
"scan"/"synflood". **Fix (TDD, test-first):** retrained with **real captured benign traffic** in the
`normal` class, and **re-grounded the rule thresholds** on that real normal. Result: specificity
**0.19 → 0.97**, with the lab attack-detection holding at **0.966** (a deliberate, documented trade:
re-grounding thresholds cost a little lab detection to win real-world specificity).

**Model of record is now v5** (`cybersentinel_code/v2/models/`; v4 archived in `models_v4_backup/`).

> Root-cause method used (name-drop in the report): Fishbone/Ishikawa + Pareto + 5-Whys, then an
> OHIVF loop (Observe → Hypothesize → Isolate → Verify → Fix). Primary cause bones were
> **Data / Method / Measurement**, NOT Tools or ML (NFStream + XGBoost were fine).

---

## 4. Current architecture (verified against the code)

**Live + parallel detector** = [`cybersentinel_code/v2/detect_v2.py`](../cybersentinel_code/v2/detect_v2.py)
(the nfstream-free brain is [`detect_core.py`](../cybersentinel_code/v2/detect_core.py)):

```
[capture: NFStream, C engine] --flow_q--> [predict worker: features + model + rules] --alert_q--> [log worker: print + CSV]
```

- Three stages run as **parallel threads** connected by queues, so a slow disk write never delays a
  prediction. (This "parallel" design is a selling point — mention it.)
- NFStream groups packets into flows: **5 s idle / 30 s active timeout**, and a flow also ends early on
  **RST/FIN** (custom plugin [`plugins.py`](../cybersentinel_code/v2/plugins.py) `EndOnRstFin`).
- Each flow → **66 features** (§5) computed by [`features_v2.py`](../cybersentinel_code/v2/features_v2.py).
- **Hybrid decision** (in `predict_worker`): run XGBoost → get a label; then `rule_label(row)` — if a
  behaviour rule fires, **it overrides the ML label**. Measured **~60 ms per flow** inside the VM.
- Outputs (written to `cybersentinel_code/v2/results/`, and these are the website's data source):
  - prints `[ALERT] …` lines to **stdout** (the terminal view),
  - `alerts.csv` (one row per alert),
  - `incidents.csv` (one row per attacker IP, on stop),
  - optional `flows_log.csv` (every flow's full feature row — the v5 capture mode).
- **Replay mode:** `detect_core.replay(df)` runs the exact same predict→alert→incident path over a flow
  **table (CSV)** — **no NFStream, runs on Windows.** This is how the website works without a VM.

---

## 5. The model: features, classes, thresholds

**7 classes** (`models/best_meta.json`): `bruteforce, normal, scan, slowloris, synflood, udpflood, webattack`.

**Model:** XGBoost, **22 selected features** (of 66 engineered). The 22, in model order:
```
dst2src_max_ps, src2dst_bytes, bidirectional_bytes, bidirectional_min_ps, dst2src_min_ps,
src2dst_min_ps, bytes_per_s, src2dst_duration_ms, packets_per_s, src2dst_max_piat_ms,
win_dst_ports_10s, src2dst_rst_packets, bidirectional_syn_packets, src2dst_min_piat_ms,
win_half_open_10s, dst2src_mean_piat_ms, bidirectional_fin_packets, dst2src_min_piat_ms,
bidirectional_min_piat_ms, src2dst_syn_packets, protocol, win_dst_ips_10s
```
> Note the `win_*` **behaviour-window** features — these are the cross-flow features from §3 that fix
> the twin failures. **IPs, ports, MACs and timestamps are NEVER features** (they'd leak the answer);
> they live in the "envelope" and are only used for the alert text.

**Behaviour-rule thresholds** (in `detect_core.py`, re-grounded on real traffic in v5):
```python
SCAN_MIN_PORTS   = 50   # >= 50 distinct dst ports in 10s  -> scan
FLOOD_MIN_HALFOPEN = 60 # >= 60 half-open conns in 10s ...
FLOOD_MAX_PORTS  = 3    # ... AND <= 3 dst ports           -> synflood
```
These are grounded in data: real normal browsing reaches ≤45 ports / ≤61 half-open per 10 s; lab scans
hit ~50+ ports; lab SYN floods hit ~168 half-open. (v4's old thresholds were 10/20 — they false-alarmed
on real browsing, which is *why* v5 re-grounded them.)

---

## 6. The dataset — every CSV and what it holds

All under `cybersentinel_code/v2/data/flows/` (62 MB, all committed & pushed):

| File | What it is | Use in website |
|------|-----------|----------------|
| **`all_flows_v4.csv`** | **The master dataset.** 37,388 flows × 78 cols, 10 rounds, 7 classes. Columns `split` (train / test_unseen), `setting`, `label`, `label_original`, `is_duplicate` + 66 features + envelope. | **Simulation/replay page** — primary attack data |
| `real_benign_train_flows.csv` | 4,972 real internet-browsing flows (captured on `enp0s3`), all `normal`. Used to retrain v5. | Specificity demo source |
| `real_benign_holdout_flows.csv` | 2,300 real benign flows from a **separate** capture (the honest OOD test set). | **Specificity demo** — "no false alarms on real traffic" |
| `all_flows_v3.csv` | Previous 3-attack-family dataset (36,249 rows). | History/reference only |
| `all_flows_clean.csv`, `all_flows.csv` | v1/v2 era (the "fake 100%" data). | **Show as the trap**, do NOT present as a result |
| `round3.csv … round10.csv` | Individual raw rounds. | Reference |
| `data/pcaps/round11_flows.csv`, `round12_flows.csv` | v4 new-class rounds. | Reference |

**Class balance (v4 train, de-duplicated):** normal 15,419 · synflood 3,067 · scan 2,850 · bruteforce 294
· slowloris 150 · udpflood 50 · webattack 10. (webattack & bruteforce are tiny → wide error bars.)

`data/labnet.pcap` (repo root `data/`) = a small 237-packet labnet capture for Wireshark demos.

---

## 7. The models — what's in the repo

| Path | What |
|------|------|
| `cybersentinel_code/v2/models/` | **Model of record (v5).** `best_xgb.json` (XGBoost, 22 features, 7 classes) + `best_meta.json` (feature order + class list). This is what `detect_core.load_model()` loads. |
| `cybersentinel_code/v2/models_v5/` | Same as above (the v5 source before promotion). |
| `cybersentinel_code/v2/models_v4_backup/` | The pre-specificity-fix v4 model (kept for comparison). |

Load it anywhere (Windows included):
```python
import detect_core as dc
model, feat_order, classes = dc.load_model()   # reads models/best_*.json
```

---

## 8. The results files — the HONEST numbers (and one trap)

All under `cybersentinel_code/v2/results/`.

### ⚠️ THE TRAP — do NOT present this as a result
`results/model_comparison.csv` shows **every model at accuracy/macro-F1 = 1.0**. **This is the fake
ceiling from the easy (leaked) test — it is the thing we DIAGNOSED, not a result.** Show it only on the
"here was the trap" slide, labelled as such.

### The honest headline numbers
**`results/rules_vs_ml.csv`** — rules vs ML vs hybrid, on unseen settings (combined rounds 9/10/12):

| Approach | type macro-F1 | attack detection | false-alarm | closed-port flood | brute force |
|----------|--------------|------------------|-------------|-------------------|-------------|
| Rules only | 0.412 | 0.802 | 0.0002 | ✅ (zero training) | ❌ |
| ML only (XGBoost) | 0.797 | 0.941 | 0.0008 | ❌ (calls it "scan") | ✅ |
| **Hybrid (rules override ML)** | **0.948** | **0.989** | **0.001** | ✅ | ✅ |

**`results/shared_eval.json`** — the rigorous harness: 5 random seeds, per-class **Wilson 95% confidence
intervals**, per-round + combined, plus **per-attacker incident detection** and **binary attack-vs-normal
detection**. This is the file to quote for per-class recall + error bars.

**v5 real-traffic result** (from `docs/HONEST_REPORT.md` §v5 and `docs/COMPONENT_STRINGS.md` §6):

| Metric | v4 | **v5 (shipped)** |
|--------|----|------------------|
| Specificity on held-out **real** traffic | ~0.19 | **0.97** |
| Lab attack-detection (unseen, no regression) | 0.986 | **0.966** |
| Lab false-alarm (toy normal) | 0.0005 | 0.0011 |

Other result files: `unseen_eval.csv/.json` (the E0–E3 experiments showing the ceiling breaking),
`confusion_unseen.png`, `confusion_best.png`, `eda/*.png` (class counts, correlation, mutual-info, F1-vs-k),
`rigor_report.json`, `selected_features.json` / `selected_features_v3.json`, `unknown_attack_test.json`.

---

## 9. THE HONEST LIMITS — feature these, don't hide them

Measured directly from `all_flows_v4.csv` (not estimated):

1. **3 hosts, not 3 subnets — three.** A real network has 10³–10⁶. "Which host is malicious" — the real
   problem — doesn't exist here.
2. **100% of attack flows come from ONE IP** (`10.10.10.1`). The model can learn "traffic from .1 near an
   attack time" instead of what an attack looks like.
3. **Labels encode the answer** (source-IP + time window). `label` differs from the auto `label_original`
   in only 4 of 37,388 rows → circular. This is why every team got 1.0.
4. **Normal is ~2 ports** (99% port 80/22) + a sprinkle of 443/53; scripted, not human.
5. **Protocol near-monoculture:** 99.3% TCP (v4 added a real UDP attack, so no longer *useless*, but TCP
   dominates ~155:1).
6. **Tiny rare classes:** webattack = 36 flows total, bruteforce = 103 in test → wide confidence intervals.
7. **THE BIG ONE — real-*attack* sensitivity is UNPROVEN.** v5 fixed specificity on *real normal* traffic,
   but all attacks are still one-IP and lab-generated. We have never tested the detector against a *real*
   attack. **Say this out loud in the demo.** Specificity (real) = 0.97 is earned; sensitivity on real
   attacks = we don't know.
8. Verified on ONE held-out capture (same day, one machine); no cross-network validation.

**Bottom line for the slide:** *"Real on this data; not a claim about real networks. The contribution is
the honest methodology — diagnosing two fake results and fixing them — not the headline percentage."*

---

## 10. THE ALERT CONTRACT (the integration interface — build the website against THIS)

Every alert — whether from the live VM or from replay — is the **same JSON object** (from
`detect_core.make_alert`). **Lock this schema; both the live feed and the replay feed emit it, so your UI
never changes between modes:**

```json
{
  "time": "14:03:21",          // HH:MM:SS
  "attacker_ip": "10.10.10.1",
  "victim_ip": "10.10.10.2",
  "dst_port": 22,
  "label": "scan",             // one of the 7 classes (never 'normal' — normals aren't alerts)
  "confidence": 0.983,         // 0..1
  "predict_ms": 0.67,          // model inference time for this flow
  "delay_s": 1.2               // detection delay = now - flow end (live only; 0 in replay)
}
```

`incidents.csv` rows (per attacker IP): `attacker_ip, first_seen, last_seen, attacks (comma list),
flows, distinct_ports, victims`.

Terminal line format (for the "terminal view" panel): `detect_core.alert_text(a)` →
`14:03:21  [ALERT] SCAN       from 10.10.10.1 -> 10.10.10.2:22  | conf 0.983 | predict 0.67ms | delay 1.2s`

---

## 11. WEBSITE SCOPE (the build spec)

**Goal:** a React website that shows intrusion detection **live** (packets Prathamesh sends from the VM)
**and** in **simulation** (recorded flows replayed on any laptop), reflecting alerts **in a terminal-style
panel AND in a visual interface**, with **both sensitivity (attack) and specificity (real-normal) demos**,
plus an **agentic AI layer** (§12).

### Architecture
```
                        ┌─────────────────────────────────────────────┐
   LIVE (demo day, on   │  Mint VM: detect_v2.py (NFStream + hybrid)    │
   Prathamesh's laptop) │    stdout ──► terminal                        │
                        │    alerts  ──► stream out (see "bridge")      │
                        └───────────────┬─────────────────────────────┘
                                        │  SSH tunnel (port-forward)
                                        ▼
   ┌───────────────────────────────────────────────────────────────────┐
   │  BRIDGE SERVER (FastAPI/Flask, runs on the laptop showing the UI)   │
   │   • LIVE source:   reads the VM's alert stream over the tunnel      │
   │   • REPLAY source: detect_core.replay(df) over a CSV (NO VM)        │
   │   • emits the §10 alert JSON over WebSocket (or SSE) to the browser │
   └───────────────────────────────────┬───────────────────────────────┘
                                        ▼  WebSocket
   ┌───────────────────────────────────────────────────────────────────┐
   │  REACT UI                                                           │
   │   Page 1 LIVE      — alerts stream in as packets arrive             │
   │   Page 2 SIMULATION— replay a recorded CSV at chosen speed          │
   │   Page 3 DATASET/MODEL — the honest story + numbers from §8         │
   │   Page 4 AGENTIC TRIAGE — §12                                       │
   │   + a TERMINAL panel (mirrors alert_text lines) on Live & Sim       │
   └───────────────────────────────────────────────────────────────────┘
```

### The pages (minimum)
1. **Live** — connects to the bridge's live source. Shows: streaming alert cards (type, attacker→victim:port,
   confidence, delay), a running incident table (per attacker IP), a live counter (flows seen / alerts),
   AND a **terminal panel** echoing `alert_text` lines. Two live sub-scenarios Prathamesh will drive:
   - **(a) Lab attack** (`enp0s8`): attacker VM runs scan/flood/brute force → alerts fire (**sensitivity**).
   - **(b) Real internet** (`enp0s3`): normal browsing → **few/no alerts** (**specificity** = the v5 win).
2. **Simulation / Replay** — **works on any laptop, no VM.** Pick a CSV (`all_flows_v4.csv` for attacks,
   `real_benign_holdout_flows.csv` for specificity), a speed, press play → same alert stream + terminal,
   driven by `detect_core.replay()`. This is the safety net if the VM dies, and the main dev target.
3. **Dataset / Model** — the honest story (§3), the numbers (§8), the limits (§9), confusion matrices
   (`results/*.png`), class balance. This page is where the *grade* lives — it proves the methodology.
4. **Agentic triage** — §12.

### How to build & test the LIVE page WITHOUT a VM (critical)
The bridge's **live** and **replay** sources emit the identical §10 JSON. During development, run a
**"fake-live" feed**: replay a CSV but **pace it in real time** (sleep by the gap between
`bidirectional_last_seen_ms` values, or a fixed cadence). The UI cannot tell it from a real VM stream.
On demo day, swap the bridge's source to the SSH tunnel — **UI unchanged.**

### Backend bridge — recommended approach
- **FastAPI** + `websockets` (or SSE). One endpoint `/ws/alerts`.
- **Replay source:** load CSV with pandas → `detect_core.replay(df)` → stream alerts (optionally paced).
  `detect_core` and `features_v2` are **pure Python, no NFStream — they import and run on Windows.**
  (Dependencies: `xgboost`, `numpy`, `pandas`, `scikit-learn`.)
- **Live source (demo day):** on the VM, run `detect_v2.py enp0s8` and ship each new `alerts.csv` row (or
  pipe stdout) over the SSH tunnel to the bridge. Tunnel command pattern (Prathamesh's machine):
  `ssh -p 2222 prathamesh@127.0.0.1` (Mint). Simplest robust hook: have the bridge **tail the VM's
  `results/alerts.csv`** over the SSH-mounted/forwarded path, or have a tiny sender on the VM POST each
  alert row to the bridge. (Decide the exact transport with Prathamesh — §13.)

### Tech stack (recommended defaults — confirm with Prathamesh, §13)
React (Vite) + Tailwind for the UI; FastAPI for the bridge; WebSocket for transport; Recharts for the
charts. Keep it runnable with `npm run dev` + `uvicorn bridge:app`.

---

## 12. AGENTIC AI LAYER (required for tomorrow — per HoD directive)

Maps to the HoD's 4 action items: (1) identify automation, (2) implement agentic workflow, (3) safety &
human-in-the-loop, (4) document architecture.

**Automation opportunity chosen:** *alert triage & response* — today a human would read each alert,
look up the attacker's recent behaviour, judge severity, and decide a response. That is a multi-step,
repetitive reasoning task → an agent.

**The agent (tool-calling loop, framework = LangGraph OR a custom tool loop — confirm §13):**
```
On each alert (or incident):
  [Triage Agent]
    ├─ tool: get_incident(attacker_ip)      -> flows, distinct ports, victims, timespan (from IncidentTracker)
    ├─ tool: query_flows(filter)            -> pull matching rows from the flow log / dataset
    ├─ tool: explain_flow(flow_id)          -> top features that drove the ML (feature values vs class norms)
    ├─ reason: severity (low/med/high) + plain-English "why this fired" + recommended action
    └─ OUTPUT -> UI card
  [HUMAN-IN-THE-LOOP]  -> Prathamesh clicks [Approve] / [Dismiss]   (NOTHING auto-executes)
  [on Approve] -> tool: log_action(...)  (write to an actions log; optionally a mock block-rule)
```

**Guardrails (action item 3 — state these explicitly in the report):**
- **No destructive/real actions.** The agent never touches a firewall/host. "Response" = a *recommendation*
  + a logged, mock block-rule. This is a lab.
- **Human-in-the-loop is mandatory** — every recommended action requires an explicit Approve click.
- **Grounded only in real data** — the agent's tools read the project's own flow/incident data; it may not
  invent IPs, ports, or numbers. If a tool returns nothing, the agent says "insufficient data", not a guess.
- **Validation:** the agent's severity must be consistent with the rule/ML label (e.g. it cannot call a
  confirmed flood "low"); add a simple check.
- **No PII / no external calls with private data** (Prathamesh's email, repo, etc. never leave the machine).

**LLM:** Anthropic Claude or OpenAI via the teammate's own API key, read from an env var. **No-key
fallback:** a deterministic rule-based "triage" (severity from label + incident size) so the page still
demos if the key is missing. Build the fallback first; the LLM is an enhancement on top.

---

## 13. OPEN DECISIONS — these are Prathamesh's, NOT yours (do not pick silently)

1. **Live transport:** how the VM's alerts reach the bridge — tail `alerts.csv` over SSH, vs a tiny
   POST-sender on the VM, vs pipe stdout. (Recommended: POST-sender — simplest & most robust.)
2. **Agentic framework:** LangGraph vs custom tool-calling loop. (Recommended: custom loop — fewer moving
   parts for a 1-day build; LangGraph if the report needs a named framework.)
3. **LLM provider + key** (Anthropic vs OpenAI vs local). Who supplies the key.
4. **UI stack** confirmation (React+Vite+Tailwind) — or match whatever Antigravity scaffolds best.
5. **Does the live demo include BOTH enp0s8 (attack) and enp0s3 (internet) in the same run,** or two
   separate runs? (Affects the Live page's mode switch.)
6. **What exactly must be on screen for the grade** — is the Dataset/Model honest-story page required, or
   is the live demo enough? (Strong recommendation: keep the honest-story page — it's where the marks are.)

**Antigravity: if any of these is unresolved when you reach it, stop and ask. Do not choose.**

---

## 14. How to reproduce every number (all run on Windows, no VM)

```
cd cybersentinel_code/v2
python shared_eval.py     data/flows/all_flows_v4.csv   # detection, macro-F1, per-class CI, incidents (5 seeds)
python behaviour_rules.py data/flows/all_flows_v4.csv   # rules vs ML vs hybrid -> results/rules_vs_ml.csv
python reselect_v3.py                                   # feature re-selection + imbalance -> results/rigor_report.json
pytest tests/                                           # 43 tests incl. the v5 acceptance gates
```
**VM-only** (Prathamesh): `detect_v2.py enp0s8` (live attack), `detect_v2.py enp0s3 normal out.csv`
(real-traffic capture). These import NFStream and do **not** run on Windows.

Dependencies for the Windows side: `pip install xgboost numpy pandas scikit-learn` (+ `fastapi uvicorn
websockets` for the bridge). The VM side needs `nfstream` (already installed in `~/nids-env`).

---

## 15. The demo narrative (suggested order — the story sells it)
1. **The trap:** "Our first result was 100%. So were three other teams'." (show `model_comparison.csv`)
2. **The diagnosis:** the stage-by-stage table (§3) — shuffled labels, 50-row test, 1-NN, round-classifier.
3. **The fix:** test on unseen settings; the two twin failures; the **behaviour-rule hybrid** (0.00→0.95).
4. **Breadth:** 7 classes (with the honest memorization caveat).
5. **The second crisis:** 21% specificity on real traffic → real-normal retrain + re-grounded thresholds
   → **97%** (the v5 story — TDD, root-cause analysis).
6. **LIVE:** attack from the VM → alerts fire (sensitivity); browse the internet → silence (specificity).
7. **AGENTIC:** an alert fires → the triage agent explains it, rates severity, recommends a response →
   **human approves**.
8. **The limits (§9):** end on honesty — one real IP, circular labels, real-*attack* sensitivity unproven.

---

## 16. Pointers
- Deep narrative + every reproducible number: [`docs/HONEST_REPORT.md`](HONEST_REPORT.md)
- Frozen "before-fix" baseline (for the improvement story): [`docs/COMPONENT_STRINGS.md`](COMPONENT_STRINGS.md)
- Pipeline v2 design: [`docs/PIPELINE_V2.md`](PIPELINE_V2.md)
- Full session-by-session history (how we got here): `C:\Users\Asus\Desktop\AISD\Claude_sessions.md`
- Research grounding (15 papers, grouped): [`research_md/GROUPING_ANALYSIS.md`](../research_md/GROUPING_ANALYSIS.md)
- Live detector: [`cybersentinel_code/v2/detect_v2.py`](../cybersentinel_code/v2/detect_v2.py) ·
  core (Windows-safe): [`detect_core.py`](../cybersentinel_code/v2/detect_core.py) ·
  features: [`features_v2.py`](../cybersentinel_code/v2/features_v2.py)

*End of bible. If something here is contradicted by the code, the code wins — and tell Prathamesh so this
file gets fixed.*
