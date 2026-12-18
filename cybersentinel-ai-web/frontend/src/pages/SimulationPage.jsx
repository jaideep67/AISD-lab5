import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  AlertOctagon,
  Cpu,
  Database,
  Info,
  Pause,
  Play,
  RotateCcw,
  ShieldCheck,
  Square,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  getSimulationAlerts,
  getSimulationDatasets,
  getSimulationStatus,
  pauseSimulation,
  resumeSimulation,
  startSimulation,
  stopSimulation,
} from '../lib/api.js';
import { useWsSubscription } from '../lib/ws.js';
import { ATTACK_CLASSES, ATTACK_META } from '../lib/types.js';
import StatCard from '../components/StatCard.jsx';
import StatusBadge from '../components/StatusBadge.jsx';
import TerminalPanel from '../components/TerminalPanel.jsx';
import AlertFeed from '../components/AlertFeed.jsx';
import IncidentTable from '../components/IncidentTable.jsx';

const FALLBACK_DATASETS = [
  {
    dataset_id: 'all_flows_v4.csv',
    title: 'Lab Attacks + Scripted Normal (all_flows_v4.csv)',
    rows: 37388,
    rounds: [3, 4, 5, 6, 7, 8, 9, 10, 11, 12],
    splits: ['train', 'test_unseen'],
    has_timestamps: true,
    recommended_filter: { split_filter: 'test_unseen' },
    description:
      'Master 7-class dataset; test_unseen (rounds 9, 10, 12 = 8,995 flows) evaluates unseen attack settings.',
  },
  {
    dataset_id: 'real_benign_holdout_flows.csv',
    title: 'Real Internet Benign Holdout (real_benign_holdout_flows.csv)',
    rows: 2300,
    rounds: [],
    splits: [],
    has_timestamps: false,
    recommended_filter: {},
    description:
      'Held-out real browsing capture on enp0s3; demonstrates v5 97.17% specificity.',
  },
  {
    dataset_id: 'real_benign_train_flows.csv',
    title: 'Real Internet Benign Train (real_benign_train_flows.csv)',
    rows: 4972,
    rounds: [],
    splits: [],
    has_timestamps: false,
    recommended_filter: {},
    description: 'Real internet benign flows captured on enp0s3 used for v5 training.',
  },
];

const MAX_SIM_ALERTS = 300;
const MAX_SIM_LINES = 500;

export default function SimulationPage() {
  const [datasets, setDatasets] = useState(FALLBACK_DATASETS);
  const [datasetId, setDatasetId] = useState('all_flows_v4.csv');
  const [splitFilter, setSplitFilter] = useState('test_unseen');
  const [roundFilter, setRoundFilter] = useState('');
  const [mode, setMode] = useState('hybrid');
  const [speed, setSpeed] = useState(10.0);
  const [maxFlows, setMaxFlows] = useState(1000);

  const [simStatus, setSimStatus] = useState({
    state: 'idle',
    dataset_id: null,
    mode: 'hybrid',
    speed: 10.0,
    stats: {
      total_flows: 0,
      total_alerts: 0,
      malicious_flows: 0,
      normal_flows: 0,
      avg_predict_ms: 0,
    },
    progress: {
      processed_flows: 0,
      total_flows: 0,
      percent: 0,
      state: 'idle',
    },
    incidents: [],
    error: null,
  });

  const [alerts, setAlerts] = useState([]);
  const [terminalLines, setTerminalLines] = useState([]);
  const [classCounts, setClassCounts] = useState(() =>
    Object.fromEntries(ATTACK_CLASSES.map((c) => [c, 0]))
  );
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  const lineSeqRef = useRef(0);
  const seenFlowIdsRef = useRef(new Set());

  const syncSimulationAlerts = useCallback(async () => {
    try {
      const alertsRes = await getSimulationAlerts(MAX_SIM_ALERTS);
      const loadedAlerts = Array.isArray(alertsRes?.alerts) ? alertsRes.alerts : [];
      if (loadedAlerts.length === 0) return;
      seenFlowIdsRef.current = new Set(loadedAlerts.map((a) => a.flow_id).filter(Boolean));
      setAlerts(loadedAlerts);
      setTerminalLines(
        [...loadedAlerts]
          .reverse()
          .filter((a) => a.terminal_line)
          .map((a) => {
            lineSeqRef.current += 1;
            return { id: `simsync-${lineSeqRef.current}`, text: a.terminal_line };
          })
      );
      const counts = Object.fromEntries(ATTACK_CLASSES.map((c) => [c, 0]));
      loadedAlerts.forEach((item) => {
        const lbl = item?.alert?.label;
        if (lbl && counts[lbl] !== undefined) counts[lbl] += 1;
      });
      setClassCounts(counts);
    } catch {
      // ignore transient sync error
    }
  }, []);

  const selectedDataset = useMemo(
    () => datasets.find((d) => d.dataset_id === datasetId) || datasets[0],
    [datasets, datasetId]
  );

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const [dsRes, statusRes, alertsRes] = await Promise.all([
          getSimulationDatasets(),
          getSimulationStatus(),
          getSimulationAlerts(MAX_SIM_ALERTS),
        ]);
        if (!active) return;

        if (Array.isArray(dsRes?.datasets) && dsRes.datasets.length > 0) {
          setDatasets(dsRes.datasets);
        }
        if (statusRes) {
          setSimStatus(statusRes);
          if (statusRes.dataset_id) setDatasetId(statusRes.dataset_id);
          if (statusRes.mode) setMode(statusRes.mode);
        }
        const loadedAlerts = Array.isArray(alertsRes?.alerts) ? alertsRes.alerts : [];
        if (loadedAlerts.length > 0) {
          seenFlowIdsRef.current = new Set(loadedAlerts.map((a) => a.flow_id).filter(Boolean));
          setAlerts(loadedAlerts);
          setTerminalLines(
            [...loadedAlerts]
              .reverse()
              .filter((a) => a.terminal_line)
              .map((a) => {
                lineSeqRef.current += 1;
                return { id: `siminit-${lineSeqRef.current}`, text: a.terminal_line };
              })
          );
          const counts = Object.fromEntries(ATTACK_CLASSES.map((c) => [c, 0]));
          loadedAlerts.forEach((item) => {
            const lbl = item?.alert?.label;
            if (lbl && counts[lbl] !== undefined) counts[lbl] += 1;
          });
          setClassCounts(counts);
        }
      } catch (err) {
        if (active) {
          setErrorMsg(err?.message || 'Unable to load simulation datasets/status.');
        }
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  const handleDatasetChange = (nextId) => {
    setDatasetId(nextId);
    const ds = datasets.find((d) => d.dataset_id === nextId);
    setSplitFilter(ds?.recommended_filter?.split_filter || '');
    setRoundFilter('');
  };

  // Subscribe to WebSocket simulation frames
  useWsSubscription(
    useCallback((envelope) => {
      if (!envelope || envelope.source !== 'simulation') return;

      const nextState =
        envelope.meta?.state ||
        envelope.progress?.state ||
        (envelope.type === 'error' ? 'error' : undefined);

      setSimStatus((prev) => ({
        ...prev,
        state: nextState || prev.state,
        dataset_id: envelope.meta?.dataset || prev.dataset_id,
        mode: envelope.meta?.mode || prev.mode,
        stats: envelope.stats || prev.stats,
        progress: envelope.progress || prev.progress,
        incidents: Array.isArray(envelope.incidents) ? envelope.incidents : prev.incidents,
        error: envelope.meta?.error || prev.error,
      }));

      if (envelope.type === 'snapshot') {
        const totalAlerts = Number(envelope.stats?.total_alerts || 0);
        if (totalAlerts > seenFlowIdsRef.current.size) {
          syncSimulationAlerts();
        }
        return;
      }

      if (envelope.type === 'alert' && envelope.alert) {
        const item = {
          flow_id:
            envelope.meta?.flow_id ||
            `sim-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
          source: 'simulation',
          alert: envelope.alert,
          terminal_line: envelope.terminal_line || '',
          rule_fired: envelope.meta?.rule_fired ?? null,
          ml_label: envelope.meta?.ml_label ?? envelope.alert.label,
        };

        if (seenFlowIdsRef.current.has(item.flow_id)) {
          return;
        }
        seenFlowIdsRef.current.add(item.flow_id);

        setAlerts((prev) => [item, ...prev].slice(0, MAX_SIM_ALERTS));

        setClassCounts((prev) => {
          const lbl = envelope.alert.label;
          if (!lbl || prev[lbl] === undefined) return prev;
          return { ...prev, [lbl]: prev[lbl] + 1 };
        });

        if (envelope.terminal_line) {
          lineSeqRef.current += 1;
          const lid = `simline-${lineSeqRef.current}`;
          setTerminalLines((prev) =>
            [...prev, { id: lid, text: envelope.terminal_line }].slice(-MAX_SIM_LINES)
          );
        }
      }

      if (envelope.type === 'error' && envelope.meta?.error) {
        setErrorMsg(envelope.meta.error);
      }
    }, [syncSimulationAlerts])
  );

  // REST safety poll while running/paused so burst WS disconnects cannot stall UI
  useEffect(() => {
    if (simStatus.state !== 'running' && simStatus.state !== 'paused') {
      return undefined;
    }
    let cancelled = false;
    const timer = setInterval(async () => {
      try {
        const st = await getSimulationStatus();
        if (cancelled || !st) return;
        setSimStatus(st);
        const totalAlerts = Number(st.stats?.total_alerts || 0);
        if (st.state !== 'running' || totalAlerts > seenFlowIdsRef.current.size) {
          await syncSimulationAlerts();
        }
      } catch {
        // ignore transient poll errors
      }
    }, 1000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [simStatus.state, syncSimulationAlerts]);

  const handleStart = async () => {
    setBusy(true);
    setErrorMsg('');
    try {
      seenFlowIdsRef.current.clear();
      setAlerts([]);
      setTerminalLines([]);
      setClassCounts(Object.fromEntries(ATTACK_CLASSES.map((c) => [c, 0])));

      const payload = {
        dataset_id: datasetId,
        split_filter: splitFilter || null,
        round_filter: roundFilter !== '' ? Number(roundFilter) : null,
        mode,
        speed: Number(speed),
        max_flows: maxFlows ? Number(maxFlows) : null,
      };
      const res = await startSimulation(payload);
      setSimStatus(res);
    } catch (err) {
      setErrorMsg(err?.message || 'Failed to start simulation.');
    } finally {
      setBusy(false);
    }
  };

  const handlePause = async () => {
    setBusy(true);
    setErrorMsg('');
    try {
      const res = await pauseSimulation();
      setSimStatus(res);
    } catch (err) {
      setErrorMsg(err?.message || 'Failed to pause simulation.');
    } finally {
      setBusy(false);
    }
  };

  const handleResume = async () => {
    setBusy(true);
    setErrorMsg('');
    try {
      const res = await resumeSimulation();
      setSimStatus(res);
    } catch (err) {
      setErrorMsg(err?.message || 'Failed to resume simulation.');
    } finally {
      setBusy(false);
    }
  };

  const handleStop = async () => {
    setBusy(true);
    setErrorMsg('');
    try {
      const res = await stopSimulation();
      setSimStatus(res);
    } catch (err) {
      try {
        const latest = await getSimulationStatus();
        setSimStatus(latest);
        await syncSimulationAlerts();
        if (latest?.state === 'completed' || latest?.state === 'stopped') {
          return;
        }
      } catch {
        // ignore fallback fetch failure
      }
      setErrorMsg(err?.message || 'Failed to stop simulation.');
    } finally {
      setBusy(false);
    }
  };

  const chartData = useMemo(
    () =>
      ATTACK_CLASSES.map((cls) => ({
        name: cls,
        count: classCounts[cls] || 0,
        color: ATTACK_META[cls]?.color || '#94a3b8',
      })),
    [classCounts]
  );

  const state = simStatus.state || 'idle';
  const isRunning = state === 'running';
  const isPaused = state === 'paused';
  const canStart = !isRunning && !isPaused;

  const stats = simStatus.stats || {};
  const progress = simStatus.progress || {};
  const totalFlows = Number(stats.total_flows || 0);
  const totalAlerts = Number(stats.total_alerts || 0);
  const normalFlows = Number(stats.normal_flows || 0);
  const avgPredictMs = Number(stats.avg_predict_ms || 0);

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="text-xl font-bold tracking-tight text-slate-100">
              Dataset Replay & Simulation Engine
            </h1>
            <StatusBadge status={state} />
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Re-run CyberSentinel v5 XGBoost + Behaviour Rules across recorded lab and real benign captures.
          </p>
        </div>

        <div className="flex items-center gap-2 text-xs">
          <span className="rounded-lg border border-slate-800 bg-[#0d1322] px-3 py-1.5 font-mono text-slate-300">
            mode: <strong className="text-emerald-300">{mode}</strong>
          </span>
          <span className="rounded-lg border border-slate-800 bg-[#0d1322] px-3 py-1.5 font-mono text-slate-300">
            speed: <strong className="text-slate-100">{speed === 0 ? 'MAX' : `${speed}x`}</strong>
          </span>
        </div>
      </div>

      {errorMsg && (
        <div className="rounded-lg border border-red-500/40 bg-red-500/10 px-4 py-2.5 text-xs text-red-200">
          {errorMsg}
        </div>
      )}

      {/* Simulation Controls Panel */}
      <div className="soc-panel p-4">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-6">
          <div className="lg:col-span-2">
            <label className="mb-1 flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-slate-400">
              <Database className="h-3.5 w-3.5 text-emerald-400" />
              <span>Dataset</span>
            </label>
            <select
              value={datasetId}
              onChange={(e) => handleDatasetChange(e.target.value)}
              disabled={!canStart}
              className="w-full rounded-lg border border-slate-700 bg-[#111827] px-3 py-2 text-xs text-slate-200 disabled:opacity-50"
            >
              {datasets.map((ds) => (
                <option key={ds.dataset_id} value={ds.dataset_id}>
                  {ds.title} ({ds.rows?.toLocaleString()} rows)
                </option>
              ))}
            </select>
            {selectedDataset?.description && (
              <p className="mt-1 text-[11px] text-slate-400">{selectedDataset.description}</p>
            )}
          </div>

          <div>
            <label className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-slate-400">
              Split & Round Filter
            </label>
            <div className="grid grid-cols-2 gap-1.5">
              <select
                value={splitFilter}
                onChange={(e) => setSplitFilter(e.target.value)}
                disabled={!canStart || !(selectedDataset?.splits?.length > 0)}
                aria-label="Split filter"
                className="rounded-lg border border-slate-700 bg-[#111827] px-2 py-2 text-xs text-slate-200 disabled:opacity-45"
              >
                <option value="">All splits</option>
                {(selectedDataset?.splits || []).map((sp) => (
                  <option key={sp} value={sp}>
                    {sp}
                  </option>
                ))}
              </select>

              <select
                value={roundFilter}
                onChange={(e) => setRoundFilter(e.target.value)}
                disabled={!canStart || !(selectedDataset?.rounds?.length > 0)}
                aria-label="Round filter"
                className="rounded-lg border border-slate-700 bg-[#111827] px-2 py-2 text-xs text-slate-200 disabled:opacity-45"
              >
                <option value="">All rounds</option>
                {(selectedDataset?.rounds || []).map((r) => (
                  <option key={r} value={r}>
                    Round {r}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-slate-400">
              Engine Mode
            </label>
            <select
              value={mode}
              onChange={(e) => setMode(e.target.value)}
              disabled={!canStart}
              className="w-full rounded-lg border border-slate-700 bg-[#111827] px-3 py-2 text-xs text-slate-200 disabled:opacity-50"
            >
              <option value="hybrid">Hybrid (ML + Rules)</option>
              <option value="ml_only">ML-Only (detect_core.replay)</option>
            </select>
          </div>

          <div>
            <label className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-slate-400">
              Speed & Max Flows
            </label>
            <div className="grid grid-cols-2 gap-1.5">
              <select
                value={speed}
                onChange={(e) => setSpeed(Number(e.target.value))}
                disabled={!canStart}
                aria-label="Simulation speed"
                className="rounded-lg border border-slate-700 bg-[#111827] px-2 py-2 text-xs text-slate-200 disabled:opacity-50"
              >
                <option value={1}>1x</option>
                <option value={2}>2x</option>
                <option value={5}>5x</option>
                <option value={10}>10x</option>
                <option value={0}>Max Burst</option>
              </select>

              <select
                value={maxFlows}
                onChange={(e) => setMaxFlows(Number(e.target.value))}
                disabled={!canStart}
                aria-label="Max flows"
                className="rounded-lg border border-slate-700 bg-[#111827] px-2 py-2 text-xs text-slate-200 disabled:opacity-50"
              >
                <option value={500}>500</option>
                <option value={1000}>1,000</option>
                <option value={2500}>2,500</option>
                <option value={5000}>5,000</option>
                <option value={0}>All rows</option>
              </select>
            </div>
          </div>

          {/* Transport Controls */}
          <div className="flex items-start gap-1.5 pt-5">
            {canStart && (
              <button
                type="button"
                onClick={handleStart}
                disabled={busy}
                className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-2 text-xs font-semibold text-white transition-colors hover:bg-emerald-500 disabled:opacity-50"
              >
                {state === 'completed' || state === 'stopped' ? (
                  <RotateCcw className="h-3.5 w-3.5" />
                ) : (
                  <Play className="h-3.5 w-3.5" />
                )}
                <span>{state === 'completed' || state === 'stopped' ? 'Re-run' : 'Start'}</span>
              </button>
            )}

            {isRunning && (
              <button
                type="button"
                onClick={handlePause}
                disabled={busy}
                className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg border border-amber-500/40 bg-amber-500/15 px-3 py-2 text-xs font-semibold text-amber-200 transition-colors hover:bg-amber-500/25 disabled:opacity-50"
              >
                <Pause className="h-3.5 w-3.5" />
                <span>Pause</span>
              </button>
            )}

            {isPaused && (
              <button
                type="button"
                onClick={handleResume}
                disabled={busy}
                className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-2 text-xs font-semibold text-white transition-colors hover:bg-emerald-500 disabled:opacity-50"
              >
                <Play className="h-3.5 w-3.5" />
                <span>Resume</span>
              </button>
            )}

            <button
              type="button"
              onClick={handleStop}
              disabled={busy || canStart}
              className="inline-flex items-center justify-center gap-1 rounded-lg border border-red-500/40 bg-red-500/15 px-3 py-2 text-xs font-semibold text-red-200 transition-colors hover:bg-red-500/25 disabled:opacity-40"
            >
              <Square className="h-3.5 w-3.5" />
              <span>Stop</span>
            </button>
          </div>
        </div>

        {/* Mode Explanation & Progress Bar */}
        <div className="mt-3 flex flex-col gap-2 border-t border-slate-800/80 pt-3">
          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
            <div className="flex items-center gap-1.5 text-slate-400">
              <Info className="h-3.5 w-3.5 text-sky-400" />
              {mode === 'hybrid' ? (
                <span>
                  <strong className="text-slate-200">Hybrid mode</strong> mirrors live{' '}
                  <span className="font-mono">detect_v2.py</span> (XGBoost +{' '}
                  <span className="font-mono">rule_label</span> override, recovering Round 10 SYN floods).
                </span>
              ) : (
                <span>
                  <strong className="text-amber-300">ML-Only mode</strong> calls{' '}
                  <span className="font-mono">detect_core.replay(df)</span> directly without{' '}
                  <span className="font-mono">rule_label</span> overrides.
                </span>
              )}
            </div>
            <span className="font-mono tabular-nums text-slate-300">
              {Number(progress.processed_flows || 0).toLocaleString()} /{' '}
              {Number(progress.total_flows || 0).toLocaleString()} flows (
              {Number(progress.percent || 0).toFixed(1)}%)
            </span>
          </div>

          <div className="h-2 w-full overflow-hidden rounded-full bg-slate-800">
            <div
              className={`h-full rounded-full transition-all duration-300 ${
                state === 'paused'
                  ? 'bg-amber-400'
                  : state === 'error'
                    ? 'bg-red-500'
                    : 'bg-emerald-500'
              }`}
              style={{ width: `${Math.min(100, Number(progress.percent || 0))}%` }}
            />
          </div>
        </div>
      </div>

      {/* Stats Cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          title="Processed Flows"
          value={totalFlows.toLocaleString()}
          subtitle={`Dataset: ${simStatus.dataset_id || datasetId}`}
          icon={Activity}
          tone="info"
        />
        <StatCard
          title="Emitted Alerts"
          value={totalAlerts.toLocaleString()}
          subtitle={
            totalFlows > 0
              ? `${((totalAlerts / totalFlows) * 100).toFixed(2)}% alert rate`
              : 'No flows processed'
          }
          icon={AlertOctagon}
          tone={totalAlerts > 0 ? 'malicious' : 'default'}
        />
        <StatCard
          title="Normal Flows"
          value={normalFlows.toLocaleString()}
          subtitle="Classified benign (no alert emitted)"
          icon={ShieldCheck}
          tone="normal"
        />
        <StatCard
          title="Avg Predict Time"
          value={`${avgPredictMs.toFixed(2)} ms`}
          subtitle={`Engine: ${simStatus.mode || mode}`}
          icon={Cpu}
          tone="default"
        />
      </div>

      {/* Attack Class Distribution Chart */}
      <div className="soc-panel p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-semibold text-slate-100">
              Attack Class Distribution (Current Simulation Run)
            </h3>
            <p className="text-[11px] text-slate-400">
              Real-time breakdown across the 6 malicious attack classes
            </p>
          </div>
          <span className="font-mono text-xs tabular-nums text-slate-300">
            Showing {alerts.length.toLocaleString()} recent (of {totalAlerts.toLocaleString()} total)
          </span>
        </div>

        <div className="h-56 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={chartData} margin={{ top: 10, right: 16, left: -12, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
              <XAxis
                dataKey="name"
                tick={{ fill: '#94a3b8', fontSize: 11 }}
                axisLine={{ stroke: '#1e293b' }}
                tickLine={false}
              />
              <YAxis
                tick={{ fill: '#64748b', fontSize: 11 }}
                axisLine={false}
                tickLine={false}
                allowDecimals={false}
              />
              <Tooltip
                cursor={{ fill: 'rgba(30, 41, 59, 0.45)' }}
                contentStyle={{
                  backgroundColor: '#0d1322',
                  border: '1px solid #334155',
                  borderRadius: '8px',
                  fontSize: '12px',
                }}
              />
              <Bar dataKey="count" name="Alerts" radius={[6, 6, 0, 0]} isAnimationActive={false}>
                {chartData.map((entry) => (
                  <Cell key={entry.name} fill={entry.color} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Alert Feed + Terminal Output */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <AlertFeed
          alerts={alerts}
          title="Simulation Alert Feed"
          emptyMessage="Start a simulation run to inspect predicted attack alerts."
        />
        <TerminalPanel
          lines={terminalLines}
          title="Replay Terminal Output"
          sourceTag={`simulation · ${simStatus.mode || mode}`}
          onClear={() => setTerminalLines([])}
          heightClass="h-[372px]"
        />
      </div>

      {/* Incident Summary Table */}
      <IncidentTable
        incidents={simStatus.incidents || []}
        title="Simulation Incident Summary"
        emptyMessage="No attacker incidents aggregated for this simulation run yet."
      />
    </div>
  );
}
