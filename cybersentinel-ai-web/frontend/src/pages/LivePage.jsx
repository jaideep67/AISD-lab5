import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  AlertOctagon,
  Clock,
  Cpu,
  Info,
  Play,
  Radio,
  ShieldCheck,
  Square,
  Terminal as TerminalIcon,
  Wifi,
} from 'lucide-react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  getLiveAlerts,
  getLiveIncidents,
  getLiveStatus,
  startSimulatedLive,
  stopLive,
} from '../lib/api.js';
import { useWsContext, useWsSubscription } from '../lib/ws.js';
import { ATTACK_CLASSES, ATTACK_META } from '../lib/types.js';
import StatCard from '../components/StatCard.jsx';
import StatusBadge from '../components/StatusBadge.jsx';
import TerminalPanel from '../components/TerminalPanel.jsx';
import AlertFeed from '../components/AlertFeed.jsx';
import IncidentTable from '../components/IncidentTable.jsx';

const MAX_TIMELINE_POINTS = 40;
const MAX_ALERTS_BUFFER = 200;
const MAX_TERMINAL_LINES = 400;

export default function LivePage() {
  const { connectionState } = useWsContext();

  // Source tab: 'simulated_live' | 'live_vm'
  const [selectedTab, setSelectedTab] = useState('simulated_live');

  // Simulated-live controls
  const [scenario, setScenario] = useState('lab_attack');
  const [roundFilter, setRoundFilter] = useState('');
  const [mode, setMode] = useState('hybrid');
  const [speed, setSpeed] = useState(2.0);
  const [maxFlows, setMaxFlows] = useState(500);

  // Runtime telemetry state
  const [liveStatus, setLiveStatus] = useState({
    running: false,
    source: null,
    scenario: null,
    interface: null,
    mode: null,
    stats: {
      total_flows: 0,
      total_alerts: 0,
      malicious_flows: 0,
      normal_flows: 0,
      avg_predict_ms: 0,
    },
    progress: null,
    vm_last_heartbeat: null,
  });
  const [alerts, setAlerts] = useState([]);
  const [terminalLines, setTerminalLines] = useState([]);
  const [incidents, setIncidents] = useState([]);
  const [timeline, setTimeline] = useState([]);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  const prevTotalsRef = useRef({ flows: 0, alerts: 0 });
  const lineSeqRef = useRef(0);
  const seenFlowIdsRef = useRef(new Set());
  const activeSourceRef = useRef(null);

  const pushTimelinePoint = useCallback((stats) => {
    if (!stats) return;
    const totalFlows = Number(stats.total_flows || 0);
    const totalAlerts = Number(stats.total_alerts || 0);

    const prev = prevTotalsRef.current;
    // Reset delta baseline if a new session started with lower counts
    const deltaFlows = totalFlows >= prev.flows ? totalFlows - prev.flows : totalFlows;
    const deltaAlerts = totalAlerts >= prev.alerts ? totalAlerts - prev.alerts : totalAlerts;
    prevTotalsRef.current = { flows: totalFlows, alerts: totalAlerts };

    const nowLabel = new Date().toLocaleTimeString('en-GB', { hour12: false });
    setTimeline((curr) => {
      const next = [
        ...curr,
        {
          time: nowLabel,
          flows: deltaFlows,
          alerts: deltaAlerts,
          normal: Math.max(0, deltaFlows - deltaAlerts),
          totalAlerts,
        },
      ];
      return next.slice(-MAX_TIMELINE_POINTS);
    });
  }, []);

  // Load initial state from REST API
  const refreshFromApi = useCallback(async () => {
    try {
      const [statusRes, alertsRes, incidentsRes] = await Promise.all([
        getLiveStatus(),
        getLiveAlerts(100),
        getLiveIncidents(),
      ]);

      setLiveStatus(statusRes);
      activeSourceRef.current = statusRes?.source || null;
      if (statusRes?.source === 'live_vm') {
        setSelectedTab('live_vm');
      } else if (statusRes?.source === 'simulated_live') {
        setSelectedTab('simulated_live');
      }

      if (statusRes?.stats) {
        prevTotalsRef.current = {
          flows: Number(statusRes.stats.total_flows || 0),
          alerts: Number(statusRes.stats.total_alerts || 0),
        };
      }

      const loadedAlerts = alertsRes?.alerts || [];
      seenFlowIdsRef.current = new Set(
        loadedAlerts.map((a) => a.flow_id).filter(Boolean)
      );
      setAlerts(loadedAlerts);
      setTerminalLines(
        [...loadedAlerts]
          .reverse()
          .filter((a) => a.terminal_line)
          .map((a) => {
            lineSeqRef.current += 1;
            return { id: `init-${lineSeqRef.current}`, text: a.terminal_line };
          })
      );
      setIncidents(incidentsRes?.incidents || []);
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to reach CyberSentinel backend API.');
    }
  }, []);

  useEffect(() => {
    refreshFromApi();
  }, [refreshFromApi]);

  // Subscribe to WebSocket frames for simulated_live & live_vm
  useWsSubscription(
    useCallback(
      (envelope) => {
        if (!envelope || (envelope.source !== 'simulated_live' && envelope.source !== 'live_vm')) {
          return;
        }

        if (envelope.source === 'live_vm' && activeSourceRef.current !== 'live_vm') {
          seenFlowIdsRef.current.clear();
          setAlerts([]);
          setTerminalLines([]);
          setIncidents([]);
          setTimeline([]);
          prevTotalsRef.current = { flows: 0, alerts: 0 };
        }
        activeSourceRef.current = envelope.source;

        const isVm = envelope.source === 'live_vm';
        const progressState = envelope.progress?.state;
        const metaRunning = envelope.meta?.running;
        const inferredRunning =
          envelope.meta?.stopped === true
            ? false
            : typeof metaRunning === 'boolean'
              ? metaRunning
              : progressState
                ? progressState === 'running'
                : isVm;

        setLiveStatus((prev) => ({
          ...prev,
          running: inferredRunning,
          source: envelope.source,
          scenario: envelope.meta?.scenario ?? prev.scenario,
          interface: envelope.meta?.interface ?? prev.interface,
          mode: envelope.meta?.mode ?? prev.mode,
          stats: envelope.stats || prev.stats,
          progress: isVm ? null : (envelope.progress ?? prev.progress),
          vm_last_heartbeat: envelope.meta?.vm_last_heartbeat ?? prev.vm_last_heartbeat,
        }));

        if (Array.isArray(envelope.incidents)) {
          setIncidents(envelope.incidents);
        }

        if (envelope.stats) {
          pushTimelinePoint(envelope.stats);
        }

        if (envelope.type === 'alert' && envelope.alert) {
          const item = {
            flow_id: envelope.meta?.flow_id || `ws-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
            source: envelope.source,
            alert: envelope.alert,
            terminal_line: envelope.terminal_line || '',
            rule_fired: envelope.meta?.rule_fired ?? null,
            ml_label: envelope.meta?.ml_label ?? envelope.alert.label,
            interface: envelope.meta?.interface ?? null,
          };

          if (seenFlowIdsRef.current.has(item.flow_id)) {
            return;
          }
          seenFlowIdsRef.current.add(item.flow_id);

          setAlerts((prev) => [item, ...prev].slice(0, MAX_ALERTS_BUFFER));

          if (envelope.terminal_line) {
            lineSeqRef.current += 1;
            const lid = `ws-${lineSeqRef.current}`;
            setTerminalLines((prev) =>
              [...prev, { id: lid, text: envelope.terminal_line }].slice(-MAX_TERMINAL_LINES)
            );
          }
        }

        if (envelope.type === 'error' && envelope.meta?.error) {
          setErrorMsg(envelope.meta.error);
        }
      },
      [pushTimelinePoint]
    )
  );

  const handleStartSimulated = async () => {
    setBusy(true);
    setErrorMsg('');
    try {
      const payload = {
        scenario,
        mode,
        speed: Number(speed),
        flows_per_sec: 10.0,
        max_flows: maxFlows ? Number(maxFlows) : null,
        replace: true,
      };
      if (scenario === 'lab_attack') {
        payload.dataset_id = 'all_flows_v4.csv';
        payload.split_filter = 'test_unseen';
        if (roundFilter !== '') {
          payload.round_filter = Number(roundFilter);
        }
      } else {
        payload.dataset_id = 'real_benign_holdout_flows.csv';
      }

      const statusRes = await startSimulatedLive(payload);
      seenFlowIdsRef.current.clear();
      setAlerts([]);
      setTerminalLines([]);
      setIncidents([]);
      setTimeline([]);
      prevTotalsRef.current = { flows: 0, alerts: 0 };
      activeSourceRef.current = statusRes?.source || 'simulated_live';
      setLiveStatus(statusRes);
    } catch (err) {
      setErrorMsg(err?.message || 'Failed to start simulated-live stream.');
    } finally {
      setBusy(false);
    }
  };

  const handleStopLive = async () => {
    setBusy(true);
    setErrorMsg('');
    try {
      const statusRes = await stopLive();
      setLiveStatus(statusRes);
    } catch (err) {
      setErrorMsg(err?.message || 'Failed to stop live stream.');
    } finally {
      setBusy(false);
    }
  };

  const classBreakdown = useMemo(() => {
    const counts = {};
    ATTACK_CLASSES.forEach((c) => {
      counts[c] = 0;
    });
    alerts.forEach((item) => {
      const lbl = item?.alert?.label;
      if (lbl && counts[lbl] !== undefined) {
        counts[lbl] += 1;
      }
    });
    return ATTACK_CLASSES.map((cls) => ({
      cls,
      count: counts[cls],
      meta: ATTACK_META[cls],
    }));
  }, [alerts]);

  const stats = liveStatus.stats || {};
  const totalFlows = Number(stats.total_flows || 0);
  const totalAlerts = Number(stats.total_alerts || 0);
  const normalFlows = Number(stats.normal_flows || 0);
  const avgPredictMs = Number(stats.avg_predict_ms || 0);
  const normalRate = totalFlows > 0 ? ((normalFlows / totalFlows) * 100).toFixed(1) : '100.0';
  const maliciousRate = totalFlows > 0 ? ((totalAlerts / totalFlows) * 100).toFixed(1) : '0.0';

  const isSimRunning = liveStatus.running && liveStatus.source === 'simulated_live';
  const isVmActive = liveStatus.source === 'live_vm';

  // REST safety poll while simulated_live is running so WS drops cannot stall UI
  useEffect(() => {
    if (!isSimRunning) return undefined;
    let cancelled = false;
    const timer = setInterval(async () => {
      try {
        const st = await getLiveStatus();
        if (cancelled || !st) return;
        setLiveStatus(st);
        const totalAlerts = Number(st.stats?.total_alerts || 0);
        if (!st.running || totalAlerts > seenFlowIdsRef.current.size) {
          const [alertsRes, incidentsRes] = await Promise.all([
            getLiveAlerts(100),
            getLiveIncidents(),
          ]);
          if (cancelled) return;
          const loadedAlerts = alertsRes?.alerts || [];
          seenFlowIdsRef.current = new Set(loadedAlerts.map((a) => a.flow_id).filter(Boolean));
          setAlerts(loadedAlerts);
          setTerminalLines(
            [...loadedAlerts]
              .reverse()
              .filter((a) => a.terminal_line)
              .map((a) => {
                lineSeqRef.current += 1;
                return { id: `poll-${lineSeqRef.current}`, text: a.terminal_line };
              })
          );
          setIncidents(incidentsRes?.incidents || []);
        }
      } catch {
        // ignore transient poll errors
      }
    }, 1500);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [isSimRunning]);

  return (
    <div className="space-y-5">
      {/* Page Header & Source Switcher */}
      <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-center">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="text-xl font-bold tracking-tight text-slate-100">
              Live SOC Monitoring
            </h1>
            <StatusBadge
              status={liveStatus.running ? 'running' : liveStatus.progress?.state || 'idle'}
              label={
                liveStatus.running
                  ? liveStatus.source === 'live_vm'
                    ? `Live VM (${liveStatus.interface || 'enp0s8'})`
                    : `Sim-Live (${liveStatus.interface || 'enp0s8'})`
                  : 'Standby'
              }
            />
            <StatusBadge
              status={connectionState}
              label={`WebSocket: ${connectionState}`}
              size="xs"
            />
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Real-time intrusion detection telemetry, incident aggregation, and terminal alert feed.
          </p>
        </div>

        {/* Clear Source Switcher */}
        <div className="inline-flex rounded-lg border border-slate-800 bg-[#0d1322] p-1">
          <button
            type="button"
            onClick={() => setSelectedTab('simulated_live')}
            className={`inline-flex items-center gap-2 rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
              selectedTab === 'simulated_live'
                ? 'border border-amber-500/30 bg-amber-500/15 text-amber-200'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Radio className="h-3.5 w-3.5" />
            <span>Simulated Real-Time Replay (No VM)</span>
          </button>
          <button
            type="button"
            onClick={() => setSelectedTab('live_vm')}
            className={`inline-flex items-center gap-2 rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
              selectedTab === 'live_vm'
                ? 'border border-emerald-500/30 bg-emerald-500/15 text-emerald-200'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Wifi className="h-3.5 w-3.5" />
            <span>Live Mint VM Stream (/api/live/ingest)</span>
          </button>
        </div>
      </div>

      {/* Honesty / Telemetry Source Banner */}
      {selectedTab === 'simulated_live' ? (
        <div className="flex items-start gap-3 rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-xs text-amber-100">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
          <div>
            <p className="font-semibold text-amber-200">
              SIMULATED REAL-TIME STREAM (RECORDED CSV REPLAY — NOT LIVE NIC PACKET CAPTURE)
            </p>
            <p className="mt-0.5 text-amber-200/80">
              Streaming pre-recorded flows from <span className="font-mono">cybersentinel_code/v2/data/flows/</span> at realistic inter-flow cadence. Switch to <span className="font-semibold">Live Mint VM Stream</span> when forwarding live alerts from <span className="font-mono">detect_v2.py</span> inside VirtualBox.
            </p>
          </div>
        </div>
      ) : (
        <div
          className={`flex items-start gap-3 rounded-xl border px-4 py-3 text-xs ${
            isVmActive && liveStatus.running
              ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-100'
              : 'border-sky-500/30 bg-sky-500/10 text-sky-100'
          }`}
        >
          <Wifi className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="font-semibold">
                {isVmActive && liveStatus.running
                  ? `LIVE MINT VM INGESTION ACTIVE (${liveStatus.interface || 'enp0s8'})`
                  : 'AWAITING LIVE MINT VM STREAM ON POST /api/live/ingest'}
              </p>
              {liveStatus.vm_last_heartbeat && (
                <span className="font-mono text-[11px] text-emerald-300">
                  Last heartbeat: {new Date(liveStatus.vm_last_heartbeat).toLocaleTimeString()}
                </span>
              )}
            </div>
            <p className="mt-1 text-slate-300">
              Inside Mint VM (<span className="font-mono">~/nids-env</span>), forward alerts over SSH tunnel (<span className="font-mono">ssh -R 8000:127.0.0.1:8000</span>):
            </p>
            <pre className="mt-1.5 overflow-x-auto rounded border border-slate-800 bg-[#070b14] px-3 py-1.5 font-mono text-[11px] text-slate-300">
              python3 vm_alert_forwarder.py --mode tail --alerts-csv results/alerts.csv --bridge-url http://127.0.0.1:8000/api/live/ingest --interface enp0s8
            </pre>
          </div>
        </div>
      )}

      {errorMsg && (
        <div className="rounded-lg border border-red-500/40 bg-red-500/10 px-4 py-2.5 text-xs text-red-200">
          {errorMsg}
        </div>
      )}

      {/* Source Controls Panel */}
      {selectedTab === 'simulated_live' ? (
        <div className="soc-panel p-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-6">
            <div className="lg:col-span-2">
              <label className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-slate-400">
                Scenario
              </label>
              <div className="grid grid-cols-2 gap-1.5">
                <button
                  type="button"
                  onClick={() => setScenario('lab_attack')}
                  className={`rounded-lg border px-2.5 py-2 text-left text-xs transition-colors ${
                    scenario === 'lab_attack'
                      ? 'border-red-500/40 bg-red-500/10 text-red-200'
                      : 'border-slate-700 bg-[#111827] text-slate-300 hover:border-slate-600'
                  }`}
                >
                  <div className="font-semibold">Lab Attack (enp0s8)</div>
                  <div className="font-mono text-[10px] text-slate-400">all_flows_v4 · test_unseen</div>
                </button>
                <button
                  type="button"
                  onClick={() => setScenario('real_benign')}
                  className={`rounded-lg border px-2.5 py-2 text-left text-xs transition-colors ${
                    scenario === 'real_benign'
                      ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-200'
                      : 'border-slate-700 bg-[#111827] text-slate-300 hover:border-slate-600'
                  }`}
                >
                  <div className="font-semibold">Real Benign (enp0s3)</div>
                  <div className="font-mono text-[10px] text-slate-400">holdout · 97.17% spec.</div>
                </button>
              </div>
            </div>

            <div>
              <label className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-slate-400">
                Round Filter
              </label>
              <select
                value={scenario === 'lab_attack' ? roundFilter : ''}
                onChange={(e) => setRoundFilter(e.target.value)}
                disabled={scenario !== 'lab_attack'}
                className="w-full rounded-lg border border-slate-700 bg-[#111827] px-3 py-2 text-xs text-slate-200 disabled:opacity-45"
              >
                <option value="">All test_unseen (R9,10,12)</option>
                <option value="9">Round 9 (mixed attacks)</option>
                <option value="10">Round 10 (synflood heavy)</option>
                <option value="12">Round 12 (web/slowloris)</option>
              </select>
            </div>

            <div>
              <label className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-slate-400">
                Detection Mode
              </label>
              <select
                value={mode}
                onChange={(e) => setMode(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-[#111827] px-3 py-2 text-xs text-slate-200"
              >
                <option value="hybrid">Hybrid (ML + Rules)</option>
                <option value="ml_only">ML-Only (XGBoost)</option>
              </select>
            </div>

            <div>
              <label className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-slate-400">
                Speed & Cap
              </label>
              <div className="grid grid-cols-2 gap-1.5">
                <select
                  value={speed}
                  onChange={(e) => setSpeed(Number(e.target.value))}
                  aria-label="Replay speed"
                  className="rounded-lg border border-slate-700 bg-[#111827] px-2 py-2 text-xs text-slate-200"
                >
                  <option value={1}>1x</option>
                  <option value={2}>2x</option>
                  <option value={5}>5x</option>
                  <option value={10}>10x</option>
                  <option value={0}>Burst</option>
                </select>
                <select
                  value={maxFlows}
                  onChange={(e) => setMaxFlows(Number(e.target.value))}
                  aria-label="Max flows"
                  className="rounded-lg border border-slate-700 bg-[#111827] px-2 py-2 text-xs text-slate-200"
                >
                  <option value={250}>250</option>
                  <option value={500}>500</option>
                  <option value={1000}>1000</option>
                  <option value={2300}>2300</option>
                </select>
              </div>
            </div>

            <div className="flex items-end gap-2">
              <button
                type="button"
                onClick={handleStartSimulated}
                disabled={busy}
                className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-2 text-xs font-semibold text-white transition-colors hover:bg-emerald-500 disabled:opacity-50"
              >
                <Play className="h-3.5 w-3.5" />
                <span>{isSimRunning ? 'Restart' : 'Start Replay'}</span>
              </button>
              <button
                type="button"
                onClick={handleStopLive}
                disabled={busy || !liveStatus.running}
                className="inline-flex items-center justify-center gap-1 rounded-lg border border-red-500/40 bg-red-500/15 px-3 py-2 text-xs font-semibold text-red-200 transition-colors hover:bg-red-500/25 disabled:opacity-40"
              >
                <Square className="h-3.5 w-3.5" />
                <span>Stop</span>
              </button>
            </div>
          </div>

          {/* Progress Bar for Simulated Replay */}
          {liveStatus.source === 'simulated_live' && liveStatus.progress && (
            <div className="mt-3 border-t border-slate-800/80 pt-3">
              <div className="mb-1 flex items-center justify-between text-[11px] text-slate-400">
                <span>
                  Replay Progress ({liveStatus.scenario} · {liveStatus.mode || mode})
                </span>
                <span className="font-mono tabular-nums text-slate-200">
                  {liveStatus.progress.processed_flows} / {liveStatus.progress.total_flows} flows (
                  {Number(liveStatus.progress.percent || 0).toFixed(1)}%)
                </span>
              </div>
              <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                <div
                  className="h-full rounded-full bg-emerald-500 transition-all duration-300"
                  style={{ width: `${Math.min(100, Number(liveStatus.progress.percent || 0))}%` }}
                />
              </div>
            </div>
          )}
        </div>
      ) : (
        <div className="soc-panel flex flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div className="flex items-center gap-3 text-xs text-slate-300">
            <span className="font-medium">VM Bridge Session:</span>
            <StatusBadge
              status={isVmActive && liveStatus.running ? 'running' : 'idle'}
              label={
                isVmActive && liveStatus.running
                  ? `Receiving on ${liveStatus.interface || 'enp0s8'}`
                  : 'Idle — Ready for POST /api/live/ingest'
              }
            />
          </div>
          <button
            type="button"
            onClick={handleStopLive}
            disabled={busy || !liveStatus.running}
            className="inline-flex items-center gap-1.5 rounded-lg border border-red-500/40 bg-red-500/15 px-3 py-1.5 text-xs font-semibold text-red-200 transition-colors hover:bg-red-500/25 disabled:opacity-40"
          >
            <Square className="h-3.5 w-3.5" />
            <span>Reset VM Session</span>
          </button>
        </div>
      )}

      {/* KPI Row */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          title="Total Flows Processed"
          value={totalFlows.toLocaleString()}
          subtitle={`Interface: ${liveStatus.interface || '—'}`}
          icon={Activity}
          tone="info"
        />
        <StatCard
          title="Malicious Alerts"
          value={totalAlerts.toLocaleString()}
          subtitle={`${maliciousRate}% of processed traffic`}
          icon={AlertOctagon}
          tone={totalAlerts > 0 ? 'malicious' : 'default'}
          badge={
            totalAlerts > 0 ? (
              <span className="rounded bg-red-500/15 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-red-300">
                ALERTING
              </span>
            ) : null
          }
        />
        <StatCard
          title="Normal Flows"
          value={normalFlows.toLocaleString()}
          subtitle={`${normalRate}% benign baseline`}
          icon={ShieldCheck}
          tone="normal"
        />
        <StatCard
          title="Avg Predict Latency"
          value={`${avgPredictMs.toFixed(2)} ms`}
          subtitle={`Mode: ${liveStatus.mode || mode} · 22 features`}
          icon={Cpu}
          tone="default"
        />
      </div>

      {/* Real-time Telemetry Chart + Class Breakdown */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="soc-panel p-4 lg:col-span-2">
          <div className="mb-3 flex items-center justify-between">
            <div>
              <h3 className="text-sm font-semibold text-slate-100">
                Real-Time Traffic & Alert Telemetry
              </h3>
              <p className="text-[11px] text-slate-400">
                Per-tick normal vs malicious flow delta over WebSocket stream
              </p>
            </div>
            <div className="flex items-center gap-3 text-[11px]">
              <span className="inline-flex items-center gap-1.5 text-emerald-300">
                <span className="h-2 w-2 rounded-full bg-emerald-400" /> Normal
              </span>
              <span className="inline-flex items-center gap-1.5 text-red-300">
                <span className="h-2 w-2 rounded-full bg-red-500" /> Malicious
              </span>
            </div>
          </div>

          <div className="h-56 w-full">
            {timeline.length === 0 ? (
              <div className="flex h-full items-center justify-center rounded-lg border border-dashed border-slate-800 text-xs text-slate-500">
                Start a simulated-live stream or connect Mint VM forwarder to populate telemetry.
              </div>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={timeline} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
                  <defs>
                    <linearGradient id="liveNormalGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#10b981" stopOpacity={0.35} />
                      <stop offset="95%" stopColor="#10b981" stopOpacity={0.02} />
                    </linearGradient>
                    <linearGradient id="liveAlertGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#ef4444" stopOpacity={0.45} />
                      <stop offset="95%" stopColor="#ef4444" stopOpacity={0.05} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                  <XAxis
                    dataKey="time"
                    tick={{ fill: '#64748b', fontSize: 10 }}
                    axisLine={{ stroke: '#1e293b' }}
                    tickLine={false}
                  />
                  <YAxis
                    tick={{ fill: '#64748b', fontSize: 10 }}
                    axisLine={false}
                    tickLine={false}
                    allowDecimals={false}
                  />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0d1322',
                      border: '1px solid #334155',
                      borderRadius: '8px',
                      fontSize: '12px',
                    }}
                  />
                  <Area
                    type="monotone"
                    dataKey="normal"
                    name="Normal Flows"
                    stroke="#10b981"
                    strokeWidth={1.75}
                    fill="url(#liveNormalGrad)"
                    isAnimationActive={false}
                  />
                  <Area
                    type="monotone"
                    dataKey="alerts"
                    name="Malicious Alerts"
                    stroke="#ef4444"
                    strokeWidth={2}
                    fill="url(#liveAlertGrad)"
                    isAnimationActive={false}
                  />
                </AreaChart>
              </ResponsiveContainer>
            )}
          </div>
        </div>

        {/* Active Class Distribution */}
        <div className="soc-panel flex flex-col justify-between p-4">
          <div>
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-100">Detected Attack Mix</h3>
              <Clock className="h-4 w-4 text-slate-400" />
            </div>
            <p className="mt-0.5 text-[11px] text-slate-400">
              Buffer breakdown ({alerts.length} recent alerts)
            </p>

            <div className="mt-4 space-y-2.5">
              {classBreakdown.map(({ cls, count, meta }) => {
                const pct = alerts.length > 0 ? (count / alerts.length) * 100 : 0;
                return (
                  <div key={cls}>
                    <div className="mb-1 flex items-center justify-between text-xs">
                      <span className="font-mono text-slate-300">{cls}</span>
                      <span className="font-mono tabular-nums text-slate-200">{count}</span>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                      <div
                        className="h-full rounded-full transition-all duration-300"
                        style={{
                          width: `${pct}%`,
                          backgroundColor: meta.color,
                        }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="mt-4 rounded-lg border border-slate-800 bg-[#111827] px-3 py-2 text-[11px] text-slate-400">
            <div className="flex items-center gap-1.5 font-medium text-slate-300">
              <TerminalIcon className="h-3.5 w-3.5 text-emerald-400" />
              <span>Rules Active (detect_core)</span>
            </div>
            <p className="mt-0.5 font-mono text-[10px] text-slate-400">
              SCAN_MIN_PORTS=50 · FLOOD_MIN_HALFOPEN=60
            </p>
          </div>
        </div>
      </div>

      {/* Alert Feed & Terminal Panel */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <AlertFeed
          alerts={alerts}
          title="Live Alert Feed"
          emptyMessage="No intrusion alerts emitted in current live session."
        />
        <TerminalPanel
          lines={terminalLines}
          title="Live Detector Terminal"
          sourceTag={
            liveStatus.source
              ? `${liveStatus.source} · ${liveStatus.interface || 'enp0s8'}`
              : 'standby'
          }
          onClear={() => setTerminalLines([])}
          heightClass="h-[372px]"
        />
      </div>

      {/* Per-Attacker Incident Summary */}
      <IncidentTable
        incidents={incidents}
        title="Per-Attacker Incident Tracker (detect_core.IncidentTracker)"
      />
    </div>
  );
}
