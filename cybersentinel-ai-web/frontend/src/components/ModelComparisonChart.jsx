import React, { useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Layers,
  ShieldAlert,
  TrendingUp,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { ALL_CLASSES, getAttackMeta } from '../lib/types.js';
import { AttackBadge } from './StatusBadge.jsx';

const SPLIT_OPTIONS = [
  { id: 'combined', label: 'Combined (Rounds 9/10/12 · n=8,995)' },
  { id: 'round9', label: 'Round 9 (n=5,309)' },
  { id: 'round10', label: 'Round 10 (Closed-Port SYN · n=3,122)' },
  { id: 'round12', label: 'Round 12 (7-Class · n=564)' },
];

const MODEL_ORDER = ['Rules-only', 'ML-only (XGBoost)', 'Hybrid (Rules+ML)'];

function fmtMetric(val, digits = 3) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return '—';
  return Number(val).toFixed(digits);
}

function fmtPct(val, digits = 2) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return '—';
  return `${(Number(val) * 100).toFixed(digits)}%`;
}

function CustomComparisonTooltip({ active, payload, label }) {
  if (!active || !payload || !payload.length) return null;
  return (
    <div className="rounded-lg border border-slate-700 bg-[#0b1120]/95 px-3 py-2 text-xs shadow-xl">
      <p className="mb-1.5 font-semibold text-slate-100">{label}</p>
      <div className="space-y-1">
        {payload.map((entry) => {
          const rawKey = `${entry.dataKey}_raw`;
          const rawVal = entry.payload?.[rawKey];
          return (
            <div key={entry.dataKey} className="flex items-center justify-between gap-4">
              <span className="flex items-center gap-1.5 text-slate-300">
                <span
                  className="inline-block h-2 w-2 rounded-full"
                  style={{ backgroundColor: entry.color }}
                />
                {entry.name}
              </span>
              <span className="font-mono font-semibold tabular-nums text-slate-100">
                {fmtMetric(rawVal, 4)} ({fmtPct(rawVal, 2)})
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export default function ModelComparisonChart({ results, summary }) {
  const [selectedSplit, setSelectedSplit] = useState('combined');
  const [ciSplit, setCiSplit] = useState('combined');
  const [selectedSharedModel, setSelectedSharedModel] = useState('XGBoost__selected22');
  const [trapDrawerOpen, setTrapDrawerOpen] = useState(false);
  const [unseenDrawerOpen, setUnseenDrawerOpen] = useState(false);

  const rulesVsMlRows = useMemo(() => results?.rules_vs_ml || [], [results]);
  const sharedEval = useMemo(() => results?.shared_eval || {}, [results]);
  const unseenEval = useMemo(() => results?.unseen_eval || [], [results]);
  const trapComparison = results?.trap_comparison || null;
  const v4VsV5 = useMemo(() => summary?.v4_vs_v5_comparison || [], [summary]);

  // Build chart data for Rules-only vs ML-only XGBoost vs Hybrid Rules+ML
  const splitRows = useMemo(() => {
    const filtered = rulesVsMlRows.filter((r) => r.split === selectedSplit);
    return MODEL_ORDER.map((name) => filtered.find((r) => r.model === name)).filter(Boolean);
  }, [rulesVsMlRows, selectedSplit]);

  const barChartData = useMemo(() => {
    return splitRows.map((row) => ({
      name: row.model,
      macro_f1: Number(((row.macro_f1 || 0) * 100).toFixed(2)),
      macro_f1_raw: row.macro_f1,
      attack_detection_recall: Number(((row.attack_detection_recall || 0) * 100).toFixed(2)),
      attack_detection_recall_raw: row.attack_detection_recall,
      false_alarm_rate: Number(((row.false_alarm_rate || 0) * 100).toFixed(2)),
      false_alarm_rate_raw: row.false_alarm_rate,
    }));
  }, [splitRows]);

  // Available models in shared_eval.json
  const sharedModelKeys = useMemo(() => {
    const keys = Object.keys(sharedEval);
    return keys.sort((a, b) => {
      if (a === 'XGBoost__selected22') return -1;
      if (b === 'XGBoost__selected22') return 1;
      return a.localeCompare(b);
    });
  }, [sharedEval]);

  const activeSharedKey = sharedEval[selectedSharedModel]
    ? selectedSharedModel
    : sharedModelKeys[0] || '';
  const activeSharedEntry = activeSharedKey ? sharedEval[activeSharedKey] : null;
  const activeFlowEval = activeSharedEntry?.flow_level?.[ciSplit] || null;

  // Hybrid combined per-class recall from rules_vs_ml.csv for direct comparison next to ML-only
  const hybridSplitRow = useMemo(
    () => rulesVsMlRows.find((r) => r.model === 'Hybrid (Rules+ML)' && r.split === ciSplit),
    [rulesVsMlRows, ciSplit]
  );

  return (
    <section className="space-y-5">
      {/* 1. Rules-only vs ML-only vs Hybrid BarChart */}
      <div className="soc-panel p-5">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-800 pb-4">
          <div>
            <div className="flex items-center gap-2">
              <Layers className="h-4 w-4 text-emerald-400" />
              <h2 className="text-base font-semibold text-slate-100">
                Rules-Only vs ML-Only (XGBoost) vs Hybrid (Rules + ML)
              </h2>
            </div>
            <p className="mt-1 text-xs text-slate-400">
              Verified evaluation on unseen attack settings (<code className="text-slate-300">results/rules_vs_ml.csv</code>).
              Hybrid overrides ML when 10s per-source window thresholds fire, recovering closed-port SYN floods.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {SPLIT_OPTIONS.map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => setSelectedSplit(opt.id)}
                className={`rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors ${
                  selectedSplit === opt.id
                    ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300'
                    : 'border-slate-700/80 bg-slate-900/60 text-slate-400 hover:border-slate-600 hover:text-slate-200'
                }`}
              >
                {opt.id === 'combined' ? 'Combined (9/10/12)' : opt.id.toUpperCase()}
              </button>
            ))}
          </div>
        </div>

        <div className="mt-4 grid grid-cols-1 gap-5 lg:grid-cols-12">
          <div className="h-[300px] lg:col-span-7">
            {barChartData.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={barChartData} margin={{ top: 10, right: 16, left: 0, bottom: 8 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                  <XAxis
                    dataKey="name"
                    tick={{ fill: '#cbd5e1', fontSize: 12 }}
                    axisLine={{ stroke: '#334155' }}
                    tickLine={false}
                  />
                  <YAxis
                    domain={[0, 100]}
                    tickFormatter={(v) => `${v}%`}
                    tick={{ fill: '#94a3b8', fontSize: 11 }}
                    axisLine={{ stroke: '#334155' }}
                    tickLine={false}
                  />
                  <Tooltip content={<CustomComparisonTooltip />} cursor={{ fill: '#1e293b', opacity: 0.45 }} />
                  <Legend
                    wrapperStyle={{ fontSize: '12px', color: '#cbd5e1', paddingTop: '8px' }}
                  />
                  <Bar
                    dataKey="macro_f1"
                    name="Macro-F1 (%)"
                    fill="#38bdf8"
                    radius={[4, 4, 0, 0]}
                    maxBarSize={42}
                  />
                  <Bar
                    dataKey="attack_detection_recall"
                    name="Attack Detection Recall (%)"
                    fill="#10b981"
                    radius={[4, 4, 0, 0]}
                    maxBarSize={42}
                  />
                  <Bar
                    dataKey="false_alarm_rate"
                    name="False-Alarm Rate (%)"
                    fill="#ef4444"
                    radius={[4, 4, 0, 0]}
                    maxBarSize={42}
                  />
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <div className="flex h-full items-center justify-center rounded-lg border border-dashed border-slate-800 text-xs text-slate-500">
                No comparison rows loaded for split &ldquo;{selectedSplit}&rdquo;.
              </div>
            )}
          </div>

          {/* Exact numeric summary table for current split */}
          <div className="flex flex-col justify-between gap-3 lg:col-span-5">
            <div className="overflow-x-auto rounded-lg border border-slate-800 bg-[#111827]">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-800 text-[11px] uppercase tracking-wider text-slate-400">
                    <th className="px-3 py-2.5 font-medium">Architecture</th>
                    <th className="px-3 py-2.5 text-right font-medium">Macro-F1</th>
                    <th className="px-3 py-2.5 text-right font-medium">Attack Det.</th>
                    <th className="px-3 py-2.5 text-right font-medium">False Alarm</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/80">
                  {splitRows.map((row) => {
                    const isHybrid = row.model === 'Hybrid (Rules+ML)';
                    return (
                      <tr
                        key={row.model}
                        className={isHybrid ? 'bg-emerald-500/5' : 'hover:bg-slate-800/30'}
                      >
                        <td className="px-3 py-2.5 font-medium text-slate-200">
                          <span className="flex items-center gap-1.5">
                            {row.model}
                            {isHybrid && (
                              <span className="rounded border border-emerald-500/30 bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-300">
                                SHIPPED
                              </span>
                            )}
                          </span>
                        </td>
                        <td className="px-3 py-2.5 text-right font-mono font-semibold tabular-nums text-sky-300">
                          {fmtMetric(row.macro_f1, 4)}
                        </td>
                        <td className="px-3 py-2.5 text-right font-mono font-semibold tabular-nums text-emerald-300">
                          {fmtMetric(row.attack_detection_recall, 4)}
                        </td>
                        <td className="px-3 py-2.5 text-right font-mono tabular-nums text-rose-300">
                          {fmtMetric(row.false_alarm_rate, 4)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <div className="rounded-lg border border-sky-500/25 bg-sky-500/5 p-3 text-xs text-slate-300">
              <p className="font-semibold text-sky-300">Why Hybrid Jumps +0.152 Macro-F1 over ML-Only</p>
              <p className="mt-1 leading-relaxed text-slate-400">
                On Round 10 (closed-port SYN flood), XGBoost alone gets{' '}
                <span className="font-mono text-red-300">0.0000</span> synflood recall because
                single closed-port SYN+RST flows look byte-identical to port scans. The 10s
                per-source rule (<code className="text-slate-300">win_half_open_10s &gt;= 60</code>,{' '}
                <code className="text-slate-300">win_dst_ports_10s &lt;= 3</code>) recovers Round 10
                synflood recall to <span className="font-mono text-emerald-300">0.9485</span> and lifts
                combined macro-F1 from <span className="font-mono text-slate-200">0.7966</span> to{' '}
                <span className="font-mono text-emerald-300">0.9482</span> (0.948) with{' '}
                <span className="font-mono text-emerald-300">0.9886</span> (0.989) attack detection
                and <span className="font-mono text-slate-200">0.001</span> false-alarm rate.
              </p>
            </div>
          </div>
        </div>
      </div>

      {/* 2. Per-class Recall & 95% Wilson CI Table (shared_eval.json) */}
      <div className="soc-panel p-5">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-800 pb-4">
          <div>
            <h3 className="text-base font-semibold text-slate-100">
              Per-Class Recall &amp; 95% Wilson Confidence Intervals
            </h3>
            <p className="mt-1 text-xs text-slate-400">
              5-seed flow-level evaluation from <code className="text-slate-300">results/shared_eval.json</code>{' '}
              (21,840 deduplicated train rows; unseen evaluation rounds 9, 10, 12).
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Select shared_eval model"
              value={activeSharedKey}
              onChange={(e) => setSelectedSharedModel(e.target.value)}
              className="rounded-lg border border-slate-700 bg-[#111827] px-2.5 py-1.5 text-xs text-slate-200 focus:border-emerald-500 focus:outline-none"
            >
              {sharedModelKeys.map((k) => (
                <option key={k} value={k}>
                  {k}
                </option>
              ))}
            </select>

            <select
              aria-label="Select evaluation split"
              value={ciSplit}
              onChange={(e) => setCiSplit(e.target.value)}
              className="rounded-lg border border-slate-700 bg-[#111827] px-2.5 py-1.5 text-xs text-slate-200 focus:border-emerald-500 focus:outline-none"
            >
              {SPLIT_OPTIONS.map((opt) => (
                <option key={opt.id} value={opt.id}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>
        </div>

        {activeFlowEval ? (
          <>
            <div className="mt-3 flex flex-wrap items-center gap-4 text-xs text-slate-400">
              <span>
                Evaluated Flows:{' '}
                <strong className="font-mono text-slate-200">
                  {Number(activeFlowEval.n || 0).toLocaleString()}
                </strong>
              </span>
              <span>
                Macro-F1:{' '}
                <strong className="font-mono text-sky-300">
                  {fmtMetric(activeFlowEval.macro_f1_mean, 4)}
                </strong>
              </span>
              <span>
                Attack Recall:{' '}
                <strong className="font-mono text-emerald-300">
                  {fmtMetric(activeFlowEval.attack_detection_recall_mean, 4)}
                </strong>
              </span>
              <span>
                False Alarm:{' '}
                <strong className="font-mono text-rose-300">
                  {fmtMetric(activeFlowEval.false_alarm_rate_mean, 4)}
                </strong>
              </span>
            </div>

            <div className="mt-3 overflow-x-auto rounded-lg border border-slate-800 bg-[#111827]">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-800 text-[11px] uppercase tracking-wider text-slate-400">
                    <th className="px-3 py-2.5 font-medium">Class</th>
                    <th className="px-3 py-2.5 text-right font-medium">Support (n)</th>
                    <th className="px-3 py-2.5 text-right font-medium">ML-Only Recall</th>
                    <th className="px-3 py-2.5 font-medium">95% Wilson CI</th>
                    <th className="px-3 py-2.5 text-right font-medium">Hybrid Recall</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/80">
                  {ALL_CLASSES.map((cls) => {
                    const support = activeFlowEval[`support_${cls}`] ?? 0;
                    const mean = activeFlowEval[`recall_${cls}_mean`];
                    const ci = activeFlowEval[`recall_${cls}_ci`] || [null, null];
                    const lo = ci[0];
                    const hi = ci[1];
                    const hybridClsRecall = hybridSplitRow?.[`recall_${cls}`];
                    const meta = getAttackMeta(cls);
                    const hasSupport = support > 0 && mean !== null && mean !== undefined;

                    return (
                      <tr key={cls} className="hover:bg-slate-800/30">
                        <td className="px-3 py-2.5">
                          <AttackBadge label={cls} size="xs" />
                        </td>
                        <td className="px-3 py-2.5 text-right font-mono tabular-nums text-slate-300">
                          {Number(support).toLocaleString()}
                        </td>
                        <td className="px-3 py-2.5 text-right font-mono font-semibold tabular-nums text-slate-100">
                          {hasSupport ? fmtMetric(mean, 4) : <span className="text-slate-500">N/A</span>}
                        </td>
                        <td className="px-3 py-2.5">
                          {hasSupport && lo !== null && hi !== null ? (
                            <div className="flex items-center gap-3">
                              <span className="w-32 shrink-0 font-mono tabular-nums text-slate-300">
                                [{fmtMetric(Math.max(0, lo), 4)}, {fmtMetric(hi, 4)}]
                              </span>
                              <div className="relative h-2 w-28 overflow-hidden rounded-full bg-slate-800">
                                <div
                                  className="absolute top-0 h-full rounded-full opacity-80"
                                  style={{
                                    left: `${Math.max(0, lo) * 100}%`,
                                    width: `${Math.max(2, (hi - Math.max(0, lo)) * 100)}%`,
                                    backgroundColor: meta.color,
                                  }}
                                />
                              </div>
                            </div>
                          ) : (
                            <span className="text-slate-500">Not present in split</span>
                          )}
                        </td>
                        <td className="px-3 py-2.5 text-right font-mono font-semibold tabular-nums text-emerald-300">
                          {hybridClsRecall !== null && hybridClsRecall !== undefined
                            ? fmtMetric(hybridClsRecall, 4)
                            : '—'}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </>
        ) : (
          <p className="mt-3 text-xs text-slate-400">
            Shared evaluation metrics are loading or unavailable.
          </p>
        )}
      </div>

      {/* 3. v4 vs v5 Real-Traffic Specificity Comparison */}
      <div className="soc-panel p-5">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-800 pb-4">
          <div>
            <div className="flex items-center gap-2">
              <TrendingUp className="h-4 w-4 text-emerald-400" />
              <h3 className="text-base font-semibold text-slate-100">
                v4 → v5 Real-Traffic Specificity Fix (enp0s3 Holdout, n=2,300)
              </h3>
            </div>
            <p className="mt-1 text-xs text-slate-400">
              v4 scored only <span className="font-mono text-red-300">0.19</span> specificity on real internet
              browsing because lab normal traffic was 99.1% ports 80/22. Retraining normal with 4,972 real
              benign flows + re-grounding window thresholds lifted real specificity to{' '}
              <span className="font-mono text-emerald-300">0.9717 (0.97)</span> with{' '}
              <span className="font-mono text-emerald-300">0.9656 (0.966)</span> lab detection.
            </p>
          </div>
        </div>

        <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-3">
          {v4VsV5.map((item) => (
            <div
              key={item.metric}
              className="rounded-lg border border-slate-800 bg-[#111827] p-4"
            >
              <div className="flex items-start justify-between gap-2">
                <p className="text-xs font-medium text-slate-300">{item.metric}</p>
                {item.passed && (
                  <span className="inline-flex shrink-0 items-center gap-1 rounded border border-emerald-500/30 bg-emerald-500/10 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-300">
                    <CheckCircle2 className="h-3 w-3" />
                    PASS ({item.acceptance_bar})
                  </span>
                )}
              </div>

              <div className="mt-3 flex items-center gap-3 font-mono">
                <div className="rounded border border-slate-700/70 bg-slate-900/70 px-2.5 py-1.5">
                  <span className="block text-[10px] uppercase text-slate-500">v4</span>
                  <span className="text-sm font-semibold text-slate-300">
                    {item.v4}
                  </span>
                </div>
                <ArrowRight className="h-4 w-4 text-slate-500" />
                <div className="rounded border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1.5">
                  <span className="block text-[10px] uppercase text-emerald-400/80">v5 Shipped</span>
                  <span className="text-sm font-semibold text-emerald-300">
                    {item.v5} <span className="text-xs text-emerald-400/80">({item.v5_display})</span>
                  </span>
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* 4. Explicit Red/Amber Warning Banner / Drawer: The Diagnosed 1.0 Trap */}
      {trapComparison && (
        <div className="rounded-xl border-2 border-red-500/45 bg-gradient-to-r from-red-950/40 via-amber-950/25 to-[#0d1322] p-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="flex items-start gap-3">
              <div className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-red-500/40 bg-red-500/15 text-red-400">
                <ShieldAlert className="h-5 w-5" />
              </div>
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded border border-red-500/50 bg-red-500/20 px-2 py-0.5 font-mono text-[10px] font-bold uppercase tracking-wider text-red-200">
                    DIAGNOSED DEFECT · NOT ACTUAL PERFORMANCE
                  </span>
                  <span className="rounded border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 font-mono text-[10px] font-semibold text-amber-300">
                    {trapComparison.source_file || 'results/model_comparison.csv'}
                  </span>
                </div>
                <h3 className="mt-1.5 text-sm font-bold text-amber-200">
                  The Diagnosed 1.0 Trap — Leaked/Identical-Setting Split, NOT Actual Performance
                </h3>
                <p className="mt-1 text-xs leading-relaxed text-slate-300">
                  {trapComparison.warning}
                </p>
              </div>
            </div>

            <button
              type="button"
              onClick={() => setTrapDrawerOpen((prev) => !prev)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-1.5 text-xs font-semibold text-amber-200 transition-colors hover:bg-amber-500/20"
            >
              <AlertTriangle className="h-3.5 w-3.5 text-amber-400" />
              <span>{trapDrawerOpen ? 'Hide Quarantined Trap Table' : 'Inspect Diagnosed 1.0 Trap Table'}</span>
              {trapDrawerOpen ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
            </button>
          </div>

          {trapDrawerOpen && (
            <div className="mt-4 rounded-lg border border-red-500/35 bg-[#090d18]/90 p-3">
              <p className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-red-300">
                Quarantined Output (model_comparison.csv) — Near-Duplicate Train/Test Split Artifact
              </p>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-red-500/25 text-[11px] uppercase tracking-wider text-slate-400">
                      <th className="px-2.5 py-2">Model</th>
                      <th className="px-2.5 py-2">Type</th>
                      <th className="px-2.5 py-2 text-right">Accuracy</th>
                      <th className="px-2.5 py-2 text-right">Macro-F1</th>
                      <th className="px-2.5 py-2 text-right">Attack Recall</th>
                      <th className="px-2.5 py-2 text-right">False Alarm</th>
                      <th className="px-2.5 py-2 text-right">ROC-AUC</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {(trapComparison.rows || []).map((row) => (
                      <tr key={row.model} className="text-slate-300">
                        <td className="px-2.5 py-2 font-medium text-slate-200">{row.model}</td>
                        <td className="px-2.5 py-2 font-mono text-[11px] text-slate-400">{row.type}</td>
                        <td className="px-2.5 py-2 text-right font-mono text-amber-300">
                          {fmtMetric(row.accuracy, 4)}
                        </td>
                        <td className="px-2.5 py-2 text-right font-mono text-amber-300">
                          {fmtMetric(row.macro_f1, 4)}
                        </td>
                        <td className="px-2.5 py-2 text-right font-mono text-amber-300">
                          {fmtMetric(row.attack_recall, 4)}
                        </td>
                        <td className="px-2.5 py-2 text-right font-mono text-slate-300">
                          {fmtMetric(row.normal_false_alarm, 4)}
                        </td>
                        <td className="px-2.5 py-2 text-right font-mono text-amber-300">
                          {fmtMetric(row.roc_auc, 4)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}

      {/* 5. Unseen-Settings Benchmark History (unseen_eval.csv) */}
      {unseenEval.length > 0 && (
        <div className="soc-panel p-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h3 className="text-sm font-semibold text-slate-100">
                Unseen-Settings Experiment Progression (E0 → E3,{' '}
                <code className="text-slate-300">results/unseen_eval.csv</code>)
              </h3>
              <p className="mt-1 text-xs text-slate-400">
                Shows how the 1.000 ceiling under E0 collapsed when tested on unseen attack settings (E1–E3) before the hybrid rule fix.
              </p>
            </div>
            <button
              type="button"
              onClick={() => setUnseenDrawerOpen((prev) => !prev)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/70 px-3 py-1.5 text-xs font-medium text-slate-200 transition-colors hover:border-slate-600"
            >
              <span>{unseenDrawerOpen ? 'Hide Experiment Table' : `Inspect Experiments (${unseenEval.length} rows)`}</span>
              {unseenDrawerOpen ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
            </button>
          </div>

          {unseenDrawerOpen && (
            <div className="mt-4 max-h-72 overflow-auto rounded-lg border border-slate-800 bg-[#111827]">
              <table className="w-full text-left text-xs">
                <thead className="sticky top-0 border-b border-slate-800 bg-[#0d1322] text-[11px] uppercase tracking-wider text-slate-400">
                  <tr>
                    <th className="px-3 py-2">Experiment</th>
                    <th className="px-3 py-2">Model</th>
                    <th className="px-3 py-2 text-right">Macro-F1</th>
                    <th className="px-3 py-2 text-right">Attack Recall</th>
                    <th className="px-3 py-2 text-right">False Alarm</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/80">
                  {unseenEval.map((row, idx) => (
                    <tr key={`${row.experiment}-${row.model}-${idx}`} className="hover:bg-slate-800/30">
                      <td className="px-3 py-2 font-mono text-[11px] text-slate-300">{row.experiment}</td>
                      <td className="px-3 py-2 font-medium text-slate-200">{row.model}</td>
                      <td className="px-3 py-2 text-right font-mono tabular-nums text-sky-300">
                        {fmtMetric(row.macro_f1, 4)}
                      </td>
                      <td className="px-3 py-2 text-right font-mono tabular-nums text-emerald-300">
                        {fmtMetric(row.attack_recall, 4)}
                      </td>
                      <td className="px-3 py-2 text-right font-mono tabular-nums text-rose-300">
                        {fmtMetric(row.false_alarm, 4)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
