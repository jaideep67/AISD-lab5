# CyberSentinel AI — Shared Architecture & Integration Contract

**Document Status:** Authoritative Build Contract (Agent 1 — Project Architect)  
**Repository:** `c:\Users\nilak\Downloads\AISD Project\Network_Intrusion_AISD`  
**References:** [`docs/PROJECT_BIBLE.md`](docs/PROJECT_BIBLE.md), [`docs/HONEST_REPORT.md`](docs/HONEST_REPORT.md), [`docs/COMPONENT_STRINGS.md`](docs/COMPONENT_STRINGS.md)

---

## 0. Hard Invariants & Verified Baseline Findings

1. **`cybersentinel_code/v2/` is READ-ONLY.** No agent may modify any detection code, dataset, trained model, or historical result inside `cybersentinel_code/v2/`.
2. **Verified Toolchain (observed on this host):**
   - Python: `py -3.11` (`Python 3.11.9`) with `fastapi 0.141.1`, `uvicorn 0.53.0`, `websockets 16.0`, `pydantic 2.13.4`, `httpx 0.28.1`, `xgboost 3.2.0`, `scikit-learn 1.9.1`, `pandas 3.0.6`, `numpy 2.4.6`, `pytest 9.1.1`, `pytest-asyncio 1.4.0`, `google-genai 2.8.0`, `groq 1.4.0`.
   - Node.js / npm: `node v25.9.0`, `npm 11.12.1`.
3. **Verified `detect_core.replay(df)` Behavior (Critical Architectural Finding):**
   - `detect_core.replay(df)` runs **ML-only** (`predict_row`) and does **NOT** invoke `detect_core.rule_label(row)`. It also skips rows with `if label == NORMAL: continue`, so post-processing `replay(df)` output cannot recover flows where XGBoost predicted `normal` but a behaviour rule fires.
   - By contrast, the live detector (`detect_v2.py`) and v5 acceptance tests (`behaviour_rules.hybrid_predict`) apply the **Hybrid** override: `rl = detect_core.rule_label(row); if rl != detect_core.NORMAL: label = rl`.
   - **Verified numbers on `all_flows_v4.csv` (`test_unseen` split, `n = 8,995`, ground-truth attacks = `2,819`):**
     - `detect_core.replay(df)` (ML-only): **2,223 alerts** (`synflood: 677`, `scan: 1,162`, `bruteforce: 101`, `slowloris: 152`, `udpflood: 118`, `webattack: 13`). On Round 10 alone (`1,242 synflood, 303 scan, 38 bruteforce, 1,539 normal`), `detect_core.replay(df)` emits `1,002` alerts with **`0` synflood** (`scan: 963, bruteforce: 35, slowloris: 4`).
     - Hybrid (`predict_row` + `rule_label` override, matching `detect_v2.py`): **2,728 alerts** (`synflood: 1,724`, `scan: 621`, `bruteforce: 101`, `slowloris: 151`, `udpflood: 118`, `webattack: 13`). Round 10 synflood recovers from `0` to `1,046`.
   - **Verified numbers on `real_benign_holdout_flows.csv` (`n = 2,300`, 29 columns):**
     - Both `detect_core.replay(df)` and Hybrid produce **65 alerts** (`0` `rule_label` fires), specificity = **0.9717 (97.17%)**.
     - Schema note: `real_benign_holdout_flows.csv` and `real_benign_train_flows.csv` contain `src_ip, src_port, dst_ip, dst_port`, the **22 model features**, `pred_label, confidence, label` — they do **NOT** have `bidirectional_first_seen_ms` or `bidirectional_last_seen_ms`. Pacing logic MUST fall back to fixed cadence when timestamps are absent.
   - **Contract decision:** Simulation & Simulated-Live support `mode: "hybrid" | "ml_only"` (default `"hybrid"` to match live `detect_v2.py`).
     - When `mode == "ml_only"`, call `detect_core.replay(df)` directly.
     - When `mode == "hybrid"`, compose the exact `detect_core` primitives (`load_model`, `predict_row`, `rule_label`, `make_alert`, `IncidentTracker`) identically to `detect_v2.py` without modifying `detect_core.py`.
4. **Verified Metrics Only:** `cybersentinel_code/v2/results/model_comparison.csv` (all 1.0) MUST NEVER be presented as real performance; it is served ONLY as the explicit "trap / fake ceiling" dataset with `is_trap: true`.

---

## 1. Exact Directory Structure

```text
Network_Intrusion_AISD/
├── ARCHITECTURE_CONTRACT.md               # This contract (Agent 1)
├── README_RUN.md                          # Unified dev & demo-day runbook (Agent 7)
├── cybersentinel_code/                    # READ-ONLY (never modified)
│   └── v2/
│       ├── detect_core.py
│       ├── features_v2.py
│       ├── behaviour_rules.py
│       ├── models/                        # v5 model of record (best_xgb.json, best_meta.json)
│       ├── data/flows/                    # all_flows_v4.csv, real_benign_holdout_flows.csv, etc.
│       └── results/                       # rules_vs_ml.csv, shared_eval.json, *.png, eda/*.png
├── backend/                               # FastAPI bridge & AI triage server
│   ├── requirements.txt
│   ├── .env.example
│   ├── vm_alert_forwarder.py              # Standalone Mint VM -> Bridge POST forwarder (Agent 2)
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py                        # FastAPI entrypoint, CORS, routers, lifespan
│   │   ├── core/
│   │   │   ├── __init__.py
│   │   │   ├── config.py                  # Settings & env vars
│   │   │   ├── v2_bridge.py               # Single sys.path bridge to cybersentinel_code/v2/
│   │   │   ├── schemas.py                 # Pydantic v2 request/response/WS contracts
│   │   │   ├── state.py                   # Thread/async-safe runtime state & ring buffers
│   │   │   └── ws_manager.py              # WebSocket ConnectionManager + /ws/alerts route
│   │   ├── routers/
│   │   │   ├── __init__.py
│   │   │   ├── health.py                  # GET /api/health
│   │   │   ├── live.py                    # /api/live/*
│   │   │   ├── simulation.py              # /api/simulation/*
│   │   │   ├── analytics.py               # /api/analytics/*
│   │   │   └── agent.py                   # /api/agent/*
│   │   └── services/
│   │       ├── __init__.py
│   │       ├── live_service.py            # Simulated-live & VM-ingest orchestrator
│   │       ├── simulation_service.py      # Replay controller (detect_core.replay + hybrid)
│   │       ├── analytics_service.py       # Verified CSV/JSON/PNG loader
│   │       ├── agent_tools.py             # get_incident, query_flows, explain_flow
│   │       └── agent_service.py           # Triage loop, guardrails, no-key fallback, audit log
│   └── tests/
│       ├── __init__.py
│       ├── conftest.py
│       ├── test_live_and_ws.py
│       ├── test_simulation.py
│       ├── test_analytics.py
│       └── test_agent.py
└── frontend/                              # React + Vite + Tailwind + Recharts + Lucide
    ├── package.json
    ├── vite.config.js                     # Proxies /api and /ws to http://127.0.0.1:8000
    ├── index.html
    ├── postcss.config.js
    ├── tailwind.config.js
    └── src/
        ├── index.css
        ├── main.jsx
        ├── App.jsx
        ├── lib/
        │   ├── api.js                     # Typed fetch wrappers for all /api/* endpoints
        │   ├── ws.js                      # Reconnecting WebSocket client for /ws/alerts
        │   └── types.js                   # JSDoc / constants / class color & severity maps
        ├── components/
        │   ├── Navbar.jsx
        │   ├── StatusBadge.jsx
        │   ├── StatCard.jsx
        │   ├── TerminalPanel.jsx          # Monospace terminal echoing exact alert_text lines
        │   ├── AlertFeed.jsx              # Streaming alert cards + Inspect/Triage trigger
        │   ├── IncidentTable.jsx          # Per-attacker IP summary table
        │   ├── ConfusionMatrixCard.jsx    # Verified confusion matrices & EDA figures
        │   ├── HonestLimitsPanel.jsx      # §9 honest limits & trap warning banner
        │   ├── ModelComparisonChart.jsx   # Rules vs ML vs Hybrid + CI visualization
        │   ├── TriageCard.jsx             # Agentic triage output + Approve/Dismiss HITL
        │   └── AuditLogTable.jsx          # Persisted human decisions & mock block-rules
        └── pages/
            ├── LivePage.jsx
            ├── SimulationPage.jsx
            ├── AnalyticsPage.jsx
            └── TriagePage.jsx
```

---

## 2. Python Import Path Strategy

`cybersentinel_code/v2/detect_core.py` executes `import features_v2 as fv`, and `behaviour_rules.py` executes `import shared_eval as se` and `from detect_core import ...` as flat top-level imports. Therefore, `cybersentinel_code/v2/` **must** be added to `sys.path` rather than imported as a package.

All backend modules MUST obtain v2 modules exclusively via `backend/app/core/v2_bridge.py`:

```python
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[3]        # Network_Intrusion_AISD/
V2_DIR = REPO_ROOT / "cybersentinel_code" / "v2"
DATA_FLOWS_DIR = V2_DIR / "data" / "flows"
MODELS_DIR = V2_DIR / "models"
RESULTS_DIR = V2_DIR / "results"
EDA_RESULTS_DIR = RESULTS_DIR / "eda"

def ensure_v2_on_path() -> Path:
    v2_str = str(V2_DIR)
    if v2_str not in sys.path:
        sys.path.insert(0, v2_str)
    return V2_DIR

ensure_v2_on_path()
import detect_core      # noqa: E402
import features_v2      # noqa: E402
import behaviour_rules  # noqa: E402
```

**Working-directory invariance:** `uvicorn app.main:app` run from `backend/` works cleanly because `detect_core.load_model()` defaults `models_dir` to `os.path.join(HERE, "models")`, which resolves to `cybersentinel_code/v2/models/`.

---

## 3. Alert JSON Contract & WebSocket Envelope

### 3.1 Canonical Alert JSON (Locked — Phase 5 / `detect_core.make_alert`)

Every alert emitted by `/api/live/*`, `/api/simulation/*`, and `/ws/alerts` MUST conform strictly to these 8 keys:

```json
{
  "time": "14:03:21",
  "attacker_ip": "10.10.10.1",
  "victim_ip": "10.10.10.2",
  "dst_port": 22,
  "label": "scan",
  "confidence": 0.983,
  "predict_ms": 0.67,
  "delay_s": 1.2
}
```

- `label`: one of `["bruteforce", "scan", "slowloris", "synflood", "udpflood", "webattack"]` (never `"normal"`).
- `delay_s`: `0.0` in simulation/replay; live delay in seconds during VM/simulated-live capture.
- **Terminal Line Format:** Always generated by `detect_core.alert_text(alert)`:
  ```text
  14:03:21  [ALERT] SCAN       from 10.10.10.1 -> 10.10.10.2:22  | conf 0.983 | predict 0.67ms | delay 1.2s
  ```

### 3.2 WebSocket Envelope (`/ws/alerts`)

Every frame sent over `/ws/alerts` uses this envelope:

```json
{
  "type": "alert",
  "source": "simulated_live",
  "alert": {
    "time": "14:03:21",
    "attacker_ip": "10.10.10.1",
    "victim_ip": "10.10.10.2",
    "dst_port": 22,
    "label": "scan",
    "confidence": 0.983,
    "predict_ms": 0.67,
    "delay_s": 1.2
  },
  "terminal_line": "14:03:21  [ALERT] SCAN       from 10.10.10.1 -> 10.10.10.2:22  | conf 0.983 | predict 0.67ms | delay 1.2s",
  "stats": {
    "total_flows": 120,
    "total_alerts": 18,
    "malicious_flows": 18,
    "normal_flows": 102,
    "avg_predict_ms": 0.64
  },
  "progress": {
    "processed_flows": 120,
    "total_flows": 2300,
    "percent": 5.22,
    "state": "running"
  },
  "incidents": [
    {
      "attacker_ip": "10.10.10.1",
      "first_seen": "14:03:10",
      "last_seen": "14:03:21",
      "attacks": "scan,synflood",
      "flows": 18,
      "distinct_ports": 52,
      "victims": 1
    }
  ],
  "meta": {
    "flow_id": "simlive-000120",
    "dataset": "all_flows_v4.csv",
    "mode": "hybrid",
    "rule_fired": true,
    "ml_label": "synflood",
    "interface": "enp0s8"
  }
}
```

- `type`: `"snapshot" | "alert" | "status" | "heartbeat" | "error"`
- `source`: `"simulated_live" | "live_vm" | "simulation"`
- `alert` & `terminal_line`: `null` on `"status"` / `"heartbeat"` / `"snapshot"` messages; populated on `"alert"` messages.
- `progress`: `null` when `source == "live_vm"`.
- `incidents`: direct output of `detect_core.IncidentTracker.summary()`.
- `meta`: optional auxiliary context (e.g., `flow_id` for Agentic Triage lookup); `alert` itself never carries extra keys.

---

## 4. REST API & WebSocket Specification

Base URL in dev: `http://127.0.0.1:8000` (Vite proxies `/api/*` and `/ws/*` to backend).

### 4.1 Health & System Status

#### `GET /api/health`
Response `200`:
```json
{
  "status": "ok",
  "model_loaded": true,
  "model_version": "v5",
  "features_count": 22,
  "classes": ["bruteforce", "normal", "scan", "slowloris", "synflood", "udpflood", "webattack"],
  "thresholds": {
    "scan_min_ports": 50,
    "flood_min_halfopen": 60,
    "flood_max_ports": 3
  },
  "datasets_available": ["all_flows_v4.csv", "real_benign_holdout_flows.csv", "real_benign_train_flows.csv"],
  "llm_configured": false,
  "llm_provider": "fallback_deterministic",
  "active_live_source": null,
  "active_simulation_state": "idle"
}
```

### 4.2 Live Monitoring & VM Bridge

#### `GET /api/live/status`
Response `200`:
```json
{
  "running": true,
  "source": "simulated_live",
  "scenario": "lab_attack",
  "interface": "enp0s8",
  "mode": "hybrid",
  "stats": {"total_flows": 120, "total_alerts": 18, "malicious_flows": 18, "normal_flows": 102, "avg_predict_ms": 0.64},
  "progress": {"processed_flows": 120, "total_flows": 8995, "percent": 1.33, "state": "running"},
  "vm_last_heartbeat": null
}
```

#### `POST /api/live/start-simulated`
Starts a paced fake-live stream over a repo CSV (uses `bidirectional_last_seen_ms` delta clamped to `[0.02s, 1.0s]` divided by `speed`, or fixed `1.0 / flows_per_sec` when timestamps are absent as in `real_benign_holdout_flows.csv`).
Request:
```json
{
  "scenario": "lab_attack",
  "dataset_id": "all_flows_v4.csv",
  "round_filter": 9,
  "split_filter": "test_unseen",
  "mode": "hybrid",
  "speed": 2.0,
  "flows_per_sec": 10.0,
  "max_flows": 500
}
```
- `scenario`: `"lab_attack"` (defaults to `all_flows_v4.csv`, `test_unseen`, `interface="enp0s8"`) or `"real_benign"` (defaults to `real_benign_holdout_flows.csv`, `interface="enp0s3"`).
Response `200`: same schema as `GET /api/live/status`. Returns `409` if a live stream is already running (or stops previous if `replace: true` is passed — support optional `"replace": true` default `false`).

#### `POST /api/live/stop`
Stops any active simulated-live stream or resets active VM live session. Response `200`: `LiveStatusResponse`.

#### `POST /api/live/ingest`
Ingests live alerts pushed from `backend/vm_alert_forwarder.py` inside the Mint VM (over SSH port-forward `-R 8000:127.0.0.1:8000` or `-L`).
Request:
```json
{
  "interface": "enp0s8",
  "total_flows_seen": 140,
  "alerts": [
    {
      "time": "14:03:21",
      "attacker_ip": "10.10.10.1",
      "victim_ip": "10.10.10.2",
      "dst_port": 22,
      "label": "scan",
      "confidence": 0.983,
      "predict_ms": 0.67,
      "delay_s": 1.2
    }
  ],
  "flow_features": [
    {"win_dst_ports_10s": 54, "win_half_open_10s": 2, "src2dst_bytes": 114}
  ]
}
```
- Validates each alert against the strict 8-field contract (`label != "normal"`).
- Updates `IncidentTracker`, appends `terminal_line = detect_core.alert_text(a)`, stores flow context for Agentic Triage, and broadcasts WebSocket envelopes with `source: "live_vm"`.
Response `200`: `{"accepted": 1, "total_alerts": 19, "incidents_count": 1}`.

#### `GET /api/live/incidents`
Response `200`: `{"incidents": [...], "total_incidents": 1}` (items match `IncidentTracker.summary()`).

#### `GET /api/live/alerts?limit=100`
Response `200`:
```json
{
  "alerts": [
    {
      "flow_id": "live-000001",
      "source": "simulated_live",
      "alert": { "...": "8-key Alert JSON" },
      "terminal_line": "14:03:21  [ALERT] SCAN ...",
      "rule_fired": true
    }
  ],
  "total": 18
}
```

#### `backend/vm_alert_forwarder.py` (Mint VM -> Bridge)
- Pure Python stdlib (`urllib.request`, `csv`, `json`, `time`, `argparse`) so it runs inside `~/nids-env` with zero extra installs.
- Supports `--mode tail --alerts-csv results/alerts.csv` (tails new rows written by `detect_v2.py`) and `--mode stdin` (parses `[ALERT]` lines if piped), `--bridge-url http://127.0.0.1:8000/api/live/ingest`, `--interface enp0s8`, `--batch-ms 250`.

### 4.3 Simulation / Replay Engine

#### `GET /api/simulation/datasets`
Response `200`:
```json
{
  "datasets": [
    {
      "dataset_id": "all_flows_v4.csv",
      "title": "Lab Attacks + Scripted Normal (all_flows_v4.csv)",
      "rows": 37388,
      "rounds": [3, 4, 5, 6, 7, 8, 9, 10, 11, 12],
      "splits": ["train", "test_unseen"],
      "has_timestamps": true,
      "recommended_filter": {"split_filter": "test_unseen"},
      "description": "Master 7-class dataset; test_unseen (rounds 9, 10, 12 = 8,995 flows) evaluates unseen attack settings."
    },
    {
      "dataset_id": "real_benign_holdout_flows.csv",
      "title": "Real Internet Benign Holdout (real_benign_holdout_flows.csv)",
      "rows": 2300,
      "rounds": [],
      "splits": [],
      "has_timestamps": false,
      "recommended_filter": {},
      "description": "Held-out real browsing capture on enp0s3; demonstrates v5 97.17% specificity."
    }
  ]
}
```

#### `POST /api/simulation/start`
Request:
```json
{
  "dataset_id": "all_flows_v4.csv",
  "split_filter": "test_unseen",
  "round_filter": null,
  "mode": "hybrid",
  "speed": 10.0,
  "max_flows": 1000
}
```
- `mode`: `"hybrid"` (default, `predict_row` + `rule_label` override) or `"ml_only"` (runs `detect_core.replay(df)` directly and streams resulting alerts + summary).
- `speed`: multiplier (`1.0`, `2.0`, `5.0`, `10.0`, `0` = max speed / batch burst).
Response `200`: `SimulationStatusResponse`.

#### `POST /api/simulation/pause` · `POST /api/simulation/resume` · `POST /api/simulation/stop`
Control the active simulation state machine (`idle -> running <-> paused -> completed/stopped`). Each returns `200` `SimulationStatusResponse` (`409` if invalid state transition).

#### `GET /api/simulation/status`
Response `200`:
```json
{
  "state": "running",
  "dataset_id": "all_flows_v4.csv",
  "mode": "hybrid",
  "speed": 10.0,
  "stats": {"total_flows": 450, "total_alerts": 112, "malicious_flows": 112, "normal_flows": 338, "avg_predict_ms": 0.59},
  "progress": {"processed_flows": 450, "total_flows": 1000, "percent": 45.0, "state": "running"},
  "incidents": []
}
```

### 4.4 Dataset & Model Analytics

All endpoints read directly from `cybersentinel_code/v2/results/`, `models/best_meta.json`, and dataset summaries (no hardcoded/invented numbers).

#### `GET /api/analytics/summary`
Returns verified project metrics and honest limits:
- Model metadata (`models/best_meta.json`: 22 features, 7 classes, v5 XGBoost).
- Dataset breakdown (`all_flows_v4.csv` 37,388 rows, train 28,393 / test_unseen 8,995, class counts; `real_benign_holdout_flows.csv` 2,300 rows).
- v4 → v5 headline comparison (Real-traffic specificity `~0.19 -> 0.9717`, Lab detection `0.986 -> 0.9656`, Lab false-alarm `0.0005 -> 0.0011`).
- Evolution story stages (`v1 trap`, `v2/v3 unseen settings`, `hybrid rule fix`, `v4 7-class + memorization caveat`, `v5 real-traffic specificity fix`).
- Honest limits list (the 8 measured limits from `HONEST_REPORT.md` §4 & `PROJECT_BIBLE.md` §9).

#### `GET /api/analytics/results`
Returns:
- `rules_vs_ml`: parsed rows of `results/rules_vs_ml.csv` (Rules-only `0.4121` macro-F1 vs ML-only `0.7966` vs Hybrid `0.9482` combined, plus per-round `round9`, `round10`, `round12`).
- `shared_eval`: parsed `results/shared_eval.json` (XGBoost, RandomForest, DecisionTree, LogisticRegression with 95% Wilson CIs, `NaN` serialized safely as `null`).
- `unseen_eval`: parsed `results/unseen_eval.csv` (E0–E3 experiments).
- `trap_comparison`: parsed `results/model_comparison.csv` explicitly wrapped with `{"is_trap": true, "warning": "Fake ceiling from leaked/identical-setting split — diagnosed defect, NOT real performance."}`.

#### `GET /api/analytics/features`
Returns `results/selected_features.json` (22 selected features, MI scores, `f1_by_k`, `dropped_constant`, `dropped_correlated`) + `detect_core` rule thresholds (`SCAN_MIN_PORTS=50`, `FLOOD_MIN_HALFOPEN=60`, `FLOOD_MAX_PORTS=3`).

#### `GET /api/analytics/confusion-matrix`
Returns available figure descriptors + asset URLs (`/api/analytics/assets/<filename>`).

#### `GET /api/analytics/assets/{filename}`
Serves PNG images strictly from an allowlist:
`confusion_best.png`, `confusion_unseen.png`, `class_counts.png`, `correlation_top15.png`, `f1_vs_k.png`, `mutual_info_top20.png`. Returns `404` for anything else (path-traversal safe).

### 4.5 Agentic AI Triage

#### `GET /api/agent/status`
Response `200`:
```json
{
  "framework": "custom_tool_loop",
  "llm_enabled": false,
  "provider": "deterministic_fallback",
  "tools": ["get_incident", "query_flows", "explain_flow"],
  "guardrails": [
    "No destructive or real host/firewall actions (mock block-rule logged only)",
    "Mandatory human-in-the-loop approval before logging any response",
    "Grounded strictly in verified flow/incident records (returns insufficient data if absent)",
    "Deterministic severity consistency validation against rule/ML label"
  ]
}
```

#### `GET /api/agent/alerts`
Lists recent alerts/incidents queued for triage (sourced from shared runtime alert ring buffer + optional sample seeded alerts from `test_unseen` if no stream has run yet, marked `origin: "stream" | "sample"`).

#### `POST /api/agent/investigate`
Runs the 3-tool investigation loop (`get_incident`, `query_flows`, `explain_flow`) for an alert or attacker IP.
Request:
```json
{
  "flow_id": "sim-000042",
  "attacker_ip": "10.10.10.1",
  "alert": {
    "time": "14:03:21",
    "attacker_ip": "10.10.10.1",
    "victim_ip": "10.10.10.2",
    "dst_port": 22,
    "label": "scan",
    "confidence": 0.983,
    "predict_ms": 0.67,
    "delay_s": 0.0
  }
}
```
Response `200`:
```json
{
  "investigation_id": "inv-7f3a9c10",
  "created_at": "2026-12-17T10:35:00Z",
  "attacker_ip": "10.10.10.1",
  "label": "scan",
  "severity": "high",
  "severity_validated": true,
  "provider_used": "deterministic_fallback",
  "summary": "High-volume port reconnaissance from 10.10.10.1 targeting 54 distinct ports on 10.10.10.2 within 10s.",
  "why_it_fired": "win_dst_ports_10s=54 exceeds behaviour rule threshold SCAN_MIN_PORTS=50; XGBoost confidence 0.983.",
  "recommended_action": "Apply temporary rate-limit / mock block rule for 10.10.10.1 on labnet ingress and inspect SSH/HTTP logs.",
  "mock_block_rule": "iptables -A INPUT -s 10.10.10.1 -j DROP  # MOCK ONLY (NOT EXECUTED)",
  "tool_trace": [
    {"tool": "get_incident", "input": {"attacker_ip": "10.10.10.1"}, "output": {"flows": 42, "distinct_ports": 54, "victims": 1, "attacks": "scan"}},
    {"tool": "query_flows", "input": {"src_ip": "10.10.10.1", "limit": 5}, "output": {"matched": 42, "sample_ports": [22, 80, 443, 8080, 3306]}},
    {"tool": "explain_flow", "input": {"flow_id": "sim-000042"}, "output": {"top_features": [{"feature": "win_dst_ports_10s", "value": 54.0, "normal_median": 2.0, "reason": "Exceeds SCAN_MIN_PORTS=50"}]}}
  ],
  "status": "pending_approval"
}
```

#### `POST /api/agent/decision`
Human-in-the-loop approval/dismissal. Nothing executes on host; logs decision + mock block-rule to audit log (`backend/data/triage_audit.jsonl` or in-memory + JSONL).
Request:
```json
{
  "investigation_id": "inv-7f3a9c10",
  "decision": "approve",
  "analyst": "prathamesh",
  "note": "Confirmed nmap scan from lab attacker."
}
```
Response `200`: `AuditLogEntry` (`{"audit_id", "investigation_id", "timestamp", "decision", "analyst", "note", "attacker_ip", "label", "severity", "mock_block_rule", "executed": false}`).

#### `GET /api/agent/audit-log`
Response `200`: `{"entries": [...], "total": int}`.

---

## 5. Per-Agent File Ownership Matrix

No two agents may edit the same file. Agents 2–5 build `backend/` in parallel; Agents 6–7 build `frontend/` against this contract.

| Agent | Role | Exclusive Owned Files |
|-------|------|-----------------------|
| **Agent 1** | Project Architect | `ARCHITECTURE_CONTRACT.md` |
| **Agent 2** | Backend Core, Live, WS & VM Forwarder | `backend/requirements.txt`, `backend/.env.example`, `backend/vm_alert_forwarder.py`, `backend/app/__init__.py`, `backend/app/main.py`, `backend/app/core/__init__.py`, `backend/app/core/config.py`, `backend/app/core/v2_bridge.py`, `backend/app/core/schemas.py`, `backend/app/core/state.py`, `backend/app/core/ws_manager.py`, `backend/app/routers/__init__.py`, `backend/app/routers/health.py`, `backend/app/routers/live.py`, `backend/app/services/__init__.py`, `backend/app/services/live_service.py`, `backend/tests/__init__.py`, `backend/tests/conftest.py`, `backend/tests/test_live_and_ws.py` |
| **Agent 3** | Simulation & Replay Engine | `backend/app/routers/simulation.py`, `backend/app/services/simulation_service.py`, `backend/tests/test_simulation.py` |
| **Agent 4** | Dataset & Model Analytics API | `backend/app/routers/analytics.py`, `backend/app/services/analytics_service.py`, `backend/tests/test_analytics.py` |
| **Agent 5** | Agentic AI Triage Backend | `backend/app/routers/agent.py`, `backend/app/services/agent_tools.py`, `backend/app/services/agent_service.py`, `backend/tests/test_agent.py` |
| **Agent 6** | Frontend Shell, Live & Simulation Pages | `frontend/package.json`, `frontend/vite.config.js`, `frontend/index.html`, `frontend/postcss.config.js`, `frontend/tailwind.config.js`, `frontend/src/index.css`, `frontend/src/main.jsx`, `frontend/src/App.jsx`, `frontend/src/lib/api.js`, `frontend/src/lib/ws.js`, `frontend/src/lib/types.js`, `frontend/src/components/Navbar.jsx`, `frontend/src/components/StatusBadge.jsx`, `frontend/src/components/StatCard.jsx`, `frontend/src/components/TerminalPanel.jsx`, `frontend/src/components/AlertFeed.jsx`, `frontend/src/components/IncidentTable.jsx`, `frontend/src/pages/LivePage.jsx`, `frontend/src/pages/SimulationPage.jsx` |
| **Agent 7** | Frontend Analytics, Triage Pages & Runbook | `frontend/src/components/ConfusionMatrixCard.jsx`, `frontend/src/components/HonestLimitsPanel.jsx`, `frontend/src/components/ModelComparisonChart.jsx`, `frontend/src/components/TriageCard.jsx`, `frontend/src/components/AuditLogTable.jsx`, `frontend/src/pages/AnalyticsPage.jsx`, `frontend/src/pages/TriagePage.jsx`, `README_RUN.md` |

> **Note for `backend/app/main.py` & `frontend/src/App.jsx`:**
> - Agent 2 mounts all four routers (`health`, `live`, `simulation`, `analytics`, `agent`) and `ws_router` in `main.py` using the exact router module names above (`from app.routers import health, live, simulation, analytics, agent`).
> - Agent 6 wires all four routes (`/`, `/simulation`, `/analytics`, `/triage`) in `App.jsx` expecting default exports `AnalyticsPage` and `TriagePage` from `src/pages/AnalyticsPage.jsx` and `src/pages/TriagePage.jsx`.

---

## 6. Support for §13 Open Decisions (`PROJECT_BIBLE.md`)

All six §13 decisions remain configurable without blocking development or rewriting core code:

| §13 Decision | How Contract Supports Prathamesh's Final Choice |
|---|---|
| **1. Live transport** (`POST` sender vs SSH `alerts.csv` tail vs stdout pipe) | `/api/live/ingest` accepts JSON batches from `vm_alert_forwarder.py`; the forwarder supports both `--mode tail` (tails `alerts.csv`) and `--mode stdin` (piped stdout), and `live_service.py` can also tail a local/SSH-mounted CSV path via `CYBERSENTINEL_LIVE_CSV`. |
| **2. Agentic framework** (Custom loop vs LangGraph) | `agent_service.py` hides orchestration behind `investigate_alert()`, defaulting to a lightweight custom 3-tool loop with zero LangGraph lock-in; LangGraph can be swapped inside that single function if desired. |
| **3. LLM provider + key** (Anthropic / OpenAI / Gemini / Groq / none) | Configured via `CYBERSENTINEL_LLM_PROVIDER` + API key env vars (`GEMINI_API_KEY`, `GROQ_API_KEY`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`). Missing key automatically uses the deterministic rule-based triage engine so demos never fail. |
| **4. UI stack** (React + Vite + Tailwind + Recharts + Lucide) | Clean SPA consuming documented REST + WebSocket contracts. |
| **5. Live VM interface mode** (`enp0s8` + `enp0s3` single run vs two runs) | `/api/live/ingest` and `/api/live/start-simulated` carry explicit `interface` (`enp0s8` / `enp0s3`) and `scenario` (`lab_attack` / `real_benign`) metadata; LivePage exposes a quick mode switcher. |
| **6. Graded screens** | All 4 pages (Live, Simulation, Honest Analytics Story, Agentic Triage) + Terminal panel are first-class views. |
