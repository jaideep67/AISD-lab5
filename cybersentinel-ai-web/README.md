# CyberSentinel AI — Full-Stack Hybrid Network Intrusion Detection Platform

**Team 10 · AI-Assisted Software Development**  
Bachu Venkata Siva Jaideep (`01fe24bci084`) · Nilaksha Nath (`01fe24bci087`) · Sunayana Kamath (`01fe24bci073`) · Prathamesh K Eedigi (`01fe24bci006`)

CyberSentinel AI is an end-to-end **hybrid Network Intrusion Detection System (NIDS) and SOC Analytics Platform** combining a **v5 XGBoost + 10-second Behaviour-Rule detection engine** (`cybersentinel_code/v2/`), a **FastAPI + WebSocket bridge** (`backend/`), a **4-page React + Vite SOC dashboard** (`frontend/`), and a **Human-in-the-Loop (HITL) Agentic AI triage assistant**.

> **Core Scientific Story:** Rather than stopping at an inflated `1.0` benchmark, this project diagnosed and fixed two deceptive results — first by testing on *unseen attack settings* with a behaviour-rule hybrid (v3), and second by fixing a `~19% -> 97%` specificity collapse on *real internet traffic* (v5). Honest limitations are surfaced prominently in both documentation and the UI.

---

## Platform Overview

### 1. Project Objectives
- Inspect network flows across **7 traffic classes** (`normal`, `scan`, `synflood`, `bruteforce`, `slowloris`, `udpflood`, `webattack`) and name the **attacker IP, target port, confidence, inference time, and detection delay**.
- Combine **per-flow ML classification (XGBoost, 22 selected features)** with **cross-flow 10-second behaviour thresholds** (`SCAN_MIN_PORTS = 50`, `FLOOD_MIN_HALFOPEN = 60`, `FLOOD_MAX_PORTS = 3`).
- Stream real-time alerts identically from **live Linux Mint VM NFStream capture** or **recorded CSV replay** over a locked 8-key JSON + WebSocket contract.
- Provide **grounded Agentic AI alert triage** (`get_incident`, `query_flows`, `explain_flow`) with strict non-destructive guardrails and mandatory human approval.

### 2. System Architecture

```text
  [Linux Mint VM: detect_v2.py (NFStream + Hybrid)]
         │  (Live Demo: backend/vm_alert_forwarder.py over SSH -R 8000)
         ▼
  [Existing Detection Core: cybersentinel_code/v2/ (Read-Only)]
   detect_core.py · features_v2.py · behaviour_rules.py · models/best_xgb.json (v5)
         │
         ▼  (backend/app/core/v2_bridge.py)
  [FastAPI + WebSocket Backend: backend/app/main.py]
   ├── REST APIs: /api/health, /api/live/*, /api/simulation/*, /api/analytics/*, /api/agent/*
   └── WebSocket: /ws/alerts  (8-key Alert JSON + detect_core.alert_text terminal lines)
         │
         ▼  (Vite dev proxy /api & /ws)
  [React + Vite + Tailwind + Recharts SOC UI: frontend/]
   ├── Page 1: Live Monitoring       (/)
   ├── Page 2: Simulation / Replay   (/simulation)
   ├── Page 3: Dataset & Model       (/analytics)
   └── Page 4: Agentic AI Triage     (/triage)
```

For exact schemas, WebSocket envelopes, and endpoints, see [`ARCHITECTURE_CONTRACT.md`](ARCHITECTURE_CONTRACT.md) and [`README_RUN.md`](README_RUN.md).

### 3. Four Application Modules
1. **Live Network Monitoring (`/`):** SOC dashboard with connection status, flow/alert counters, real-time telemetry chart, streaming `AlertFeed`, monospace `TerminalPanel` (`detect_core.alert_text`), `IncidentTable`, and an explicit source switcher between **Simulated Real-Time Replay (No VM)** (`lab_attack` on `enp0s8` / `real_benign` on `enp0s3`) and **Live Mint VM Stream (`/api/live/ingest`)**.
2. **Simulation / Recorded Flows (`/simulation`):** Progressive replay across `all_flows_v4.csv`, `real_benign_holdout_flows.csv`, and `real_benign_train_flows.csv` with Start / Pause / Resume / Stop / Speed controls and side-by-side comparison of **ML-Only (`detect_core.replay(df)`)** vs **Hybrid (ML + Rules)** detection.
3. **Dataset & Model Analytics (`/analytics`):** Visualizes the `37,388`-flow dataset, `7` classes, `66 -> 22` feature-selection pipeline, `v4 -> v5` specificity fix, verified `rules_vs_ml.csv` & `shared_eval.json` metrics, confusion matrices (`results/*.png`), quarantined `1.0` trap warning (`model_comparison.csv`), and all `8` measured honest limitations.
4. **Agentic AI Alert Triage (`/triage`):** 3-tool investigation loop (`get_incident`, `query_flows`, `explain_flow`), severity consistency validation, grounded `deterministic_fallback` (plus optional LLM enhancement), `# MOCK ONLY (NOT EXECUTED)` block-rule staging, and persisted HITL Approve / Dismiss audit log (`executed: false`).

### 4. Technology Stack
- **Backend & ML:** Python 3.11, FastAPI, Uvicorn, WebSockets, Pydantic v2, Pandas, NumPy, XGBoost, scikit-learn, httpx
- **Frontend:** React 18, Vite 7, Tailwind CSS, React Router, Recharts, Lucide React
- **Live Packet Capture (VM-only):** NFStream + custom `EndOnRstFin` plugin (`cybersentinel_code/v2/detect_v2.py`)

### 5. Detection Engine & ML-Only vs Hybrid Detection
- **Feature Pipeline (`features_v2.py`):** 66 engineered features (58 NFStream flow statistics + 3 rate/ratio features + 5 per-source 10-second `WindowTracker` counts) reduced to **22 selected features** in `models/best_meta.json` (never feeding IPs, ports, MACs, or timestamps into the model).
- **ML-Only (`detect_core.replay(df)`):** Runs XGBoost per flow in isolation. On unseen Round 10 closed-port SYN floods (`1,242` flows), single-flow packets look identical to port scan probes (`2` packets, SYN→RST), yielding `0` `synflood` alerts in ML-only mode.
- **Hybrid (`detect_v2.py` & Hybrid mode):** Runs XGBoost (`predict_row`) and applies `detect_core.rule_label(row)` overrides:
  - `win_dst_ports_10s >= 50` → `scan`
  - `win_half_open_10s >= 60` and `win_dst_ports_10s <= 3` → `synflood`
  This recovers Round 10 `synflood` detection (`0 -> 1,046` alerts on `test_unseen`) while preserving ML coverage for low-and-slow attacks (`bruteforce`, `slowloris`, `webattack`, `udpflood`).

### 6. Agentic AI Tools & Human-in-the-Loop Guardrails
- **Tools (`backend/app/services/agent_tools.py`):**
  1. `get_incident(attacker_ip)` — queries live/simulation `IncidentTracker` and falls back to `all_flows_v4.csv`.
  2. `query_flows(src_ip, label, dst_port, limit)` — pulls matching flows and targeted ports.
  3. `explain_flow(flow_id, alert, flow_features)` — compares the 22 model features against normal medians and checks hybrid thresholds.
- **Safety Guardrails:**
  - **No destructive execution:** Proposed `iptables` mitigation commands are tagged `# MOCK ONLY (NOT EXECUTED)` and every audit entry strictly records `executed: false`.
  - **Mandatory HITL approval:** Analysts must explicitly **Approve & Log Mock Rule** or **Dismiss** (duplicate decisions rejected with `409`).
  - **Grounded evidence only:** Unknown IPs (e.g. `192.0.2.99`) report `insufficient data` without fabricating evidence.
  - **Severity validation:** Deterministic checks prevent high-confidence or multi-flow attacks from being downgraded.

### 7. Verified Dataset & Model Metrics (No `model_comparison.csv` Inflation)
- **Master Dataset:** `cybersentinel_code/v2/data/flows/all_flows_v4.csv` — **37,388 flows**, **7 classes**, split into `train` (`28,393` / `21,840` deduplicated) and unseen-settings `test_unseen` (`8,995` flows across rounds 9, 10, 12).
- **Real Internet Specificity Datasets:** `real_benign_train_flows.csv` (`4,972` flows) and held-out `real_benign_holdout_flows.csv` (`2,300` flows).
- **Verified Evaluation Results (`results/rules_vs_ml.csv`, `results/shared_eval.json`, v5 holdout):**
  - **Hybrid Macro-F1 (unseen settings):** `0.948` (`0.9482`) vs ML-only `0.797` (`0.7966`) vs Rules-only `0.412` (`0.4121`)
  - **Hybrid Attack Detection Recall:** `0.989` (`0.9886`)
  - **Hybrid False-Alarm Rate (lab normal):** `0.001`
  - **v5 Real-Browsing Specificity (`n = 2,300` holdout):** `0.97` (`0.9717`, up from v4 `~0.19`)
  - **v5 Lab Attack Detection (`test_unseen`):** `0.966` (`0.9656`, no regression)
  - ⚠️ `cybersentinel_code/v2/results/model_comparison.csv` (`1.0` scores) is the **diagnosed leaked/identical-setting trap** and is never presented as real performance.

### 8. Honest Limitations
- **Real-attack sensitivity is unproven:** All attacks are lab-generated from a single IP (`10.10.10.1`) inside VirtualBox (`labnet`); public internet attack sensitivity is untested.
- **3-host lab & circular labels:** Labels derive from source-IP + time window (`label != label_original` in only `4 / 37,388` rows).
- **Traffic & class skew:** `99.29%` TCP, `99.1%` lab normal on ports `80/22`, rare classes (`webattack` = `36` flows, `bruteforce` = `102–103` test flows), and 1-NN memorization caveats on `udpflood`/`synflood`.

---

### 9. Installation, Startup & Testing

#### Prerequisites
- **Python 3.11** (`py -3.11` on Windows or `python3.11` on Linux/macOS)
- **Node.js & npm** (tested with Node `v25.9.0`, npm `11.12.1`)

#### Install Dependencies
```bash
# Backend dependencies
cd backend
py -3.11 -m pip install -r requirements.txt

# Frontend dependencies
cd ../frontend
npm install
```

#### Start Backend & Frontend
```bash
# Terminal 1 — FastAPI Backend (http://127.0.0.1:8000)
cd backend
py -3.11 -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — React + Vite Frontend (http://127.0.0.1:5173)
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173
```

#### Run Tests & Production Build
```bash
# 1. Original v2 detection core tests (43 tests)
cd cybersentinel_code/v2
py -3.11 -m pytest -q

# 2. Backend API, WebSocket, Simulation, Analytics, Agent & Security tests (44 tests)
cd ../../backend
py -3.11 -m pytest -v

# 3. Frontend contract tests & Vite production build
cd ../frontend
npm test
npm run build
```

#### Linux Mint VM Live-Capture Requirements (Optional Live Demo)
- Live NFStream packet capture runs **only inside the Linux Mint VM** (`detect_v2.py` on `enp0s8` labnet / `enp0s3` NAT); Windows runs all analytics, simulation, and fake-live replay without a VM.
- To stream live VM alerts to the Windows dashboard:
  1. Open an SSH reverse tunnel: `ssh -p 2222 -R 8000:127.0.0.1:8000 prathamesh@127.0.0.1`
  2. Start detector in Mint VM: `sudo ~/nids-env/bin/python ~/cybersentinel/v2/detect_v2.py enp0s8`
  3. Forward alerts: `python3 backend/vm_alert_forwarder.py --mode tail --alerts-csv ~/cybersentinel/v2/results/alerts.csv --bridge-url http://127.0.0.1:8000/api/live/ingest --interface enp0s8`

#### Optional LLM Configuration
Copy `backend/.env.example` to `backend/.env` (never commit `.env`):
- `CYBERSENTINEL_LLM_PROVIDER` (`gemini`, `groq`, `anthropic`, or `openai`)
- `GEMINI_API_KEY` / `GROQ_API_KEY` / `ANTHROPIC_API_KEY` / `OPENAI_API_KEY`  
When unset, `/api/agent/*` runs the grounded **`deterministic_fallback`** triage engine automatically.

---

## Historical Narrative & Project Evolution (Original Team 10 README)

**Team 10, AISD (AI-Assisted Software Development)**
Bachu Venkata Siva Jaideep (01fe24bci084) · Nilaksha Nath (01fe24bci087) · Sunayana Kamath (01fe24bci073) · Prathamesh K Eedigi (01fe24bci006)

This README tells the whole story from the start: the problem we were given, everything we studied, and how the system evolved through **five versions** — including the two moments we caught our own results being fake and fixed them. Read it top to bottom once; after that, use the contents list to jump around.

> ### 📍 START HERE — the authoritative documents
> This README is the **narrative history**. For the current, verified state of the project, the two
> documents below are authoritative and take precedence wherever they differ from older text here:
> - **[`docs/PROJECT_BIBLE.md`](docs/PROJECT_BIBLE.md)** — the complete handover: evolution, dataset,
>   model, every result number, honest limits, and the website build spec. **Read this first if you are
>   building the website or joining the project.**
> - **[`docs/HONEST_REPORT.md`](docs/HONEST_REPORT.md)** — every headline number with the script that
>   reproduces it, and the full limits list.
>
> **Five versions exist.** **v1** first prototype (22 features, one model, first review). **v2** upgraded
> pipeline (66 features, selection, five models, parallel live detector). **v3** honest re-evaluation on
> *unseen attack settings* (broke a fake 100%). **v4** seven attack classes. **v5** retrained on *real
> internet traffic* (fixed false alarms from 79% down to 3%). The timeline in section 2 tells the story.

---

## Current status (17 Dec 2026)

| Part | Status |
|---|---|
| v1–v2 pipeline (VM lab, 66→22 features, 5 models, parallel live detector) | ✅ Done |
| Live packets into Windows Wireshark ("human view") | ✅ Working |
| **v3** — honest re-evaluation on **unseen attack settings** (diagnosed + broke the fake 100%) | ✅ Done |
| **v3** — **behaviour-rule hybrid** (rules override ML; fixes closed-port flood + unknown brute force) | ✅ Done |
| **v4** — **7 attack classes** (added slowloris, udpflood, webattack → 37,388-flow dataset) | ✅ Done |
| **v5** — retrained on **real internet traffic**; specificity fixed **~19% → 97%** | ✅ Done (model of record) |
| **Dataset** | ✅ `all_flows_v4.csv` — **37,388 flows**, 7 classes, train/test-unseen split |
| **Tests** | ✅ **43/43 passing** (`cybersentinel_code/v2/tests/`, incl. v5 acceptance gates) |
| **Website** (live + simulation + analytics + agentic triage) | ✅ Done — FastAPI + WebSocket bridge, 4-page React SOC UI & QA verified |

> **The honest headline:** on attack settings never seen in training, the **hybrid** detects attacks at
> **~99%** (macro-F1 **0.95**) with **~0.1%** false alarms; on **real internet traffic**, specificity is
> **97%**. ⚠️ Real-*attack* sensitivity is still **unproven** (all attacks are lab-generated from one IP) —
> see [Limitations](#16-limitations). Any all-1.0 number in `results/model_comparison.csv` is the **leaked
> easy test we diagnosed**, not a result — never present it as one.

---

## START HERE — for my teammates (read this first)

You have only heard the high-level idea (attacker VM + victim VM + a private network `labnet`). This section gets you from zero to productive. The numbered sections after it are the deep reference.

### A. What already exists (so you don't redo it)
A **working**, honestly-evaluated intrusion-detection system, grown through five versions (section 2):
- **v1/v2** — the VM lab, the 66→22 feature pipeline, five models compared, and a **parallel live
  detector** that names the attacker IP, plus live packets in **Windows Wireshark**.
- **v3** — the real breakthrough: we caught our own **100% result being fake** (the test round was a
  near-copy of training), re-recorded with **varied, unseen attack settings**, and added a
  **behaviour-rule hybrid** (per-source thresholds over 10 s that override the ML).
- **v4** — **7 attack classes** (scan, synflood, bruteforce, slowloris, udpflood, webattack + normal),
  a **37,388-flow** dataset.
- **v5** — caught a **second** fake result (79% false alarms on *real* internet traffic), retrained the
  `normal` class on **real browsing** and re-grounded the thresholds → specificity **97%**.

So the lab, the data, the features, the model and the honest evaluation are **done**. **Full detail:
[`docs/PROJECT_BIBLE.md`](docs/PROJECT_BIBLE.md).**

### B. What YOU need to do (the current task: the website)
Build the **CyberSentinel website** — live detection + a simulation/replay mode + the honest-story
dashboard + an **agentic-AI triage** layer. **The complete build spec, architecture, alert contract and
open decisions are in [`docs/PROJECT_BIBLE.md`](docs/PROJECT_BIBLE.md) §10–§13 — read it before writing
any code, and make no silent decisions.** You do **not** need the VM to build it (see D).

> *(Historical: an earlier phase split the team across research-paper methodology tracks —
> G2 sequence DL, G3 hybrid/ensemble, G4 feature-eng/imbalance, G5 explainable AI — see
> `research_md/GROUPING_ANALYSIS.md`. The project has since consolidated around the hybrid + v5 system
> above; those tracks are background, not the current task.)*

### C. The dataset — use THESE exact CSVs (do not make your own)
```
cybersentinel_code/v2/data/flows/all_flows_v4.csv          ← MASTER: 37,388 flows, 7 classes, use this
cybersentinel_code/v2/data/flows/real_benign_holdout_flows.csv ← real internet traffic (specificity test)
```
- **78 columns** = `split`, `setting`, `label`, `label_original`, `is_duplicate` + 6 "envelope" columns + **66 feature columns**.
- **Envelope (metadata, NEVER use as model input):** `src_ip, src_port, dst_ip, dst_port, bidirectional_first_seen_ms, bidirectional_last_seen_ms` — for labelling and for showing the attacker IP only; feeding them to the model lets it cheat on addresses.
- **Classes (train, de-duplicated):** normal 15,419 · synflood 3,067 · scan 2,850 · bruteforce 294 · slowloris 150 · udpflood 50 · webattack 10. (webattack & bruteforce are tiny → wide error bars.)
- **⚠️ Use the HONEST split — not rounds.** Train on rows where `split == "train"` **with `is_duplicate == False`**; test **only** on `split == "test_unseen"` (attack settings never seen in training). **Do NOT** use the old "train rounds 3,4,5 / test round 6" split — that is the *leaked easy test* that produced the fake 100% (section 12.1).
- The 22 shipped features are in `cybersentinel_code/v2/models/best_meta.json` (v5 model of record).
- **Report for every model:** attack-detection recall, type macro-F1, per-class recall (with confidence intervals), false-alarm rate on normal, and **single-flow prediction time (ms)**.

Load it like this:
```python
import pandas as pd, features_v2 as fv            # run from cybersentinel_code/v2/
df = pd.read_csv("data/flows/all_flows_v4.csv")
feats = [c for c in fv.FEATURES if c in df.columns]
train = df[(df["split"] == "train") & (~df["is_duplicate"])]
test  = df[df["split"] == "test_unseen"]           # unseen attack settings
X_tr, y_tr = train[feats], train["label"]
X_te, y_te = test[feats],  test["label"]
```

### D. Do you need the VMs?
- **For the website and all ML work: NO.** Everything is in the repo — the trained model
  (`cybersentinel_code/v2/models/`), all flow CSVs, and the **NFStream-free core** (`detect_core.py`,
  `features_v2.py`) that runs on plain Windows. `detect_core.replay(df)` replays a CSV through the exact
  live predict→alert→incident path, so the whole website (including a real-time "fake-live" feed) is
  built and tested without a VM. See [`docs/PROJECT_BIBLE.md`](docs/PROJECT_BIBLE.md) §10–§11.
- **Only the live packet *capture*** (`detect_v2.py`, which imports NFStream) needs the Mint VM — used
  only at the final live demo, on Prathamesh's machine. Lab rebuild in section 18.

### E. How we actually drive the VMs (the trouble we hit, and the fix)
This saved us hours — do it from the start.
- **The problem:** at first we typed/pasted commands **directly into the VirtualBox VM windows**. The VMs run slowly (VirtualBox falls back to a slow mode over Windows Hyper-V, and RAM is tight), so long pastes were **slow, unreliable, and sometimes arrived scrambled** as the terminal redrew. Passing commands through WhatsApp/chat into the VM window was clumsy and error-prone.
- **The fix — drive both VMs over SSH from Windows (VS Code terminals):** enable SSH inside each VM, then forward a localhost port to each. Now you paste into a normal Windows terminal, which is fast and reliable, and you can keep several terminals open. On **VirtualBox** (run in **cmd**, VMs powered off):
  ```
  "C:\Program Files\Oracle\VirtualBox\VBoxManage.exe" modifyvm "LINUXMINT-OS" --natpf1 "ssh,tcp,127.0.0.1,2222,,22"
  "C:\Program Files\Oracle\VirtualBox\VBoxManage.exe" modifyvm "Attacker"    --natpf1 "ssh,tcp,127.0.0.1,2223,,22"
  ```
  Then: `ssh -p 2222 prathamesh@127.0.0.1` (victim) and `ssh -p 2223 prathamesh@127.0.0.1` (attacker). Minimise the VM windows and work from the terminals.
  (On **VMware**: no port-forward needed — find the VM's IP with `ip -br a` and `ssh prathamesh@<that-ip>` directly.)

### F. Your 5-minute reading path
1. This START-HERE section.
2. Section 2 — the timeline (how we got here).
3. Section 11 — what v2 is and how it answers the review remarks.
4. The dataset note (C above).
5. `research_md/GROUPING_ANALYSIS.md` + your assigned paper group.

---

## Contents

1. [The project in one paragraph](#1-the-project-in-one-paragraph)
2. [Complete timeline (how the project evolved)](#2-complete-timeline-how-the-project-evolved)
3. [Networking basics you need first](#3-networking-basics-you-need-first)
4. [The problem we were given](#4-the-problem-we-were-given)
5. [Literature survey: everything we studied](#5-literature-survey-everything-we-studied)
6. [Our observations (the four "dots")](#6-our-observations-the-four-dots)
7. [Our main idea and conclusions](#7-our-main-idea-and-conclusions)
8. [The lab: our VM method](#8-the-lab-our-vm-method)
9. [Version 1 (the first review prototype)](#9-version-1-the-first-review-prototype)
10. [The first review: our guide's remarks](#10-the-first-review-our-guides-remarks)
11. [Version 2 (Pipeline v2: answering the remarks)](#11-version-2-pipeline-v2-answering-the-remarks)
12. [Results](#12-results)
13. [How to run everything](#13-how-to-run-everything)
14. [All project files](#14-all-project-files)
15. [Problems we hit and how we solved them](#15-problems-we-hit-and-how-we-solved-them)
16. [Limitations](#16-limitations)
17. [Next steps](#17-next-steps)
18. [Rebuilding the lab from scratch](#18-rebuilding-the-lab-from-scratch)
19. [Where everything is](#19-where-everything-is)

---

## 1. The project in one paragraph

CyberSentinel AI watches network traffic **live** and decides, for every conversation between two computers, whether it is **normal** or one of **six attack families** (port scan, SYN flood, SSH brute force, UDP flood, slowloris slow-DoS, web/app attack). Instead of training on a downloaded dataset, we built a **safe lab of two virtual machines** on one laptop, created our **own labelled traffic** in it, and trained a machine-learning model — a **hybrid of XGBoost and behaviour-threshold rules**, the way real IDS (Snort/Suricata/Zeek) work. The same code records the training data and runs live. The live detector prints an alert naming the **attacker's IP address**, the attack type, the confidence, how long prediction took, and how long after the attack the alert appeared. Crucially, we tested it on **attack settings never seen in training** and on **real internet traffic**, and we are honest about where it is strong (detection, real-traffic specificity) and where it is unproven (sensitivity to *real* attacks).

---

## 2. Complete timeline (how the project evolved)

This is the full story, in order. The authoritative narrative is in `docs/HONEST_REPORT.md`, and the complete context hand-off in `docs/PROJECT_BIBLE.md`.

| # | Stage | What happened |
|---|---|---|
| 1 | **Problem given** | Our guide asked us to test the project on **real, live data (like Wireshark)** and predict whether the traffic is an attack. The original synopsis (`CyberSentinel_AI_Synopsis_Justified.docx`) listed modules and a tech stack; we treated those as **not final** and re-decided everything from research. |
| 2 | **Research (≈6–13 Nov)** | We compared live-capture tools and existing IDS systems, read ~10 GitHub projects (descriptions only), and **verified key research claims against the original papers** (section 5). Finding: public datasets and the tools that built them are unreliable, so we should make our own data. |
| 3 | **Plan decided** | A VirtualBox lab on one laptop: a victim VM and an attacker VM on a **private network (`labnet`)** that never leaves the laptop. Capture with **NFStream** (same code for training and live). Attacks only inside this lab, which is **legal** (section 5.4). |
| 4 | **Lab built** | Two VMs, the private network, fixed IPs (attacker `10.10.10.1`, victim `10.10.10.2`), SSH + Apache on the victim as attack targets, and attack tools (`nmap`, `hydra`, `hping3`) on the attacker. We also set up **SSH control from Windows** so we could drive both VMs from VS Code terminals. |
| 5 | **v1 data + model** | Recorded two sessions ("rounds") plus extra normal traffic. Built **22 features**, labelled flows automatically from the attack time-log, trained **XGBoost** on round 1, tested on round 2: **99.8%**. Built a live detector that prints alerts. |
| 6 | **First review** | We presented v1 (slides, script, filled Lab 2 / Lab 3 / SRS). Our guide gave **remarks** (section 10): window size, multiple models, the attacker IP must be shown, at least 10,000 flows, use CICFlowMeter-style features with proper FE/FS/EDA, and build a separate **Wireshark version**. |
| 7 | **Live Wireshark** | We made the private-network packets appear **live in Windows Wireshark** by streaming them over SSH (`dumpcap … \| Wireshark -k -i -`). This is the "human view" that sits next to the detector's "machine view". |
| 8 | **v2 analysis** | We compared our approach with a teammate's separate "loopback + Scapy" plan (`TEAMMATE_CLAUDE_PROMPT.md`) and decided to keep **labnet + NFStream** (a real, separate attacker IP; a faster C capture engine). We designed **Pipeline v2** to answer every remark (`PIPELINE_V2.md`). |
| 9 | **Pipeline v2 built (14 Nov)** | Six phases, each built **test-first (TDD)**: features → data (10,676 flows) → EDA + selection → five models → parallel live detector → docs. Details in section 11. |
| 10 | **The "fake 100%" reckoning (14–15 Nov)** | We stopped trusting the near-perfect scores and stress-tested them. Shuffled-labels gave ~38% (chance — so **no data leak**), but a round-classifier could tell test from train at AUC only 0.62, and a 1-nearest-neighbour lookup hit 100%. **Root cause (Fishbone + Pareto + 5-Whys): we ran the *same attack commands* every round, so the test set was nearly a copy of the training set.** The 99.8% was memorisation, not detection. See `docs/HONEST_REPORT.md`. |
| 11 | **v3 — unseen settings** | We re-ran attacks with **different tools, rates, ports and durations** and split train/test so the test settings were **never seen in training**. Scores fell to honest levels and two failures appeared: a closed-port flood looked like a scan, and an unknown brute force was missed — because the distinguishing information **isn't in a single flow**. |
| 12 | **Behaviour-rule hybrid** | Fix inspired by how real IDS (Snort/Suricata/Zeek) work: per-source **behaviour thresholds over a 10 s window** (ports touched, half-open connections) **override** the ML when a clear attack pattern is present. This fixed both twin failures. Honest result (`results/rules_vs_ml.csv`): **Hybrid macro-F1 0.948, detection 0.989, false-alarm 0.001** vs ML-only 0.797 / 0.941 and rules-only 0.412 / 0.802. |
| 13 | **v4 — 7 classes** | Expanded from 3 to **7 classes** (normal, scan, synflood, bruteforce, slowloris, udpflood, webattack), dataset `all_flows_v4.csv` = **37,388 flows**. Added slowloris and web/app attacks per the review remarks. Honest caveat recorded: a couple of attack types still memorise (nearest-neighbour distance ≈ 0). |
| 14 | **v5 — real-traffic specificity (model of record)** | On **real internet browsing** (not lab normal) the model cried wolf: specificity was only **~19%**. We retrained normal traffic on real browsing captures and re-grounded the thresholds. Specificity rose to **~97%** with lab detection **0.966**. This is the current model. Real-*attack* sensitivity on the public internet is still **unproven** (we only attack our own lab — section 16). |
| 15 | **Now (17 Dec 2026)** | v5 is the model of record; repo clean and pushed. Current task: a **live website** (user sends live packets → reflected in terminal *and* UI), a separate **recorded-flows / simulation page**, and **Agentic AI** alert triage with human-in-the-loop guardrails. Full context for the build is in `docs/PROJECT_BIBLE.md`. |

---

## 3. Networking basics you need first

| Term | Simple meaning |
|---|---|
| **IP address** | The address of a computer on a network, like a house address. Attacker `10.10.10.1`, victim `10.10.10.2`, an innocent user (added in v2) `10.10.10.3`. |
| **Port** | A numbered "door" on a computer. Each service waits behind its own door: **22 = SSH**, **80 = web server**, **53 = DNS**. |
| **Packet** | A small piece of data sent over the network. Opening one web page takes dozens of packets. |
| **Flow** | All packets of **one conversation** between two computers, summarised in one row: who talked to whom, on which port, for how long, how many packets and bytes. **Our system judges flows, not single packets.** |
| **TCP handshake** | How two computers start a conversation: **SYN** ("hello?") → **SYN-ACK** ("yes") → **ACK** ("starting"). A closed door answers **RST** ("nobody here"). **FIN** means "goodbye". |
| **SSH** | Secure Shell. Log in to a computer remotely with a username and password and run commands. |
| **Web server (Apache)** | A program that sends a web page to anyone who asks on port 80. |
| **Network card / interface** | The connection between a computer and a network. Our victim VM has two: `enp0s3` (internet via NAT) and `enp0s8` (the lab network). |
| **VM (virtual machine)** | A whole computer that runs as a program inside another computer. We use VirtualBox. |
| **NAT** | VirtualBox sends a VM's internet traffic out using the laptop's address. Used only to install software and to log in from Windows. **No attack ever uses NAT.** |
| **Internal Network (`labnet`)** | A private network VirtualBox creates **only inside the laptop** — a virtual cable between our two VMs and nothing else. All attacks happen here, so they can never reach the hostel, college or internet. |

### The attacks, in plain words

v1 started with the first three. v4/v5 added the last three, for **six attack families** in total.

| Attack | Analogy | In packets | Tool |
|---|---|---|---|
| **Port scan** | Trying every door handle to see which open. Reconnaissance. | SYN to many ports in under a second; closed ports reply RST. | `nmap` |
| **Brute force** | Trying key after key in the SSH door. | Many SSH connections, each trying a few passwords for user `victim`. | `hydra` |
| **SYN flood** | Calling a restaurant 100×/second and hanging up; real customers can't get through. Denial of service. | ~100 SYN packets/second to port 80, never completing the handshake. | `hping3` |
| **UDP flood** | Shouting junk at a door that no one is answering, so fast real callers can't get a word in. | High-rate UDP packets to the victim; no handshake at all. | `hping3 --udp` |
| **Slowloris** | Holding every phone line open by speaking one word very slowly, so no line is ever free. Slow DoS. | Many half-open HTTP connections, each sending partial headers very slowly. | `slowloris` |
| **Web / app attack** | Rattling the web app itself — odd URLs, injection-style requests. | HTTP requests with suspicious paths/payloads to port 80. | scripted HTTP |

**Normal traffic** = legitimate use: opening web pages and logging in over SSH with the **correct** password, running harmless commands, with random 1–3 s pauses like a real person. In **v5** we added **real internet browsing** captures to `normal`, so the model stops treating ordinary web use as an attack (section 2, stage 14).

---

## 4. The problem we were given

**Test the project on real, live data (the way Wireshark shows live traffic) and predict whether that traffic is an attack.** Hard for three reasons:
1. **Live, not a ready-made file** — read traffic as it flows through a network card, not a CSV.
2. **Predict, not only capture** — Wireshark only shows packets; we must decide normal vs attack.
3. **No answer key** — live traffic has no labels, so we also need a way to prove our predictions are right.

---

## 5. Literature survey: everything we studied

### 5.1 Live-capture tools we compared
Wireshark / tshark / dumpcap, **Scapy**, pyshark, Windows **pktmon**, **NFStream**, **CICFlowMeter** (the original Java tool and a Python port), **Zeek**, and **nProbe**.

### 5.2 Existing IDS systems we read about
**Snort** and **Suricata** (rule-based), **Zeek** (scripting), **Security Onion** (a full monitoring distro), **Kitsune** (unsupervised neural IDS), and **Slips** (flow-based ML IDS).

**Why we chose NFStream:** it reads live packets **and** builds flow statistics in one Python library; the **same code** records training data and runs live, so features match; it is maintained (v6.6.0) with packages for Python 3.9–3.14 on Linux.

### 5.3 Research claims we verified against the original papers
| Finding | Source |
|---|---|
| Over **20%** of the popular CIC-IDS2017 dataset had errors and had to be rebuilt; the CICFlowMeter tool that made it had bugs (e.g. ending a TCP flow after one FIN, ignoring RST). | Engelen, Rimmer, Joosen — IEEE Security & Privacy Workshops, 2021 |
| Models trained on one public dataset and tested on another perform **close to random**. | Cantone, Marrocco, Bria — arXiv 2402.10974 (2024) |
| The **same** traffic gives **different** results when a different tool turns it into flows. | arXiv 2412.14021 (2024) |
| The Python `cicflowmeter` package calls itself "CICFlowMeter-like" and "not maintained actively" — not an exact copy of the Java tool. | PyPI page |
| NFStream feature list, `expiration_id`, the NFPlugin API and per-packet flags (used to build v2's 66 features and the RST/FIN plugin). | NFStream docs, nfstream.org/docs/api |

### 5.4 Existing GitHub projects
About **10** student/open-source projects that claim live ML detection (most use CIC-IDS2017 + CICFlowMeter, or Scapy + XGBoost). We read their **descriptions only, not their code**, so we treat them as examples, not proof. At least one openly admits a feature mismatch between training and live data — the exact trap we avoid by using one tool for both.

### 5.5 Legal limits
- **IT Act 2000 (India), Sections 43 & 66:** attacking a computer or network without permission is an offence → we attack **only our own VMs** on a private network.
- **DPDP Act 2023:** network traffic can contain personal data → we store **only flow statistics**, never packet contents.

---

## 6. Our observations (the four "dots")

1. **Dot 1 – Look at conversations, not packets.** One packet tells you nothing; a flow does. In our first capture, one YouTube flow had **3,048 packets** while a DNS lookup had **2**.
2. **Dot 2 – Downloaded datasets fail on live traffic** (the research in 5.3).
3. **Dot 3 – One flow alone can look normal** *(found in our own data)*: a normal DNS lookup = 2 packets; one port-scan flow = also 2 packets. The difference is the **pattern** — a scan touches **1000 ports in under a second**. → we added pattern features across flows.
4. **Dot 4 – Live traffic has no answer key, and we cannot attack real networks** → we need a controlled lab where we launch every attack ourselves and know exactly when.

---

## 7. Our main idea and conclusions

**Main idea ("Eureka"):** *Instead of borrowing someone else's traffic, create our own labelled live traffic in a safe lab, using the same code that will later watch the live network.*

- Attack our own VM on a private network that never leaves the laptop.
- Record the **exact start and end time** of every attack, so every flow gets its label automatically.
- The same NFStream + feature code builds the training data and runs live.

**Conclusions:**
- The full pipeline (live capture → features → model → live alert) **works** end to end, in both v1 and v2.
- A **pattern feature** we invented from our own observation (different ports touched in 10 s) is consistently one of the most useful features.
- **Near-100% is a lab result, not a real-world result.** Lab attacks are very clear. It proves the system works; it does not prove real-world accuracy. We say this openly.

---

## 8. The lab: our VM method

```
One laptop (Windows 11, Ryzen 7 7435HS, 16 GB RAM, VirtualBox 7.2.4)

Attacker VM (10.10.10.1 + 10.10.10.3)      Victim + detector VM (10.10.10.2)
normal traffic, nmap, hydra, hping3  labnet   SSH (22) + Apache (80)  +  our detector
  (+ innocent user in v2)        ----------->          enp0s8
```

| VM | VirtualBox name | Role | OS / RAM | Network cards |
|---|---|---|---|---|
| Victim + detector | `LINUXMINT-OS` | SSH + Apache targets **and** the detector | Linux Mint 22.2, 4 GB, 4 CPUs | Adapter 1: NAT (`enp0s3`) · Adapter 2: `labnet` (`enp0s8`, **10.10.10.2**) |
| Attacker | `Attacker` | Honest user **and** attacker | Linked clone, 2 GB, hostname `attacker` | Adapter 1: NAT · Adapter 2: `labnet` (`enp0s8`, **10.10.10.1**; in v2 also **10.10.10.3**) |

- VM folders are on **D:** (`D:\Linux_mint\...`). Log in as **`prathamesh`** in both. The user **`victim` / `Summer2024`** is only a target for the password-guessing attack.
- **SSH from Windows** (easier than the slow VM windows), on `127.0.0.1` only:
  - `ssh -p 2222 prathamesh@127.0.0.1` → victim (Mint)
  - `ssh -p 2223 prathamesh@127.0.0.1` → attacker
- **Which VM am I in?** `ip -br a | grep enp0s8` → `10.10.10.2` = victim, `10.10.10.1` = attacker.

---

## 9. Version 1 (the first review prototype)

The first working system, shown at the first review. Code lives in the victim VM at `~/cybersentinel/` and is backed up on Windows in `cybersentinel_code/`.

- **Data:** round 1 (train) + round 2 (test) + a 10-minute normal-only session. ~2,300 flows per round.
- **22 features:** amounts (packets/bytes, per direction), duration, packet sizes (min/mean/std/max), gaps between packets, TCP flag counts, protocol, and **2 pattern features** (`win_flows_10s`, `win_dst_ports_10s`). **No IP, port or timestamp is a feature**, so the model learns behaviour, not addresses.
- **Labelling:** a flow is an attack **only if** it comes from `10.10.10.1` **and** started within (attack start − 5 s, attack end + 5 s). Everything else is normal. No hand-labelling.
- **Model:** XGBoost (200 trees, depth 4, lr 0.1, balanced class weights). Train on round 1, test on round 2.
- **Result: 99.8%** (2,327 / 2,331). Live detector printed the correct alert for all three attacks.
- **Known weak points (which v2 fixes):** only one model; only ~2,300 flows per round; normal and attack traffic never overlapped in time; prediction was ~60 ms/flow (it built a pandas DataFrame per flow).

Files: `capture.py`, `features.py`, `train.py`, `detect.py`, `model.json`, `classes.json` (in `~/cybersentinel/`), and `attacker/run_round.sh`, `attacker/run_normal.sh`.

---

## 10. The first review: our guide's remarks

Captured in `TEAMMATE_CLAUDE_PROMPT.md`. After the first review our guide asked us to:

1. **Features:** use **CICFlowMeter-style (≈81) features** and do proper **Feature Engineering, Feature Selection, EDA, model building and evaluation**.
2. **Wireshark version:** build a separate version that works with **live Wireshark-style capture**.
3. **(i) Window size:** state clearly what the "window size" of a flow is.
4. **(ii) Multiple models:** don't use only XGBoost — compare **different ML models**.
5. **(iii) Attacker IP:** the system must **know and show the attacker's IP**.
6. **(iv) Scale:** test on **at least 10,000 flows**.

Plus our own main question: **how to legally create attack packets** → only inside our own private lab (`labnet`) or on loopback; never on real/college/hostel networks (IT Act 2000).

---

## 11. Version 2 (Pipeline v2: answering the remarks)

Full v2 design: **`docs/PIPELINE_V2.md`**. Code: **`cybersentinel_code/v2/`** (now 19 Python files, 43 tests — this section describes the v2 state at the time). Built in six phases, each **test-first (TDD)**: write the tests, watch them fail, write the code until they pass, then verify on real data.

### How each remark is answered
| Remark | v2 answer |
|---|---|
| ≈81 features + FE/FS/EDA | **66 features** (58 NFStream statistics + 8 engineered), then EDA + feature selection down to **22**, plus a full **ydata-profiling HTML report**. |
| Wireshark version | Three uses of Wireshark: **live view** (dumpcap→SSH→Wireshark), **recording** each round as a `.pcap`, and a **detector that reads any `.pcap`**. |
| (i) Window size | A flow ends after **5 s idle** or **30 s active**, or at once on **RST/FIN** (a plugin). The behaviour window is **10 s per source IP**. Backed by a **sensitivity test** (section 12). |
| (ii) Multiple models | **5 models** + a voting ensemble compared on the same split, on accuracy **and** speed. |
| (iii) Attacker IP | In **every alert**. v2 also runs an **innocent user `10.10.10.3`** during the attacks, so the system must pick the attacker out of two live sources — and it never flags the innocent one. |
| (iv) 10,000 flows | **10,676 flows** across 4 recorded rounds. |

### The six phases (all verified)
1. **Features** (`features_v2.py`, `plugins.py`): 66 features shared by training and live; the `EndOnRstFin` plugin ends scan/flood flows instantly. Checked against real NFStream in the VM (0.136 ms/flow to build features). **18 tests.**
2. **Data** (`extract_flows.py`, `dataset.py`, `attacker/innocent.sh`): 4 rounds recorded as `.pcap` with dumpcap, flows extracted and labelled. **10,676 flows** (synflood 5,071 · scan 4,008 · normal 1,464 · bruteforce 133), 0 packets dropped. **4 tests.**
3. **EDA + selection** (`run_phase3.py`, `select_features.py`): 66 → dropped 9 constant → dropped 35 correlated → **22 features**. Plots + `eda_report.html`. **7 tests.**
4. **Models** (`train_models.py`, `train_lib.py`): Logistic Regression, Random Forest, XGBoost, MLP, Isolation Forest + a voting ensemble; unknown-attack test; single-flow speed. **Ship XGBoost.** **6 tests.**
5. **Live detector** (`detect_v2.py`, `detect_core.py`, `window_sensitivity.py`): **parallel workers** (capture → predict → log) so a slow disk write never delays a prediction; alert shows attacker IP + prediction ms + detection delay; reads a live interface **or** a `.pcap`; window-sensitivity test. **5 tests.**
6. **Docs + demo:** `PIPELINE_V2.md`, this README, `pipeline_v2.png`, `DEMO_COMMANDS_V2.md`, updated slides.

### The v2 architecture
```
 ATTACKER VM                          VICTIM VM (Mint) 10.10.10.2, enp0s8
 10.10.10.1 = attacker   labnet       ┌───────────────┴───────────────┐
 10.10.10.3 = innocent  --------->     ▼                               ▼
                               HUMAN VIEW                       MACHINE VIEW
                        dumpcap → SSH → Windows Wireshark   NFStream + RST/FIN plugin
                                                              → features_v2 (shared)
                                                              → XGBoost in RAM (NumPy row)
                                                              → parallel: predict | log
                                                              → ALERT: time | ATTACKER IP |
                                                                victim:port | type | conf |
                                                                predict ms | delay s
                                                              → alerts.csv + incidents.csv
```

---

## 12. Results

> **Read 12.0 first.** The near-100% scores in 12.1–12.4 are **history** — they came from testing on attack settings we had already trained on, so the test set nearly repeated training. They are kept here because the project's whole credibility rests on having *found and fixed* that. The honest, current numbers are in **12.5 (hybrid)** and **12.6 (v5 real traffic)**.

### 12.0 Honest headline (current — the numbers to quote)
| Metric | Value | Source |
|---|---|---|
| Hybrid (ML + behaviour rules) **macro-F1** | **0.948** | `results/rules_vs_ml.csv` |
| Hybrid **detection rate** (attack caught) | **0.989** | `results/rules_vs_ml.csv` |
| Hybrid **false-alarm rate** | **0.001** | `results/rules_vs_ml.csv` |
| ML-only macro-F1 / detection | 0.797 / 0.941 | `results/rules_vs_ml.csv` |
| Rules-only macro-F1 / detection | 0.412 / 0.802 | `results/rules_vs_ml.csv` |
| **v5 specificity on real internet browsing** | **0.97** (up from ~0.19) | v5 retrain |
| v5 lab detection | 0.966 | v5 retrain |
| Dataset | `all_flows_v4.csv` = **37,388 flows, 7 classes** | repo |
| Tests | **43** passing | `tests/` |

> **⚠️ `results/model_comparison.csv` is a trap.** Every model in it scores **1.0**. That is the *leaked* easy split (test ≈ train), not real performance. Do **not** quote it as the result — it is kept only to document the mistake. Quote 12.0 instead.

The hybrid beats ML-alone because two attack patterns (a closed-port flood that looks like a scan; an unknown brute force) **are not distinguishable from a single flow** — only a per-source behaviour window over 10 s separates them. This is the project's core finding.

### 12.1 v1 (first review) — *history, the "fake 100%"*
- Dataset: round 1 + round 2 + extra normal (~2,300 flows/round).
- **Accuracy 99.8%** (2,327 / 2,331) on the unseen round 2. 3 normal logins flagged as brute force; 1 scan flow missed of 1,002.
- Live: all three attacks alerted correctly; ~60 ms/flow in the VM.

### 12.2 v2 model comparison — *history (this is the leaked split; see the ⚠️ above)*
Test = held-out round 6, 2,735 flows:
| Model | Macro-F1 | Attack recall | False alarm | Speed/flow |
|---|---|---|---|---|
| Logistic Regression | 0.996 | 1.00 | 0.22% | 0.40 ms |
| Random Forest | 1.000 | 1.00 | 0% | 59 ms (too slow for live) |
| **XGBoost (shipped)** | 1.000 | 1.00 | 0% | **0.67 ms** |
| MLP | 1.000 | 1.00 | 0% | 0.54 ms |
| Voting ensemble | 1.000 | 1.00 | 0% | 62 ms |
| Isolation Forest (unsupervised, normal-only) | — | **0.74** | 0.67% | 20.8 ms |

- **Unknown-attack test:** trained **without** SYN flood, RF and XGBoost still flagged **100%** of unseen SYN-flood flows as *some* attack.
- **We ship XGBoost** — a documented choice: among the models tied near F1 = 1.0 it is both fast (< 1 ms) and explainable; Random Forest at 59 ms is too slow, MLP is a black box.
- **Honest reading:** four models tie near 100% because all rounds share the same attack settings, so round 6 nearly repeats training — real but not a hard test. The most realistic result is **Isolation Forest**: never shown an attack, it caught **74%** of them (ROC-AUC 0.993) at 0.67% false alarms.

### 12.3 v2 window-size sensitivity (answers remark (i))
Re-reading the pcaps with different idle timeouts (behaviour window fixed at 10 s; rounds 3,4 train, 6 test):

| idle timeout | flows | macro-F1 |
|---|---|---|
| 2 s | 8,456 | 1.0000 |
| **5 s (chosen)** | 7,955 | 1.0000 |
| 10 s | 7,938 | 0.9959 |
| 30 s | 7,938 | 0.9959 |

**5 s is the best balance:** top accuracy, sensible flow count, fast alerts.

### 12.4 v2 live run (measured in the VM)
- Alerts for scan, SYN flood and brute force, all **from `10.10.10.1`**; the innocent `10.10.10.3` was never flagged.
- **Detection delay 0.07–0.37 s** (the RST/FIN plugin ends scan/flood flows at once).
- **~7.5 ms/flow** in the VM (vs 0.67 ms on the Windows host). Parallel workers lost no flows during the SYN flood.
- Alert example: `[ALERT] SCAN from 10.10.10.1 -> 10.10.10.2:443 | conf 0.999 | predict 7ms | delay 0.24s`.

### 12.5 v3 + hybrid (the honest result) — `results/rules_vs_ml.csv`, `results/shared_eval.json`
Once the test used **attack settings never seen in training**, ML-alone dropped to macro-F1 **0.797** and exposed two failures: a closed-port flood classified as a scan, and an unknown brute force missed. Adding **per-source behaviour thresholds over a 10 s window** (ports touched, half-open connections) that override the ML fixed both.

| Approach | Macro-F1 | Detection | False alarm |
|---|---|---|---|
| Rules only | 0.412 | 0.802 | — |
| ML only | 0.797 | 0.941 | — |
| **Hybrid (shipped)** | **0.948** | **0.989** | **0.001** |

Validated across **5 seeds** with Wilson confidence intervals (`results/shared_eval.json`).

### 12.6 v4 / v5 (7 classes + real-traffic specificity) — model of record
- **v4:** 7 classes (normal, scan, synflood, bruteforce, slowloris, udpflood, webattack), `all_flows_v4.csv` = **37,388 flows**. Honest caveat: a couple of attack types still memorise (nearest-neighbour distance ≈ 0) — recorded, not hidden.
- **v5:** on **real internet browsing**, v4 raised false alarms everywhere — specificity ~**0.19**. Retraining `normal` on real browsing captures (`real_benign_train_flows.csv` 4,972 flows; holdout `real_benign_holdout_flows.csv` 2,300) and re-grounding the thresholds lifted specificity to **0.97**, with lab detection **0.966**. This is the current model (`models/best_xgb.json` + `best_meta.json`, 22 features).
- **Still unproven:** real-*attack* sensitivity on the public internet. We only attack our own lab (section 5.5 legal limits), so we have never measured how well it catches a *real* attack in the wild. Section 16.

---

## 13. How to run everything

### 13.1 Live demo (v2) — full runbook in `presentation/DEMO_COMMANDS_V2.md`
Terminals: **T1** attacker (`ssh -p 2223`), **T2** Wireshark (Windows cmd), **T3** Mint (`ssh -p 2222`).

**If the VMs rebooted**, re-add the innocent user on T1: `sudo ip addr add 10.10.10.3/24 dev enp0s8`.

1. **Human view (T2, Windows cmd):**
   `ssh -p 2222 prathamesh@127.0.0.1 "dumpcap -i enp0s8 -q -w -" | "C:\Users\Asus\Desktop\Wireshark\Wireshark.exe" -k -i -` (type the Mint password within 1 min).
2. **Detector (T3, Mint):** `sudo ~/nids-env/bin/python ~/cybersentinel/v2/detect_v2.py enp0s8`
3. **Attacks (T1, attacker):**
   ```bash
   cd ~ && ./innocent.sh 300 > /tmp/i.log 2>&1 &
   nmap -p 1-200 10.10.10.2
   sudo timeout 5 hping3 -S -p 80 -i u10000 10.10.10.2
   hydra -l victim -P ~/pw.txt -t 4 -f ssh://10.10.10.2
   ```
4. **Stop:** Ctrl+C in T3 (prints the incident summary); `pkill -f innocent.sh` in T1.
5. **Fallback if the VM lags:** replay a saved capture — `~/nids-env/bin/python ~/cybersentinel/v2/detect_v2.py ~/cybersentinel/data/pcap/round6.pcap`.

### 13.2 Re-run the v2 analysis on Windows (no VM)
```
cd cybersentinel_code\v2
python -m pytest -q            # 43 tests
python run_phase3.py          # EDA + feature selection -> results/
python train_models.py        # 5 models + ensemble -> results/model_comparison.csv (the LEAKED split — see 12.0 ⚠️)
python behaviour_rules.py     # the HONEST hybrid vs ML vs rules comparison -> results/rules_vs_ml.csv
python shared_eval.py         # 5-seed eval + Wilson CIs -> results/shared_eval.json
```
> Replaying alerts with **no VM** (what a teammate building the website does): use `detect_core.replay(df)` on any saved flow CSV — see `docs/PROJECT_BIBLE.md` §11.

### 13.3 Record a new round in the VM
T3 (Mint): `dumpcap -i enp0s8 -w ~/cybersentinel/data/pcap/roundN.pcap`
T1 (attacker): `./innocent.sh 900 >/tmp/i.log 2>&1 &` then `./run_round.sh N`, then copy the log:
`scp ~/roundN_attack_log.csv prathamesh@10.10.10.2:~/cybersentinel/data/logs/v2_roundN_attack_log.csv`
T3: Ctrl+C, then `~/nids-env/bin/python ~/cybersentinel/v2/extract_flows.py N`.

---

## 14. All project files

### 14.1 v2 code (`cybersentinel_code/v2/`)
| File | What it does |
|---|---|
| `features_v2.py` | The 66 features + 10-s window tracker + labelling. **Shared by training and live.** |
| `plugins.py` | `EndOnRstFin` — ends a flow at once on RST / on FIN from both sides. |
| `dataset.py` | Turns a flow table into the labelled training table + attack-window sanity check. |
| `extract_flows.py` | (VM) pcap → labelled CSV with 66 features. |
| `check_nfstream.py` | (VM) checks our feature names against the real NFStream. |
| `select_features.py`, `run_phase3.py` | EDA + feature selection (constant → correlated → mutual information → F1-vs-k). |
| `train_lib.py`, `train_models.py` | Train and compare 5 models + ensemble; unknown-attack test; speed; best model. |
| `detect_core.py` | Predict → alert → incident logic (testable, **no NFStream**). Has `replay(df)` — how the website runs with no VM. |
| `detect_v2.py` | (VM) the parallel live/pcap detector; applies the behaviour-rule override. |
| `behaviour_rules.py` | The per-source 10-s behaviour thresholds + the **honest** hybrid-vs-ML-vs-rules comparison → `results/rules_vs_ml.csv`. |
| `reselect_v3.py`, `eval_unseen.py` | v3 unseen-settings re-selection and evaluation. |
| `extract_v4.py`, `build_v5.py` | Build the v4 7-class dataset and the v5 real-traffic retrain. |
| `shared_eval.py` | 5-seed evaluation with Wilson confidence intervals → `results/shared_eval.json`. |
| `window_sensitivity.py` | (VM) the window-size test. |
| `make_eda_report.py` | Builds the ydata-profiling HTML report. |
| `tests/` | **43 tests**: `test_features_v2.py`, `test_dataset.py`, `test_select.py`, `test_train.py`, `test_detect.py`, `test_flowlog.py`, `test_v5_acceptance.py`. |
| `results/` | **Honest:** `rules_vs_ml.csv`, `shared_eval.json`, `unseen_eval.{csv,json}`, `rigor_report.json`, `confusion_unseen.png`. **Trap (leaked split — see 12.0 ⚠️):** `model_comparison.csv`. Plus `selected_features*.json`, `unknown_attack_test.json`, `confusion_best.png`, `eda/` plots, live `alerts.csv` / `incidents.csv`. |
| `models/` | `best_xgb.json`, `best_meta.json` (the shipped v5 model + its 22 features and 7 classes). |
| `data/flows/` | `all_flows_v4.csv` (**37,388 flows, 7 classes — the dataset of record**), `all_flows_v3.csv`, `all_flows_clean.csv`, `all_flows.csv`, `real_benign_train_flows.csv` (4,972), `real_benign_holdout_flows.csv` (2,300), and raw `round3.csv … round10.csv`. |

### 14.2 v1 code (`cybersentinel_code/`)
`capture.py`, `features.py`, `train.py`, `detect.py`, and `attacker/run_round.sh`, `attacker/run_normal.sh`. In the VM, v2 also uses `attacker/innocent.sh`.

### 14.3 Documents (`docs/` at the repo root)
- **`docs/PROJECT_BIBLE.md`** — the complete context hand-off (evolution, every dataset/results CSV, architecture, website scope, agentic-AI spec, VM constraint). **Start here for the website build.**
- **`docs/HONEST_REPORT.md`** — the authoritative narrative of the fake-100% diagnosis and every fix, plus the v5 update.
- `docs/PIPELINE_V2.md` (v2 design), `docs/TEAMMATE_CLAUDE_PROMPT.md` (the review remarks), `docs/COMPONENT_STRINGS.md`, `docs/CyberSentinel_AI_Synopsis_Justified.docx` (original synopsis), `docs/IDS_ML_DL_Literature_Survey.docx`.
- `presentation/` (slides, `DEMO_COMMANDS_V2.md`, `pipeline_v2.png`, script, labs, SRS) and `research_md/` (the IDS papers by methodology, see `research_md/GROUPING_ANALYSIS.md`).
- *(The full session-by-session log `Claude_sessions.md` lives in the local workspace, not this repo; its story is distilled into `docs/HONEST_REPORT.md` and `docs/PROJECT_BIBLE.md`.)*

---

## 15. Problems we hit and how we solved them

| Problem | Cause | Fix |
|---|---|---|
| C: drive low on space | Old Mint attempts on C: | Moved to D:; the real VM was already on D: |
| VM "Inaccessible" / "No bootable medium" | Folder renamed; a VM created with **New** instead of **Add** | Used **Machine → Add** on the real `.vbox` |
| VMs very slow | VirtualBox runs in slow "NEM" mode over Windows Hyper-V; low free RAM | Closed heavy apps; reduced VM RAM. Did **not** turn off Hyper-V (`bcdedit`) — a boot change can trigger a BitLocker recovery prompt and we don't have the key |
| **Mint VM crashed; Caps Lock blinked** | Low RAM + slow mode → Linux kernel panic (VirtualBox passes the blink to the real keyboard) | **Not hacking, no hardware harm.** VirtualBox → Stop → Power Off, restart, wait 2–3 min. Keep fewer apps open |
| Live Wireshark stayed empty | SSH password wasn't typed in time (prompt hidden behind Wireshark) | Click the cmd window and type the Mint password within ~1 min |
| `dpkg-reconfigure` swallowed the next command | Two commands pasted together; the `[More]` prompt ate the second line | Run commands **one at a time** |
| Too few normal flows in v1 | Normal traffic is slow by design | Added a 10-min normal session (v1) and the innocent user during attacks (v2) |
| Scan alert came ~4 min late (v1) | NFStream only closes idle flows when new packets arrive; the network was silent | Keep background traffic; in v2 the RST/FIN plugin ends scan flows at once |
| `round5.pcap` overwritten by a short capture | A second recording wrote to the same filename | The `round5.csv` was already saved, so the dataset is intact; the sensitivity test uses rounds 3,4,6 pcaps |
| ydata-profiling wouldn't import | Python 3.13 venv has no `pkg_resources`; newest setuptools removed it | Installed `setuptools<80` in a **throwaway** venv (main Python untouched) |

---

## 16. Limitations (current, v5 — stated openly)

- **Real-attack sensitivity is UNPROVEN.** We only ever attack our own lab (section 5.5 legal limits), so we have measured detection on *lab* attacks (0.966) but never on a *real* attack on the public internet. We do not claim real-world sensitivity.
- **A couple of attack types still memorise** (v4): nearest-neighbour distance ≈ 0 for some udpflood/synflood flows, so those scores flatter the model. Recorded honestly, not hidden.
- **Specificity was the big weakness** before v5 (~0.19 on real browsing). v5 fixes it to ~0.97, but that holds for the kinds of real traffic we captured; unusual legitimate traffic could still raise false alarms.
- A **spoofed** source IP (`hping3 --rand-source`) cannot be traced by any packet-based system — the alert names the wrong attacker. We state this openly.
- Prediction is ~7.5 ms/flow in the slow VM (0.67 ms on the host). The labelling rule assumes a fixed attacker IP and VM clocks within 5 s.
- **No blocking / no automated response** — the system detects and alerts only. The planned **agentic-AI triage** keeps a human in the loop by design (approve before any action); it never takes destructive action itself.
- NFStream (the capture engine) runs **only in the Linux VM**, not on Windows — the one hard constraint for live capture. The website dev/demo works without a VM via replay (`detect_core.replay`).

---

## 17. Next steps

**Done since the first review** (kept here to show the arc):
- ✅ Varied attack settings and tested on **unseen settings** (v3) — the biggest honest improvement.
- ✅ Added more attacks: **slowloris, UDP flood, web/app attacks** (v4, 7 classes).
- ✅ Ran on **real browsing traffic** and fixed the false alarms (v5, specificity 0.19 → 0.97).
- ✅ Behaviour-rule **hybrid** (the Suricata-style per-source thresholds) — macro-F1 0.948.

**In progress / planned:**
1. **Live website** — user sends live packets → reflected in the terminal *and* the UI; a separate **recorded-flows / simulation page**; covers both sensitivity and specificity. (Current task — see `docs/PROJECT_BIBLE.md` §11.)
2. **Agentic AI alert triage** — a tool-calling agent (get_incident / query_flows / explain_flow) that proposes a severity and recommendation, with a **human approve** button and guardrails (no destructive actions, grounded-only, graceful no-API-key fallback). Required for the presentation.
3. **Measure real-attack sensitivity** safely (the open honest gap) — e.g. authorised red-team traffic into the lab from more varied sources.
4. Explain each alert with **SHAP** (which features caused it).
5. Offline comparison: run the **real Java CICFlowMeter** on our saved pcaps and compare its features with NFStream's.

---

## 18. Rebuilding the lab from scratch

> You only need this if you want to **capture new traffic**. For the ML/DL methodologies, just use `all_flows_v4.csv` (START-HERE section C) — no VMs required.

> **VirtualBox or VMware** both work; the guest is **Linux Mint 22.2**. The steps below show VirtualBox. On **VMware**: create/clone the two VMs and put their second adapter on the same **host-only / LAN-segment** network (the equivalent of VirtualBox's Internal Network `labnet`); SSH straight to each VM's IP instead of using port-forwards.

> Scripts copied from Windows may have Windows line endings. On Linux: `sed -i 's/\r$//' file.sh` before running.

**1. Victim VM (Linux Mint 22.2 in VirtualBox, stored on D:)**
```bash
sudo apt update
sudo apt install -y python3-venv nmap openssh-server apache2 wireshark-common
python3 -m venv ~/nids-env
~/nids-env/bin/pip install nfstream pandas xgboost-cpu scikit-learn
sudo systemctl enable --now ssh apache2
sudo useradd -m victim && echo 'victim:Summer2024' | sudo chpasswd
sudo usermod -aG wireshark prathamesh          # capture without sudo (log out/in after)
mkdir -p ~/cybersentinel/v2 ~/cybersentinel/data/{pcap,logs,flows}
```
**2. Private network** – VM powered off: Settings → Network → Adapter 2 → Enable → *Internal Network* `labnet`. RAM 4096 MB.
**3. Attacker VM** – clone the victim → `Attacker`, **new MAC addresses**, **linked clone**, RAM 2048 MB.
**4. Fixed IPs** (`enp0s8`)
```bash
# victim
sudo nmcli con add type ethernet ifname enp0s8 con-name labnet ipv4.method manual ipv4.addresses 10.10.10.2/24 ipv6.method disabled
sudo nmcli con up labnet
# attacker
sudo nmcli con add type ethernet ifname enp0s8 con-name labnet ipv4.method manual ipv4.addresses 10.10.10.1/24 ipv6.method disabled
sudo nmcli con up labnet
sudo hostnamectl set-hostname attacker
```
**5. Attacker tools and files**
```bash
sudo apt install -y hydra hping3 sshpass curl openssh-server
{ for i in $(seq 1 150); do echo "pass$i"; done; echo Summer2024; } > ~/pw.txt
chmod +x ~/run_round.sh ~/run_normal.sh ~/innocent.sh   # copy these scripts first
```
**6. SSH from Windows** (VMs off; in cmd, without `&`)
```
"C:\Program Files\Oracle\VirtualBox\VBoxManage.exe" modifyvm "LINUXMINT-OS" --natpf1 "ssh,tcp,127.0.0.1,2222,,22"
"C:\Program Files\Oracle\VirtualBox\VBoxManage.exe" modifyvm "Attacker" --natpf1 "ssh,tcp,127.0.0.1,2223,,22"
```
**7. Copy v2 code into the VM** (from Windows): `scp -P 2222 cybersentinel_code/v2/*.py prathamesh@127.0.0.1:~/cybersentinel/v2/` and the `models/` folder.
**8. Record, extract, detect** — see section 13.3 and 13.1.

---

## 19. Where everything is

> All paths are **relative to this repository's root** (the folder that holds this README).

| What | Location |
|---|---|
| **Complete context hand-off (start here)** | `docs/PROJECT_BIBLE.md` |
| **Honest narrative (fake-100% → fixes → v5)** | `docs/HONEST_REPORT.md` |
| This README | `README.md` |
| v2 design | `docs/PIPELINE_V2.md` |
| Review remarks | `docs/TEAMMATE_CLAUDE_PROMPT.md` |
| Original synopsis + literature-survey doc | `docs/` |
| IDS research papers (grouped MD + analysis) | `research_md/` (`GROUPING_ANALYSIS.md`) |
| Code, tests, results, models, data | `cybersentinel_code/v2/` |
| **Dataset of record (37,388 flows, 7 classes)** | `cybersentinel_code/v2/data/flows/all_flows_v4.csv` (+ v3/clean/per-round CSVs and the `real_benign_*` captures) |
| Honest results | `cybersentinel_code/v2/results/rules_vs_ml.csv`, `shared_eval.json`, `unseen_eval.*` |
| Shipped v5 model | `cybersentinel_code/v2/models/best_xgb.json` + `best_meta.json` |
| v1 code backups | `cybersentinel_code/` |
| Architecture image, demo runbook, slides/SRS | `presentation/` (`pipeline_v2.png`, `DEMO_COMMANDS_V2.md`) |
| Sample live capture | `data/labnet.pcap` |
| Running project + data | Inside the victim VM: `~/cybersentinel/` and `~/cybersentinel/v2/` |
| VM files | `D:\Linux_mint\LINUXMINT-OS\`, `D:\Linux_mint\Attacker\` |
