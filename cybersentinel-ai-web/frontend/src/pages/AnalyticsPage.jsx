import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Activity,
  AlertCircle,
  BarChart3,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Cpu,
  Database,
  Filter,
  GitBranch,
  RefreshCw,
  ShieldCheck,
  Sliders,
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
  getAnalyticsConfusionMatrix,
  getAnalyticsFeatures,
  getAnalyticsResults,
  getAnalyticsSummary,
} from '../lib/api.js';
import { ALL_CLASSES, getAttackMeta } from '../lib/types.js';
import StatCard from '../components/StatCard.jsx';
import { AttackBadge } from '../components/StatusBadge.jsx';
import ModelComparisonChart from '../components/ModelComparisonChart.jsx';
import ConfusionMatrixCard from '../components/ConfusionMatrixCard.jsx';
import HonestLimitsPanel from '../components/HonestLimitsPanel.jsx';

const EVOLUTION_STATUS_STYLES = {
  diagnosed_defect: {
    label: 'Diagnosed Defect',
    cls: 'border-red-500/40 bg-red-500/15 text-red-300',
  },
  methodology_fix: {
    label: 'Methodology Fix',
    cls: 'border-sky-500/40 bg-sky-500/15 text-sky-300',
  },
  architecture_fix: {
    label: 'Architecture Fix',
    cls: 'border-amber-500/40 bg-amber-500/15 text-amber-300',
  },
  breadth_with_caveat: {
    label: '7-Class + Caveat',
    cls: 'border-purple-500/40 bg-purple-500/15 text-purple-300',
  },
  shipped_model: {
    label: 'Shipped Model',
    cls: 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300',
  },
};

function ClassDistributionTooltip({ active, payload }) {
  if (!active || !payload || !payload.length) return null;
  const item = payload[0].payload;
  return (
    <div className="rounded-lg border border-slate-700 bg-[#0b1120]/95 px-3 py-2 text-xs shadow-xl">
      <p className="font-semibold text-slate-100">{item.label}</p>
      <p className="mt-1 font-mono text-slate-300">
        Total: <strong className="text-white">{item.total.toLocaleString()}</strong> ({item.pct}%)
      </p>
      <p className="font-mono text-slate-400">Train: {item.train.toLocaleString()}</p>
      <p className="font-mono text-slate-400">Test Unseen: {item.testUnseen.toLocaleString()}</p>
    </div>
  );
}

function MiTooltip({ active, payload }) {
  if (!active || !payload || !payload.length) return null;
  const item = payload[0].payload;
  return (
    <div className="rounded-lg border border-slate-700 bg-[#0b1120]/95 px-3 py-2 text-xs shadow-xl">
      <p className="font-mono font-semibold text-sky-300">{item.feature}</p>
      <p className="mt-1 font-mono text-slate-200">MI Score: {item.mi.toFixed(5)}</p>
    </div>
  );
}

export default function AnalyticsPage() {
  const [summary, setSummary] = useState(null);
  const [results, setResults] = useState(null);
  const [featuresData, setFeaturesData] = useState(null);
  const [confusionData, setConfusionData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [showDroppedDetails, setShowDroppedDetails] = useState(false);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const [sumRes, resRes, featRes, cmRes] = await Promise.all([
        getAnalyticsSummary(),
        getAnalyticsResults(),
        getAnalyticsFeatures(),
        getAnalyticsConfusionMatrix(),
      ]);
      setSummary(sumRes);
      setResults(resRes);
      setFeaturesData(featRes);
      setConfusionData(cmRes);
    } catch (err) {
      setError(err?.message || 'Failed to load verified analytics from backend.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const headline = summary?.headline_metrics || {};
  const v4Dataset = summary?.datasets?.all_flows_v4;
  const realTrain = summary?.datasets?.real_benign_train;
  const realHoldout = summary?.datasets?.real_benign_holdout;
  const modelMeta = summary?.model || {};
  const selection = featuresData?.selection || {};
  const thresholds = featuresData?.thresholds || modelMeta?.thresholds || {};
  const featureGroups = featuresData?.feature_groups || {};

  // Build 7-class distribution rows from all_flows_v4.csv counts
  const classDistRows = useMemo(() => {
    const totalCounts = v4Dataset?.class_counts_total || {};
    const trainCounts = v4Dataset?.class_counts_train || {};
    const testCounts = v4Dataset?.class_counts_test_unseen || {};
    const grandTotal = v4Dataset?.total_flows || 37388;

    return ALL_CLASSES.map((cls) => {
      const meta = getAttackMeta(cls);
      const total = Number(totalCounts[cls] || 0);
      const train = Number(trainCounts[cls] || 0);
      const testUnseen = Number(testCounts[cls] || 0);
      const pct = grandTotal > 0 ? ((total / grandTotal) * 100).toFixed(2) : '0.00';
      return {
        cls,
        label: meta.label,
        shortLabel: meta.shortLabel,
        color: meta.color,
        total,
        train,
        testUnseen,
        pct,
      };
    }).sort((a, b) => b.total - a.total);
  }, [v4Dataset]);

  // Build 22 selected features sorted by MI score
  const miChartData = useMemo(() => {
    const scores = selection?.mi_scores || {};
    const selectedList = selection?.selected || modelMeta?.features || [];
    return selectedList
      .map((feat) => ({
        feature: feat,
        mi: Number(scores[feat] ?? 0),
      }))
      .sort((a, b) => b.mi - a.mi);
  }, [selection, modelMeta]);

  const f1ByKEntries = useMemo(() => {
    const map = selection?.f1_by_k || {};
    return Object.entries(map)
      .map(([k, f1]) => ({ k: Number(k), f1: Number(f1) }))
      .sort((a, b) => a.k - b.k);
  }, [selection]);

  const scanMinPorts = thresholds.SCAN_MIN_PORTS ?? thresholds.scan_min_ports ?? 50;
  const floodMinHalfOpen = thresholds.FLOOD_MIN_HALFOPEN ?? thresholds.flood_min_halfopen ?? 60;
  const floodMaxPorts = thresholds.FLOOD_MAX_PORTS ?? thresholds.flood_max_ports ?? 3;

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-800 pb-4">
        <div>
          <div className="flex items-center gap-2">
            <BarChart3 className="h-5 w-5 text-emerald-400" />
            <h1 className="text-xl font-bold tracking-tight text-slate-100">
              Dataset &amp; Model Analytics
            </h1>
            <span className="rounded border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 font-mono text-[11px] font-semibold text-emerald-300">
              {modelMeta.version || 'v5'} {modelMeta.algorithm || 'XGBoost'} + Hybrid Rules
            </span>
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Verified numbers parsed directly from{' '}
            <code className="text-slate-300">results/rules_vs_ml.csv</code>,{' '}
            <code className="text-slate-300">results/shared_eval.json</code>,{' '}
            <code className="text-slate-300">models/best_meta.json</code>,{' '}
            <code className="text-slate-300">all_flows_v4.csv</code>, and{' '}
            <code className="text-slate-300">real_benign_*_flows.csv</code> — including honest
            limits and the diagnosed 1.0 trap.
          </p>
        </div>

        <button
          type="button"
          onClick={loadAll}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-[#0d1322] px-3 py-1.5 text-xs font-medium text-slate-200 transition-colors hover:border-slate-600 hover:bg-slate-800 disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
          <span>{loading ? 'Loading...' : 'Refresh Analytics'}</span>
        </button>
      </div>

      {error && (
        <div className="flex items-start gap-2.5 rounded-xl border border-red-500/40 bg-red-950/30 p-4 text-xs text-red-200">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-400" />
          <div>
            <p className="font-semibold">Unable to fetch analytics endpoints</p>
            <p className="mt-0.5 text-red-300/90">{error}</p>
          </div>
        </div>
      )}

      {/* Headline Verified KPIs */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <StatCard
          title="Hybrid Macro-F1"
          value={headline.macro_f1 !== undefined ? Number(headline.macro_f1).toFixed(3) : '0.948'}
          subtitle={`ML-only: ${headline.ml_only_macro_f1 ?? 0.797} · Rules: ${headline.rules_only_macro_f1 ?? 0.412}`}
          icon={BarChart3}
          tone="info"
        />
        <StatCard
          title="Hybrid Attack Detection"
          value={headline.attack_detection !== undefined ? Number(headline.attack_detection).toFixed(3) : '0.989'}
          subtitle="Combined unseen rounds 9/10/12"
          icon={ShieldCheck}
          tone="normal"
        />
        <StatCard
          title="Hybrid False-Alarm Rate"
          value={headline.false_alarm_rate !== undefined ? Number(headline.false_alarm_rate).toFixed(3) : '0.001'}
          subtitle="0.10% on unseen lab normal"
          icon={Activity}
          tone="normal"
        />
        <StatCard
          title="v5 Real-Browsing Specificity"
          value={headline.specificity !== undefined ? Number(headline.specificity).toFixed(2) : '0.97'}
          subtitle={`Exact 0.9717 (n=${realHoldout?.total_flows?.toLocaleString() || '2,300'}) · v4 was 0.19`}
          icon={CheckCircle2}
          tone="normal"
        />
        <StatCard
          title="v5 Lab Detection"
          value={headline.lab_detection !== undefined ? Number(headline.lab_detection).toFixed(3) : '0.966'}
          subtitle="Exact 0.9656 on test_unseen (no regression)"
          icon={Cpu}
          tone="warning"
        />
      </div>

      {/* Section 1: Dataset Composition (37,388 flows, 7 classes) */}
      <section className="soc-panel p-5">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-800 pb-4">
          <div>
            <div className="flex items-center gap-2">
              <Database className="h-4 w-4 text-sky-400" />
              <h2 className="text-base font-semibold text-slate-100">
                Dataset Overview — {(v4Dataset?.total_flows || 37388).toLocaleString()} Lab Flows &amp;{' '}
                {modelMeta.classes_count || 7} Classes
              </h2>
            </div>
            <p className="mt-1 text-xs text-slate-400">
              Master dataset <code className="text-slate-300">all_flows_v4.csv</code> (
              {v4Dataset?.columns_count || 49} columns, rounds{' '}
              {(v4Dataset?.rounds?.all || [3, 4, 5, 6, 7, 8, 9, 10, 11, 12]).join(', ')}) paired with real-browsing
              captures on <code className="text-slate-300">enp0s3</code> for v5 specificity training &amp; holdout.
            </p>
          </div>
          <div className="flex flex-wrap gap-2 font-mono text-[11px]">
            <span className="rounded border border-slate-700 bg-slate-800/80 px-2 py-1 text-slate-200">
              all_flows_v4: {(v4Dataset?.total_flows || 37388).toLocaleString()}
            </span>
            <span className="rounded border border-sky-500/30 bg-sky-500/10 px-2 py-1 text-sky-300">
              train: {(v4Dataset?.splits?.train || 28393).toLocaleString()} (dedup{' '}
              {(v4Dataset?.train_deduplicated_flows || 21840).toLocaleString()})
            </span>
            <span className="rounded border border-emerald-500/30 bg-emerald-500/10 px-2 py-1 text-emerald-300">
              test_unseen: {(v4Dataset?.splits?.test_unseen || 8995).toLocaleString()}
            </span>
          </div>
        </div>

        {/* Real Benign Captures Strip */}
        <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-3">
          <div className="soc-subpanel p-3.5">
            <p className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
              Lab Master Dataset (all_flows_v4.csv)
            </p>
            <p className="mt-1 font-mono text-lg font-semibold text-slate-100">
              {(v4Dataset?.total_flows || 37388).toLocaleString()} flows
            </p>
            <p className="mt-1 text-xs text-slate-400">
              Train rounds: {(v4Dataset?.rounds?.train || [3, 4, 5, 6, 7, 8, 11]).join(', ')} · Unseen
              test rounds: {(v4Dataset?.rounds?.test_unseen || [9, 10, 12]).join(', ')}
            </p>
          </div>
          <div className="soc-subpanel p-3.5">
            <p className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
              Real Benign Train (v5 Normal Retrain)
            </p>
            <p className="mt-1 font-mono text-lg font-semibold text-emerald-300">
              {(realTrain?.total_flows || 4972).toLocaleString()} flows
            </p>
            <p className="mt-1 text-xs text-slate-400">
              <code className="text-slate-300">{realTrain?.filename || 'real_benign_train_flows.csv'}</code> ·{' '}
              {realTrain?.interface || 'enp0s3'}
            </p>
          </div>
          <div className="soc-subpanel p-3.5">
            <p className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
              Real Benign Holdout (OOD Specificity)
            </p>
            <p className="mt-1 font-mono text-lg font-semibold text-emerald-300">
              {(realHoldout?.total_flows || 2300).toLocaleString()} flows
            </p>
            <p className="mt-1 text-xs text-slate-400">
              <code className="text-slate-300">{realHoldout?.filename || 'real_benign_holdout_flows.csv'}</code> ·{' '}
              v5 specificity 0.9717
            </p>
          </div>
        </div>

        {/* 7-Class Distribution Chart & Table */}
        <div className="mt-4 grid grid-cols-1 gap-5 lg:grid-cols-12">
          <div className="h-[280px] lg:col-span-6">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={classDistRows}
                layout="vertical"
                margin={{ top: 6, right: 20, left: 20, bottom: 6 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" horizontal={false} />
                <XAxis
                  type="number"
                  tick={{ fill: '#94a3b8', fontSize: 11 }}
                  axisLine={{ stroke: '#334155' }}
                  tickLine={false}
                />
                <YAxis
                  type="category"
                  dataKey="shortLabel"
                  width={90}
                  tick={{ fill: '#cbd5e1', fontSize: 11, fontFamily: 'monospace' }}
                  axisLine={{ stroke: '#334155' }}
                  tickLine={false}
                />
                <Tooltip content={<ClassDistributionTooltip />} cursor={{ fill: '#1e293b', opacity: 0.45 }} />
                <Bar dataKey="total" radius={[0, 4, 4, 0]} maxBarSize={24}>
                  {classDistRows.map((entry) => (
                    <Cell key={entry.cls} fill={entry.color} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>

          <div className="overflow-x-auto rounded-lg border border-slate-800 bg-[#111827] lg:col-span-6">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-800 text-[11px] uppercase tracking-wider text-slate-400">
                  <th className="px-3 py-2.5 font-medium">Class (7)</th>
                  <th className="px-3 py-2.5 text-right font-medium">Total</th>
                  <th className="px-3 py-2.5 text-right font-medium">Train</th>
                  <th className="px-3 py-2.5 text-right font-medium">Test Unseen</th>
                  <th className="px-3 py-2.5 text-right font-medium">Share</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/80">
                {classDistRows.map((row) => (
                  <tr key={row.cls} className="hover:bg-slate-800/30">
                    <td className="px-3 py-2">
                      <AttackBadge label={row.cls} size="xs" />
                    </td>
                    <td className="px-3 py-2 text-right font-mono font-semibold tabular-nums text-slate-100">
                      {row.total.toLocaleString()}
                    </td>
                    <td className="px-3 py-2 text-right font-mono tabular-nums text-slate-300">
                      {row.train.toLocaleString()}
                    </td>
                    <td className="px-3 py-2 text-right font-mono tabular-nums text-slate-300">
                      {row.testUnseen.toLocaleString()}
                    </td>
                    <td className="px-3 py-2 text-right font-mono tabular-nums text-slate-400">
                      {row.pct}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      {/* Section 2: XGBoost 66 -> 22 Feature Selection, MI Scores & Hybrid Rule Thresholds */}
      <section className="soc-panel p-5">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-800 pb-4">
          <div>
            <div className="flex items-center gap-2">
              <Filter className="h-4 w-4 text-emerald-400" />
              <h2 className="text-base font-semibold text-slate-100">
                Feature Pipeline (66 → 22 Selected Features) &amp; Hybrid Rule Thresholds
              </h2>
            </div>
            <p className="mt-1 text-xs text-slate-400">
              Started with{' '}
              <span className="font-mono text-slate-200">{selection.n_start ?? 66}</span> engineered
              features ({featureGroups?.counts?.nfstream ?? 47} NFStream +{' '}
              {featureGroups?.counts?.engineered ?? 13} ratio/duration +{' '}
              {featureGroups?.counts?.window ?? 6} 10s window), dropped{' '}
              <span className="font-mono text-amber-300">
                {selection.dropped_constant_count ?? 9}
              </span>{' '}
              zero-variance constants and{' '}
              <span className="font-mono text-amber-300">
                {selection.dropped_correlated_count ?? 35}
              </span>{' '}
              redundant correlated features (&gt;0.95), keeping{' '}
              <span className="font-mono text-emerald-300">
                {selection.selected_count ?? modelMeta.features_count ?? 22}
              </span>{' '}
              features (working k=22 over minimal lab k={selection.minimal_k_in_lab ?? 3} to retain
              slowloris/webattack signal).
            </p>
          </div>
        </div>

        {/* Hybrid Rule Thresholds Card */}
        <div className="mt-4 rounded-xl border border-emerald-500/30 bg-emerald-500/5 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Sliders className="h-4 w-4 text-emerald-400" />
              <h3 className="text-sm font-semibold text-emerald-200">
                Hybrid Behaviour-Rule Thresholds (10s Per-Source Sliding Window)
              </h3>
            </div>
            <span className="rounded border border-emerald-500/30 bg-emerald-500/15 px-2 py-0.5 font-mono text-[10px] font-semibold text-emerald-300">
              v5 Re-Grounded on Real Benign Traffic
            </span>
          </div>

          <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="rounded-lg border border-slate-800 bg-[#0d1322] p-3">
              <p className="font-mono text-[11px] text-slate-400">SCAN_MIN_PORTS</p>
              <p className="mt-1 font-mono text-xl font-bold text-amber-300">
                {scanMinPorts}
              </p>
              <p className="mt-0.5 text-[11px] text-slate-400">
                <code className="text-slate-300">win_dst_ports_10s &gt;= {scanMinPorts}</code> → overrides to{' '}
                <code className="text-yellow-300">scan</code> (was 10 in v4)
              </p>
            </div>
            <div className="rounded-lg border border-slate-800 bg-[#0d1322] p-3">
              <p className="font-mono text-[11px] text-slate-400">FLOOD_MIN_HALFOPEN</p>
              <p className="mt-1 font-mono text-xl font-bold text-red-300">
                {floodMinHalfOpen}
              </p>
              <p className="mt-0.5 text-[11px] text-slate-400">
                <code className="text-slate-300">win_half_open_10s &gt;= {floodMinHalfOpen}</code> (was 20 in v4)
              </p>
            </div>
            <div className="rounded-lg border border-slate-800 bg-[#0d1322] p-3">
              <p className="font-mono text-[11px] text-slate-400">FLOOD_MAX_PORTS</p>
              <p className="mt-1 font-mono text-xl font-bold text-red-300">
                {floodMaxPorts}
              </p>
              <p className="mt-0.5 text-[11px] text-slate-400">
                <code className="text-slate-300">win_dst_ports_10s &lt;= {floodMaxPorts}</code> → overrides to{' '}
                <code className="text-red-300">synflood</code>
              </p>
            </div>
          </div>

          {thresholds.rationale && (
            <p className="mt-2.5 text-xs text-slate-300">{thresholds.rationale}</p>
          )}
        </div>

        {/* MI Scores Chart + f1_by_k */}
        <div className="mt-5 grid grid-cols-1 gap-5 lg:grid-cols-12">
          <div className="lg:col-span-7">
            <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-300">
              Mutual Information (MI) Scores — 22 Selected XGBoost Features
            </h3>
            <div className="h-[420px] rounded-lg border border-slate-800 bg-[#111827] p-3">
              {miChartData.length > 0 ? (
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={miChartData}
                    layout="vertical"
                    margin={{ top: 4, right: 20, left: 20, bottom: 4 }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" horizontal={false} />
                    <XAxis
                      type="number"
                      domain={[0, 1.15]}
                      tick={{ fill: '#94a3b8', fontSize: 11 }}
                      axisLine={{ stroke: '#334155' }}
                      tickLine={false}
                    />
                    <YAxis
                      type="category"
                      dataKey="feature"
                      width={165}
                      tick={{ fill: '#cbd5e1', fontSize: 10, fontFamily: 'monospace' }}
                      axisLine={{ stroke: '#334155' }}
                      tickLine={false}
                    />
                    <Tooltip content={<MiTooltip />} cursor={{ fill: '#1e293b', opacity: 0.45 }} />
                    <Bar dataKey="mi" fill="#38bdf8" radius={[0, 3, 3, 0]} maxBarSize={14} />
                  </BarChart>
                </ResponsiveContainer>
              ) : (
                <div className="flex h-full items-center justify-center text-xs text-slate-500">
                  Loading MI scores...
                </div>
              )}
            </div>
          </div>

          <div className="space-y-4 lg:col-span-5">
            {/* F1 by k */}
            <div className="rounded-lg border border-slate-800 bg-[#111827] p-4">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                Validation Macro-F1 by Feature Count (k)
              </h3>
              <p className="mt-1 text-[11px] text-slate-400">
                Train rounds {selection.train_rounds?.join(', ') || '3, 4, 5'} → test round{' '}
                {selection.test_round ?? 6}. k=22 retains non-flood/non-scan features without
                hurting F1.
              </p>
              <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-2">
                {f1ByKEntries.map(({ k, f1 }) => {
                  const isWorking = k === (selection.working_k ?? 22);
                  return (
                    <div
                      key={k}
                      className={`rounded-md border px-2.5 py-2 font-mono text-xs ${
                        isWorking
                          ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
                          : 'border-slate-800 bg-[#0d1322] text-slate-300'
                      }`}
                    >
                      <span className="text-[10px] text-slate-400">k = {k}</span>
                      <div className="font-semibold tabular-nums">{f1.toFixed(4)}</div>
                    </div>
                  );
                })}
              </div>
            </div>

            {/* Expandable Dropped Features */}
            <div className="rounded-lg border border-slate-800 bg-[#111827] p-4">
              <button
                type="button"
                onClick={() => setShowDroppedDetails((p) => !p)}
                className="flex w-full items-center justify-between text-left"
              >
                <div>
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                    Pruned Features ({(selection.dropped_constant_count ?? 9) + (selection.dropped_correlated_count ?? 35)} dropped)
                  </h3>
                  <p className="mt-0.5 text-[11px] text-slate-400">
                    {selection.dropped_constant_count ?? 9} constant +{' '}
                    {selection.dropped_correlated_count ?? 35} collinear (&gt;0.95)
                  </p>
                </div>
                {showDroppedDetails ? (
                  <ChevronUp className="h-4 w-4 text-slate-400" />
                ) : (
                  <ChevronDown className="h-4 w-4 text-slate-400" />
                )}
              </button>

              {showDroppedDetails && (
                <div className="mt-3 max-h-60 space-y-3 overflow-y-auto border-t border-slate-800 pt-3 text-[11px]">
                  <div>
                    <p className="font-semibold text-amber-300">Dropped Constant (9):</p>
                    <p className="mt-1 font-mono leading-relaxed text-slate-400">
                      {(selection.dropped_constant || []).join(', ')}
                    </p>
                  </div>
                  <div>
                    <p className="font-semibold text-amber-300">Dropped Correlated &gt;0.95 (35):</p>
                    <ul className="mt-1 space-y-1 font-mono text-slate-400">
                      {(selection.dropped_correlated || []).map((pair) => (
                        <li key={pair.dropped}>
                          {pair.dropped}{' '}
                          <span className="text-slate-500">
                            (corr {pair.corr} with {pair.kept})
                          </span>
                        </li>
                      ))}
                    </ul>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      </section>

      {/* Section 3: Model Comparison + Wilson CIs + v4->v5 + Diagnosed 1.0 Trap */}
      <ModelComparisonChart results={results} summary={summary} />

      {/* Section 4: 5-Version Evolution Timeline (including v1 Diagnostic Checks) */}
      <section className="soc-panel p-5">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-800 pb-4">
          <div>
            <div className="flex items-center gap-2">
              <GitBranch className="h-4 w-4 text-sky-400" />
              <h2 className="text-base font-semibold text-slate-100">
                5-Version Evolution Timeline — Diagnosing &amp; Fixing Two Fake Results
              </h2>
            </div>
            <p className="mt-1 text-xs text-slate-400">
              How CyberSentinel progressed from an inflated 1.000 split through unseen-setting
              evaluation, behaviour-rule hybrid rescue, 7-class expansion, and v5 real-traffic
              specificity hardening.
            </p>
          </div>
        </div>

        <div className="mt-4 space-y-4">
          {(summary?.evolution || []).map((stage, idx) => {
            const st =
              EVOLUTION_STATUS_STYLES[stage.status] || EVOLUTION_STATUS_STYLES.methodology_fix;
            return (
              <div
                key={stage.version}
                className="relative rounded-xl border border-slate-800 bg-[#111827] p-4"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="flex items-center gap-2.5">
                    <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-slate-700 bg-slate-800 font-mono text-xs font-bold text-slate-200">
                      {idx + 1}
                    </span>
                    <div>
                      <h3 className="text-sm font-semibold text-slate-100">{stage.title}</h3>
                      <span className="font-mono text-[10px] uppercase text-slate-500">
                        Stage: {stage.version}
                      </span>
                    </div>
                  </div>
                  <span
                    className={`rounded border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider ${st.cls}`}
                  >
                    {st.label}
                  </span>
                </div>

                <p className="mt-2.5 text-xs leading-relaxed text-slate-300">{stage.summary}</p>

                {/* v1 Diagnostic Checks */}
                {Array.isArray(stage.diagnostic_checks) && stage.diagnostic_checks.length > 0 && (
                  <div className="mt-3 overflow-x-auto rounded-lg border border-red-500/25 bg-[#0b1120]">
                    <div className="border-b border-red-500/20 bg-red-500/10 px-3 py-1.5 text-[11px] font-semibold text-red-200">
                      v1 Root-Cause Diagnostic Checks (Proving Duplicate Settings, Not Code Leak)
                    </div>
                    <table className="w-full text-left text-xs">
                      <thead>
                        <tr className="border-b border-slate-800 text-[10px] uppercase tracking-wider text-slate-400">
                          <th className="px-3 py-2">Diagnostic Check</th>
                          <th className="px-3 py-2">Observed Result</th>
                          <th className="px-3 py-2">Scientific Meaning</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-800/70">
                        {stage.diagnostic_checks.map((chk) => (
                          <tr key={chk.check}>
                            <td className="px-3 py-2 font-medium text-slate-200">{chk.check}</td>
                            <td className="px-3 py-2 font-mono font-semibold text-amber-300">
                              {chk.result}
                            </td>
                            <td className="px-3 py-2 text-slate-400">{chk.meaning}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                {/* Stage Key Numbers */}
                {stage.key_numbers && (
                  <div className="mt-3 flex flex-wrap gap-2">
                    {Object.entries(stage.key_numbers).map(([k, v]) => (
                      <span
                        key={k}
                        className="rounded border border-slate-700/80 bg-[#0d1322] px-2.5 py-1 font-mono text-[11px] text-slate-300"
                      >
                        <span className="text-slate-500">{k}: </span>
                        <strong className="text-emerald-300">{String(v)}</strong>
                      </span>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </section>

      {/* Section 5: Confusion Matrices & EDA Artifacts */}
      <ConfusionMatrixCard figuresData={confusionData} loading={loading} />

      {/* Section 6: Honest Limitations & Reality-Gap Table */}
      <HonestLimitsPanel
        limitations={summary?.honest_limitations || []}
        realityGapTable={summary?.reality_gap_table || []}
        bottomLine={summary?.bottom_line || ''}
      />
    </div>
  );
}
