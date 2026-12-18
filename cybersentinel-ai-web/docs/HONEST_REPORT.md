# CyberSentinel AI — Honest Project Report

**Team 10 · AI-Assisted Software Development**
Live, parallel network intrusion detection in a controlled VirtualBox testbed.

> This report states what the project **is**, what it **is not**, and backs every number with a
> script in `cybersentinel_code/v2/` that reproduces it. It was written to survive scrutiny, not
> to impress. Where a result is weak, it says so.

---

## 1. Scope — what this project is (and is not)

**It is:** a working, live, parallel **IDS demonstration** in a controlled 3-host lab. It captures
real packets off a private network, turns them into flows in real time, and raises alerts that name
the attacker IP, the attack type, and timing — using a **rule (threshold) engine + a machine-learning
model + a measured comparison of the two**. It is evaluated honestly, on attack settings the model
never trained on.

**It is NOT:** a production or research-grade NIDS. It is not trained or tested on real enterprise
traffic, it covers 6 attack families (network- *and* application-layer), and its "normal" traffic is
mostly scripted. No claim here should be read as "this generalises to real networks." Section 7 lists
the limits in full.

This scoping is deliberate. An earlier version of the project reported **100% accuracy**; Section 5
explains why that number was meaningless and how we replaced it with honest ones.

---

## 2. Architecture (verified against the code)

Private VirtualBox network `labnet`, three hosts:

| IP | Role |
|----|------|
| 10.10.10.1 | Attacker (nmap / hydra / hping3 / slowhttptest / gobuster) — also sends a little normal traffic |
| 10.10.10.2 | Victim (Linux Mint; SSH + Apache) — the detector runs here |
| 10.10.10.3 | Innocent user (scripted benign browsing, SSH, wrong-password logins, downloads) |

**Live + parallel detector** (`detect_v2.py`): NFStream reads packets off `enp0s8`, groups them into
flows (5 s idle / 30 s active; a flow also ends early on RST/FIN), and three stages run as parallel
threads connected by queues so a slow disk write never delays a prediction:

```
[capture: NFStream] --flow_q--> [predict worker: features + model] --alert_q--> [log worker: alert + CSV]
```

Each flow becomes 66 features (58 NFStream statistics + 3 engineered + **5 per-source window features**
computed by `WindowTracker`: distinct ports, distinct victims, flows, RST ratio and half-open count
over the last 10 s). Measured ~60 ms per flow inside the VM. A replay mode runs the same detector on a
recorded `.pcap`, so the system can be demonstrated **without the VMs**.

---

## 3. The dataset (`all_flows_v4.csv`) — described honestly

37,388 flows over 10 recording rounds. Split by time **and** by attack settings:

| split | rounds | flows | purpose |
|-------|--------|-------|---------|
| train | 3–8, 11 | 28,393 (21,840 after de-duplication) | model training |
| test_unseen | 9, 10, 12 | 8,995 | **attack settings never seen in training** |

**Seven classes.** v3 had only 3 attack families (scan, synflood, bruteforce). Rounds 11–12 added
three more — **udpflood** (UDP, the first non-TCP attack), **slowloris** (slow/low-rate application-layer
DoS), and **webattack** (HTTP directory brute-force) — recorded under one training setting (round 11)
and one *unseen* setting (round 12), so the new classes are tested exactly like the old ones.

**Class balance (train, de-duplicated):** normal 15,419 · synflood 3,067 · scan 2,850 · bruteforce 294 ·
slowloris 150 · udpflood 50 · **webattack 10**. slowloris was deliberately capped at 150 flows/round so
the chatty slow-DoS tool did not become the new majority; udpflood and webattack are genuinely rare.
Imbalance is still handled with `class_weight="balanced"`, but webattack (36 flows total, **26** in test)
and bruteforce (103 in test) are weak classes — any per-class number for them has a wide confidence
interval.

**Labelling rule:** a flow is an attack only if it comes from the attacker IP inside a logged attack
time window (±5 s); everything else is normal.

---

## 4. The honest limits of the data (measured from `all_flows_v4.csv`)

Every figure below is computed directly from the 37,388-flow file, not estimated. Rounds 11–12 fixed
some of what v3 lacked (a UDP attack, application-layer attacks, a little HTTPS/DNS in normal); the
structural gaps — host count, single attacker, circular labels — are unchanged and are the ones that
matter most.

1. **Three hosts. Not three subnets — three.** Distinct IPs = 4, and one (`224.0.0.251`) is mDNS
   multicast. The real machines are the attacker (`10.10.10.1`), the victim/server (`10.10.10.2`),
   and one benign client (`10.10.10.3`). Finding *which* host is malicious — the core problem on a
   real network — does not exist here. **This did not improve in v4.**
2. **100% of attack flows come from a single IP.** All 15,710 attack flows have `src_ip =
   10.10.10.1`. The model never has to learn what an attack *looks like*; it can learn "traffic from
   .1 near an attack time." **This did not improve in v4.**
3. **Labels are not ground truth — they encode the answer.** `label` differs from the automatic
   `label_original` in only **4 of 37,388 rows**, confirming labels were assigned by source-IP + time
   window, not by inspecting packets. This circularity is why every team got accuracy 1.0.
4. **Normal traffic is still ≈two ports.** 93.5% of normal flows are port 80; 99.1% are port 80 or 22.
   v4 added a little realism — **50** HTTPS/443 and **31** DNS/53 normal flows — but it is a rounding
   error, and normal is still scripted, not human (~15 ms median flow duration).
5. **Near protocol monoculture, now cracked:** 99.29% TCP, **0.64% UDP (240 flows)**, 0.07% ICMP. v3
   had only 13 UDP flows (all mDNS); v4 has a real UDP attack (udpflood, 192 flows) plus DNS, so a
   protocol feature is no longer completely useless — but TCP still dominates ~155 : 1.
6. **Severe imbalance, tiny rare classes:** normal:webattack = **602 : 1** (webattack = 36 flows total),
   normal:udpflood = **113 : 1**. The new app-layer classes are the rarest in the set; any number for
   webattack has a very wide confidence interval.
7. **Six attack families now** (recon / TCP-flood / UDP-flood / credential / slow-DoS / web) — v3 had 3,
   all network-layer. Still missing: C2, data exfiltration, lateral movement, true stealth. Public
   datasets: NSL-KDD 4, UNSW-NB15 9, CIC-IDS2017 14 — v4 is now roughly NSL-KDD's breadth, far below the others.

**How far is this from a real network?** The right-hand column is a reference for what a real
monitored network looks like — not something we measured — and is marked as such.

| Dimension | Our dataset (measured, v4) | A real monitored network | Gap |
|---|---|---|---|
| Distinct hosts | **3** (+1 multicast) | 10³–10⁶ | ~1,000–100,000× too small |
| Attacker IPs | **1** | many, rotating, spoofed | no source diversity |
| % attacks from 1 IP | **100%** | spread across many | labels = source, not behaviour |
| Normal dest. ports | **≈2** (80, 22 = 99.1%; 81 flows on 443/53) | hundreds of services | ~100× too narrow |
| Protocol mix | **99.29% TCP** (240 UDP, 27 ICMP) | TCP+UDP+ICMP+QUIC+… | TCP still ~155:1 |
| Attack classes | **6** | dozens | app-layer now present; C2/exfil/lateral still missing |
| Rarest class size | webattack = **36 flows** | — | too small for a real claim |
| Class imbalance | **602 : 1** (normal:webattack) | real, but with far more data | undersized |
| Labelling method | **source-IP + time** (4/37,388 differ from auto) | packet inspection, analyst-verified | circular |
| Normal traffic | scripted loop (+ a little 443/53) | humans + servers + IoT + noise | near-zero behavioural realism |

**Bottom line:** still a 3-machine lab testbed with one attacker and labels that encode the answer.
v4 widened it to 6 attack families and a real UDP class, but it remains off by **3–5 orders of
magnitude on host count** and missing entire attack categories and real human traffic. The headline
detection numbers, though real on this data, must **not** be read as real-world performance.

---

## 5. The core contribution: diagnosing a fake 100%

An earlier pipeline scored **1.0** (accuracy and macro-F1) and three teammate models did too. We
treated that as a red flag and tested it, stage by stage (`diagnose` scripts; summarised here):

| Check | Result | Meaning |
|-------|--------|---------|
| Train on shuffled labels | 38% (chance) | no code leak — the 1.0 was real, just measuring an easy question |
| 3-question decision tree | 99.9% | the task is trivially separable |
| Train on only 50 flows | 99.8% | more data does not help |
| 1-nearest-neighbour (pure lookup) | 100% | every test flow had a near-copy in training |
| Can a model tell the test round from train rounds? | AUC 0.62 (0.5 = identical) | the test was not new behaviour |

**Root cause:** every round used the *same* attack commands, so the test round was a near-copy of
training. The fix was to **re-record with varied attack settings and test on settings never seen in
training** (rounds 9–10). Finding this, proving it, and fixing it is the project's real intellectual
work — and it is the reason our later numbers can be trusted.

---

## 6. Honest results — on unseen attack settings

Two numbers are reported throughout, because they answer different questions:
- **Attack detection** = did we raise *any* alarm (attack vs normal)? — the real IDS headline.
- **Macro-F1** = did we name the *correct* attack type? — the harder, more honest measure.

**Models on unseen settings (combined rounds 9/10/12; mean over 5 seeds; `shared_eval.py`):**

| Model | attack detection | false alarm | type macro-F1 |
|-------|-----------------|-------------|---------------|
| XGBoost (all features) | 98.6% | 0.05% | 0.80 |
| XGBoost (22 selected) | 94.1% | 0.08% | 0.80 |
| Random Forest (all) | 96.5% | 0.05% | 0.74 |

Detection is genuinely high; **type classification (0.80) is the honest weakness**, and it fails in one
specific, verifiable way. On **round 10** the model mislabels the *entire* 1,242-flow SYN flood —
synflood recall **0.00** — because a SYN flood on a *closed* port is byte-identical to a scan probe in
a single flow. Detection on those flows stays ~99.9% (an alarm *is* raised), but the type is wrong.
A single flow does not carry the answer.

**The new v4 classes, on the unseen setting (round 12), XGBoost:**

| class | recall | note |
|-------|--------|------|
| udpflood | **1.00** (118/118) | first non-TCP attack; perfect on an unseen UDP port |
| synflood (closed port 443) | **1.00** (110/110) | generalised to an unseen closed port |
| slowloris | 0.80 (all feats) / **0.95** (22 feats) | new slow-DoS class, solid |
| webattack | 0.69–0.73 (26) | honestly weak — only 36 flows exist |
| false-alarm on round 12 | **0.0** | no normal flow misclassified |

**The fix for the type confusion — a behaviour rule layer + hybrid (`behaviour_rules.py`), the way
real IDS work (combined rounds 9/10/12, 22-feature XGBoost base):**

| Approach | type macro-F1 | detection | catches closed-port flood | catches brute force |
|----------|--------------|-----------|---------------------------|---------------------|
| Rules only (thresholds on per-source window features) | 0.41 | 80% | ✅ (zero training) | ❌ |
| ML only (XGBoost) | 0.80 | 94% | ❌ (calls it "scan") | ✅ |
| **Hybrid (rules override ML when a rule fires)** | **0.95** | 99% | ✅ | ✅ |

The concrete win is on the hardest unseen round: **round 10's SYN flood goes from recall 0.00 (ML)
to 0.95 (hybrid)**, and its scan from 0.50 to 0.94 — the rule layer recovers exactly the flows the ML
mislabels. Thresholds are grounded in the data (scan = ≥10 distinct ports / 10 s, where normal maxes
at 2; flood = ≥20 half-open conns / 10 s, where normal is 0), not guessed.

> Per-round macro-F1 looks lower than combined (e.g. round 12 hybrid 0.82) only because the 7-class
> macro average scores an absent class as 0 — round 12 has no scan, round 9/10 have none of the three
> new classes. The **combined** figure, where every class has support, is the fair one.

**Three findings this produces, all honest:**
1. Threshold rules catch *volumetric* attacks (scan, flood) with **zero training** and generalise to
   unseen settings — including the case ML fails on. They do **not** fire on the new app-layer classes
   (slowloris/udpflood/webattack are not volumetric by this definition); the ML handles those instead.
2. Rules **miss brute force**, because ours is low-and-slow and looks like normal SSH over 10 s — a
   real, documented IDS limitation, not a bug.
3. **Hybrid beats either alone.** Combining a rule/threshold engine with ML is exactly how production
   IDS (Snort/Suricata rate rules, Zeek scan scripts) are built, and we can show it with numbers.

---

## 7. Limitations (the full list)

- Toy testbed (Section 4): 3 hosts, TCP-dominated, scripted normal, source+time labels.
- webattack (36 flows) and bruteforce (103 in test) are tiny classes: their per-class numbers have wide
  confidence intervals, and the rule layer cannot catch either.
- scan has no round-12 (setting B) test coverage: the round-12 FIN scan needed root and the attacker
  script omitted `sudo`, so it produced 0 flows. scan is still tested on rounds 9 and 10, so this is a
  gap in the newest unseen setting, not a missing class.
- No rule-based baseline from a production tool (Suricata) was run; our rule layer is our own baseline.
- The live detector's end-to-end behaviour was last confirmed in earlier sessions; current results are
  on recorded flows.
- Results are from one machine, one capture environment; no cross-network validation.

---

## 8. What a stronger version would need (future work)

1. **Realistic normal traffic:** v4 added a little DNS/HTTPS, but normal is still 99% two ports and
   fully scripted — real human/server/IoT traffic is needed before the false-alarm rate means anything.
2. ~~More attack families~~ **(partly done in v4:** udpflood, slowloris, webattack brought the set to 6);
   next are C2, exfiltration, lateral movement, and more samples of the tiny webattack class.
3. **A production rule baseline (Suricata)** running alongside, to compare our ML+rules against a
   standard tool.
4. **Many hosts / cross-network test** (or a public dataset such as CIC-IDS2017) to measure real
   generalisation — the single biggest remaining gap (Section 4, limits 1–2).
5. **Sequence modelling of a source's flow stream**, which captures behaviour the single-flow model
   cannot — the fix for the round-10 synflood type confusion that even the hybrid only patches with rules.

---

## 9. How to reproduce every number here

```
cd cybersentinel_code/v2
python shared_eval.py     data/flows/all_flows_v4.csv   # detection, macro-F1, per-class CI, incidents (5 seeds)
python behaviour_rules.py data/flows/all_flows_v4.csv   # rules vs ML vs hybrid  -> results/rules_vs_ml.csv
python reselect_v3.py                                   # feature re-selection + imbalance -> results/rigor_report.json
python detect_v2.py <file.pcap>                         # replay the live detector (needs NFStream -> VM, NOT Windows)
```

(The v4 dataset is built by `cybersentinel_code/attacker/run_round_v4*.sh` on the attacker VM →
`v2/extract_v4.py` inside the victim VM → merge rounds 11/12 into v3. Shipping the CSV means the
three evaluation scripts above — `shared_eval.py`, `behaviour_rules.py`, `reselect_v3.py` — reproduce
on Windows with no VMs. **`detect_v2.py` is the exception: it imports NFStream, so it runs only inside
the VM (or any host with NFStream installed), live or on a .pcap — not on this Windows laptop.**)

---

## v5 update (11 Dec 2026) — specificity fixed on real traffic

The first live test on **real internet traffic** exposed the gap this report's §4 warned about: the
v4 model scored only **~19% specificity** (79% false alarms) on real browsing, because the `normal`
class was trained on toy 2-port traffic and real HTTPS(443)/DNS(53)/QUIC were out-of-distribution.

Fix (v5), driven test-first with explicit acceptance bars: retrained with **real captured benign
traffic** in the `normal` class, and **re-grounded the hybrid rule thresholds** on that real normal.

| Metric | v4 | v5 (hybrid) |
|---|---|---|
| Specificity on held-out real traffic | ~0.19 | **0.97** |
| Lab attack-detection (test_unseen, no regression) | 0.986 | **0.966** |
| Lab false-alarm (toy normal) | 0.0005 | 0.0011 |

Model of record is now `models_v5` (7-class, 22 features; v4 kept in `models_v4_backup/`). The live
detector (`detect_v2.py`) uses the hybrid. **Known limits unchanged:** verified on one held-out
capture (same day, one machine); attacks remain one-IP, lab-generated, so real-*attack* sensitivity
is still unproven. Full write-up: `docs/COMPONENT_STRINGS.md` §6.
