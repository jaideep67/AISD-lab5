import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Bot,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Copy,
  Cpu,
  Database,
  FileSearch,
  Lock,
  ShieldAlert,
  ShieldCheck,
  Terminal,
  Wrench,
  XCircle,
} from 'lucide-react';
import { AttackBadge, SeverityBadge } from './StatusBadge.jsx';

const TOOL_META = {
  get_incident: {
    step: 'Step 1',
    title: 'get_incident(attacker_ip)',
    icon: ShieldAlert,
    description: 'Aggregated incident context from runtime tracker or reference dataset.',
  },
  query_flows: {
    step: 'Step 2',
    title: 'query_flows(src_ip, label, limit)',
    icon: Database,
    description: 'Matched flow records and targeted destination ports for this source IP.',
  },
  explain_flow: {
    step: 'Step 3',
    title: 'explain_flow(flow_id, alert)',
    icon: FileSearch,
    description: '22-feature deviation against normal medians and hybrid rule thresholds.',
  },
};

function renderDataSourcePill(dataSource) {
  const src = String(dataSource || 'unknown');
  const isInsufficient = src.includes('insufficient');
  const isRuntime = src === 'runtime';
  const cls = isInsufficient
    ? 'border-amber-500/35 bg-amber-500/10 text-amber-300'
    : isRuntime
    ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-300'
    : 'border-sky-500/35 bg-sky-500/10 text-sky-300';

  return (
    <span className={`rounded border px-1.5 py-0.5 font-mono text-[10px] ${cls}`}>
      source: {src}
    </span>
  );
}

function ToolStructuredBody({ tool, output }) {
  if (!output || typeof output !== 'object') {
    return <p className="text-xs text-slate-400">No structured output returned.</p>;
  }

  if (tool === 'get_incident') {
    return (
      <div className="space-y-2 text-xs">
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          <div className="rounded border border-slate-800 bg-[#0d1322] px-2.5 py-1.5">
            <p className="text-[10px] uppercase tracking-wider text-slate-400">Incident Found</p>
            <p className={`mt-0.5 font-mono font-semibold ${output.found ? 'text-emerald-300' : 'text-amber-300'}`}>
              {output.found ? 'YES' : 'NO'}
            </p>
          </div>
          <div className="rounded border border-slate-800 bg-[#0d1322] px-2.5 py-1.5">
            <p className="text-[10px] uppercase tracking-wider text-slate-400">Attack Flows</p>
            <p className="mt-0.5 font-mono font-semibold tabular-nums text-slate-100">
              {output.flows ?? 0}
            </p>
          </div>
          <div className="rounded border border-slate-800 bg-[#0d1322] px-2.5 py-1.5">
            <p className="text-[10px] uppercase tracking-wider text-slate-400">Distinct Ports</p>
            <p className="mt-0.5 font-mono font-semibold tabular-nums text-slate-100">
              {output.distinct_ports ?? 0}
            </p>
          </div>
          <div className="rounded border border-slate-800 bg-[#0d1322] px-2.5 py-1.5">
            <p className="text-[10px] uppercase tracking-wider text-slate-400">Victims</p>
            <p className="mt-0.5 font-mono font-semibold tabular-nums text-slate-100">
              {output.victims ?? 0}
            </p>
          </div>
        </div>

        {(output.attacks || output.first_seen || output.last_seen) && (
          <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-300">
            {output.attacks && (
              <span>
                Attacks: <span className="font-mono text-slate-100">{output.attacks}</span>
              </span>
            )}
            {output.first_seen && (
              <span>
                Window:{' '}
                <span className="font-mono tabular-nums text-slate-100">
                  {output.first_seen} → {output.last_seen || output.first_seen}
                </span>
              </span>
            )}
          </div>
        )}

        {output.note && (
          <p className="rounded border border-amber-500/25 bg-amber-500/5 px-2.5 py-1.5 text-[11px] text-amber-200">
            {output.note}
          </p>
        )}
      </div>
    );
  }

  if (tool === 'query_flows') {
    const flows = Array.isArray(output.flows) ? output.flows : [];
    const samplePorts = Array.isArray(output.sample_ports) ? output.sample_ports : [];

    return (
      <div className="space-y-2 text-xs">
        <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-300">
          <span>
            Matched flows:{' '}
            <strong className="font-mono tabular-nums text-slate-100">{output.matched ?? 0}</strong>
          </span>
          <span>
            Returned:{' '}
            <strong className="font-mono tabular-nums text-slate-100">{output.returned ?? 0}</strong>
          </span>
          {samplePorts.length > 0 && (
            <div className="flex flex-wrap items-center gap-1">
              <span className="text-slate-400">Sample ports:</span>
              {samplePorts.slice(0, 8).map((port) => (
                <span
                  key={port}
                  className="rounded border border-slate-700 bg-slate-800/80 px-1.5 py-0.5 font-mono text-[10px] tabular-nums text-slate-200"
                >
                  {port}
                </span>
              ))}
            </div>
          )}
        </div>

        {flows.length > 0 ? (
          <div className="max-h-44 overflow-auto rounded border border-slate-800 bg-[#0d1322]">
            <table className="w-full border-collapse text-left text-[11px]">
              <thead className="border-b border-slate-800 bg-[#090e1a] text-[10px] uppercase tracking-wider text-slate-400">
                <tr>
                  <th className="px-2.5 py-1.5 font-medium">Flow ID</th>
                  <th className="px-2.5 py-1.5 font-medium">Time</th>
                  <th className="px-2.5 py-1.5 font-medium">Target</th>
                  <th className="px-2.5 py-1.5 font-medium">Label</th>
                  <th className="px-2.5 py-1.5 text-right font-medium">Ports/10s</th>
                  <th className="px-2.5 py-1.5 text-right font-medium">HalfOpen/10s</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {flows.map((fl, idx) => (
                  <tr key={fl.flow_id || idx} className="hover:bg-slate-800/30">
                    <td className="whitespace-nowrap px-2.5 py-1.5 font-mono text-slate-300">
                      {fl.flow_id || '—'}
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-1.5 font-mono tabular-nums text-slate-400">
                      {fl.time || '—'}
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-1.5 font-mono tabular-nums text-slate-200">
                      {fl.dst_ip || '—'}:{fl.dst_port ?? '—'}
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-1.5 font-mono text-slate-200">
                      {fl.label || '—'}
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-1.5 text-right font-mono tabular-nums text-slate-300">
                      {fl.win_dst_ports_10s ?? '—'}
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-1.5 text-right font-mono tabular-nums text-slate-300">
                      {fl.win_half_open_10s ?? '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="rounded border border-amber-500/25 bg-amber-500/5 px-2.5 py-1.5 text-[11px] text-amber-200">
            {output.note || 'No matching flow records found in runtime state or test_unseen.'}
          </p>
        )}
      </div>
    );
  }

  if (tool === 'explain_flow') {
    const topFeatures = Array.isArray(output.top_features) ? output.top_features : [];

    return (
      <div className="space-y-2.5 text-xs">
        <div className="flex flex-wrap items-center gap-2 text-[11px]">
          <span
            className={`rounded border px-2 py-0.5 font-mono font-semibold ${
              output.rule_fired
                ? 'border-amber-500/40 bg-amber-500/15 text-amber-300'
                : 'border-slate-700 bg-slate-800 text-slate-300'
            }`}
          >
            {output.rule_fired ? `RULE FIRED: ${output.rule_label}` : 'No Behaviour Rule Fired'}
          </span>
          <span className="rounded border border-slate-700 bg-slate-800/70 px-2 py-0.5 font-mono text-slate-300">
            features inspected: {output.model_features_inspected ?? 0}
          </span>
          {output.ml_label && (
            <span className="rounded border border-slate-700 bg-slate-800/70 px-2 py-0.5 font-mono text-slate-300">
              ML: {output.ml_label}
              {typeof output.confidence === 'number' ? ` (${output.confidence.toFixed(3)})` : ''}
            </span>
          )}
        </div>

        {output.rule_reason && (
          <p className="text-[11px] text-slate-300">
            <span className="font-medium text-slate-400">Rule evaluation: </span>
            <span className="font-mono text-slate-200">{output.rule_reason}</span>
          </p>
        )}

        {topFeatures.length > 0 ? (
          <div className="max-h-48 overflow-auto rounded border border-slate-800 bg-[#0d1322]">
            <table className="w-full border-collapse text-left text-[11px]">
              <thead className="border-b border-slate-800 bg-[#090e1a] text-[10px] uppercase tracking-wider text-slate-400">
                <tr>
                  <th className="px-2.5 py-1.5 font-medium">Feature</th>
                  <th className="px-2.5 py-1.5 text-right font-medium">Value</th>
                  <th className="px-2.5 py-1.5 text-right font-medium">Normal Median</th>
                  <th className="px-2.5 py-1.5 text-right font-medium">MI Score</th>
                  <th className="px-2.5 py-1.5 font-medium">Attribution Reason</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {topFeatures.map((feat) => (
                  <tr key={feat.feature} className="hover:bg-slate-800/30">
                    <td className="whitespace-nowrap px-2.5 py-1.5 font-mono text-emerald-300">
                      {feat.feature}
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-1.5 text-right font-mono tabular-nums text-slate-100">
                      {feat.value}
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-1.5 text-right font-mono tabular-nums text-slate-400">
                      {feat.normal_median}
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-1.5 text-right font-mono tabular-nums text-slate-400">
                      {feat.mi_score}
                    </td>
                    <td className="px-2.5 py-1.5 text-slate-300">{feat.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="rounded border border-amber-500/25 bg-amber-500/5 px-2.5 py-1.5 text-[11px] text-amber-200">
            {output.note || 'No 22-feature vector available for feature-level attribution.'}
          </p>
        )}
      </div>
    );
  }

  return (
    <pre className="overflow-auto rounded border border-slate-800 bg-[#070b14] p-2.5 font-mono text-[11px] text-slate-300">
      {JSON.stringify(output, null, 2)}
    </pre>
  );
}

export default function TriageCard({
  investigation = null,
  loading = false,
  submittingDecision = false,
  onSubmitDecision,
  decisionError = '',
  lastAuditEntry = null,
}) {
  const [analyst, setAnalyst] = useState('soc-analyst');
  const [note, setNote] = useState('');
  const [validationError, setValidationError] = useState('');
  const [copiedRule, setCopiedRule] = useState(false);
  const [rawExpanded, setRawExpanded] = useState({});

  useEffect(() => {
    setNote('');
    setValidationError('');
    setCopiedRule(false);
    setRawExpanded({});
  }, [investigation?.investigation_id]);

  const handleCopyRule = async () => {
    if (!investigation?.mock_block_rule) return;
    try {
      await navigator.clipboard.writeText(investigation.mock_block_rule);
      setCopiedRule(true);
      setTimeout(() => setCopiedRule(false), 1800);
    } catch {
      // Clipboard API may be unavailable in non-HTTPS contexts; ignore silently
    }
  };

  const handleDecisionClick = async (decision) => {
    const trimmedAnalyst = analyst.trim();
    if (!trimmedAnalyst) {
      setValidationError('Analyst name is required before logging a HITL decision.');
      return;
    }
    setValidationError('');
    if (onSubmitDecision && investigation?.investigation_id) {
      await onSubmitDecision({
        investigation_id: investigation.investigation_id,
        decision,
        analyst: trimmedAnalyst,
        note: note.trim(),
      });
    }
  };

  if (loading) {
    return (
      <div className="soc-panel flex min-h-[420px] flex-col items-center justify-center p-8 text-center">
        <div className="flex h-11 w-11 items-center justify-center rounded-xl border border-emerald-500/30 bg-emerald-500/10 text-emerald-400">
          <Bot className="h-5 w-5 animate-pulse" />
        </div>
        <h3 className="mt-3 text-sm font-semibold text-slate-100">
          Running 3-Tool Agentic Investigation...
        </h3>
        <p className="mt-1 max-w-md text-xs text-slate-400">
          Executing <code className="font-mono text-emerald-300">get_incident</code> →{' '}
          <code className="font-mono text-emerald-300">query_flows</code> →{' '}
          <code className="font-mono text-emerald-300">explain_flow</code> and validating severity consistency.
        </p>
      </div>
    );
  }

  if (!investigation) {
    return (
      <div className="soc-panel flex min-h-[420px] flex-col items-center justify-center p-8 text-center">
        <div className="flex h-12 w-12 items-center justify-center rounded-xl border border-slate-700 bg-slate-800/70 text-slate-400">
          <Bot className="h-6 w-6" />
        </div>
        <h3 className="mt-3 text-sm font-semibold text-slate-200">
          No Active Investigation Selected
        </h3>
        <p className="mt-1.5 max-w-md text-xs leading-relaxed text-slate-400">
          Select an alert from the triage queue on the left, click{' '}
          <span className="font-medium text-emerald-300">Investigate</span> from Live or Simulation pages,
          or enter any source IP (such as <code className="font-mono text-slate-300">192.0.2.99</code> to verify
          insufficient-data handling).
        </p>
      </div>
    );
  }

  const isFallback =
    !investigation.provider_used || investigation.provider_used === 'deterministic_fallback';
  const isUnknownLabel = String(investigation.label || '').toLowerCase() === 'unknown';
  const hasActionableRule = Boolean(
    investigation.mock_block_rule &&
      !String(investigation.mock_block_rule).startsWith('# NO BLOCK RULE RECOMMENDED')
  );
  const isDecided =
    investigation.status === 'approved' || investigation.status === 'dismissed';
  const toolTrace = Array.isArray(investigation.tool_trace) ? investigation.tool_trace : [];

  return (
    <div className="soc-panel overflow-hidden">
      {/* Top Investigation Header */}
      <div className="border-b border-slate-800 bg-[#111827]/70 px-5 py-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-xs text-slate-400">
                {investigation.investigation_id}
              </span>
              <span className="text-slate-600">•</span>
              <span className="font-mono text-base font-bold text-slate-100">
                {investigation.attacker_ip}
              </span>

              {isUnknownLabel ? (
                <span className="inline-flex items-center gap-1.5 rounded-md border border-slate-600 bg-slate-800/80 px-2 py-0.5 font-mono text-xs font-semibold uppercase tracking-wider text-slate-300">
                  <AlertTriangle className="h-3 w-3 text-amber-400" />
                  <span>UNKNOWN / NO EVIDENCE</span>
                </span>
              ) : (
                <AttackBadge label={investigation.label} size="sm" />
              )}

              <SeverityBadge severity={investigation.severity} size="sm" />

              {investigation.severity_validated && (
                <span
                  title="Severity validated deterministically against rule/ML label and incident evidence"
                  className="inline-flex items-center gap-1 rounded-md border border-emerald-500/35 bg-emerald-500/10 px-2 py-0.5 text-[11px] font-medium text-emerald-300"
                >
                  <ShieldCheck className="h-3 w-3" />
                  <span>severity_validated</span>
                </span>
              )}
            </div>

            <p className="mt-1.5 font-mono text-[11px] text-slate-400">
              Created: {investigation.created_at} • Status:{' '}
              <span
                className={
                  investigation.status === 'approved'
                    ? 'font-semibold text-emerald-300'
                    : investigation.status === 'dismissed'
                    ? 'font-semibold text-rose-300'
                    : 'font-semibold text-amber-300'
                }
              >
                {investigation.status}
              </span>
            </p>
          </div>

          {/* Provider Badge clearly flagging deterministic_fallback vs LLM */}
          <div className="flex flex-col items-end gap-1">
            {isFallback ? (
              <span className="inline-flex items-center gap-1.5 rounded-md border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 font-mono text-xs font-medium text-amber-300">
                <Cpu className="h-3.5 w-3.5" />
                <span>provider: deterministic_fallback</span>
              </span>
            ) : (
              <span className="inline-flex items-center gap-1.5 rounded-md border border-sky-500/40 bg-sky-500/10 px-2.5 py-1 font-mono text-xs font-medium text-sky-300">
                <Bot className="h-3.5 w-3.5" />
                <span>LLM: {investigation.provider_used}</span>
              </span>
            )}
            <span className="text-[10px] text-slate-500">
              {isFallback
                ? 'No LLM API key active — grounded rule/feature engine'
                : 'LLM synthesis verified with deterministic severity check'}
            </span>
          </div>
        </div>
      </div>

      {/* Main Content */}
      <div className="space-y-4 p-5">
        {/* Summary, Why It Fired, Recommended Action */}
        <div className="grid grid-cols-1 gap-3">
          <div className="soc-subpanel p-3.5">
            <h4 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Incident Summary
            </h4>
            <p className="mt-1.5 text-sm leading-relaxed text-slate-100">
              {investigation.summary}
            </p>
          </div>

          <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
            <div className="soc-subpanel p-3.5">
              <h4 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Why Detection Fired
              </h4>
              <p className="mt-1.5 text-xs leading-relaxed text-slate-200">
                {investigation.why_it_fired}
              </p>
            </div>

            <div className="soc-subpanel p-3.5">
              <h4 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Recommended Analyst Action
              </h4>
              <p className="mt-1.5 text-xs leading-relaxed text-slate-200">
                {investigation.recommended_action}
              </p>
            </div>
          </div>
        </div>

        {/* Mock Block Rule Box */}
        <div className="rounded-lg border border-amber-500/35 bg-amber-500/5 p-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Terminal className="h-4 w-4 text-amber-400" />
              <span className="text-xs font-semibold text-amber-200">
                Proposed Mitigation Command
              </span>
              <span className="rounded border border-amber-500/40 bg-amber-500/15 px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase text-amber-300">
                # MOCK ONLY (NOT EXECUTED)
              </span>
            </div>
            <button
              type="button"
              onClick={handleCopyRule}
              className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-800/80 px-2 py-1 text-[11px] text-slate-300 transition-colors hover:border-slate-600 hover:text-slate-100"
            >
              {copiedRule ? (
                <>
                  <Check className="h-3 w-3 text-emerald-400" />
                  <span className="text-emerald-300">Copied</span>
                </>
              ) : (
                <>
                  <Copy className="h-3 w-3" />
                  <span>Copy</span>
                </>
              )}
            </button>
          </div>
          <pre className="mt-2 overflow-x-auto rounded border border-slate-800 bg-[#070b14] px-3 py-2 font-mono text-xs text-amber-200">
            {investigation.mock_block_rule}
          </pre>
          <p className="mt-1.5 flex items-center gap-1.5 text-[11px] text-slate-400">
            <Lock className="h-3 w-3 text-slate-500" />
            <span>
              Guardrail active: Approving logs this mock command to the audit trail with{' '}
              <code className="font-mono text-slate-300">executed: false</code>. No host firewall changes occur.
            </span>
          </p>
        </div>

        {/* 3-Tool Investigation Trace */}
        <div className="space-y-2.5">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Wrench className="h-4 w-4 text-emerald-400" />
              <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                Grounded Tool Execution Trace ({toolTrace.length} tools)
              </h4>
            </div>
            <span className="text-[11px] text-slate-500">
              All claims grounded strictly in these tool outputs
            </span>
          </div>

          <div className="space-y-2.5">
            {toolTrace.map((trace, index) => {
              const meta = TOOL_META[trace.tool] || {
                step: `Step ${index + 1}`,
                title: trace.tool,
                icon: Wrench,
                description: 'Tool output',
              };
              const Icon = meta.icon;
              const isRawOpen = Boolean(rawExpanded[index]);

              return (
                <div key={`${trace.tool}-${index}`} className="soc-subpanel overflow-hidden">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/80 px-3.5 py-2.5">
                    <div className="flex items-center gap-2">
                      <span className="rounded border border-emerald-500/30 bg-emerald-500/10 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-emerald-300">
                        {meta.step}
                      </span>
                      <Icon className="h-3.5 w-3.5 text-slate-300" />
                      <span className="font-mono text-xs font-semibold text-slate-100">
                        {meta.title}
                      </span>
                    </div>

                    <div className="flex items-center gap-2">
                      {trace.output?.data_source && renderDataSourcePill(trace.output.data_source)}
                      <button
                        type="button"
                        onClick={() =>
                          setRawExpanded((prev) => ({ ...prev, [index]: !prev[index] }))
                        }
                        className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-800/70 px-2 py-0.5 text-[10px] font-medium text-slate-300 hover:border-slate-600 hover:text-slate-100"
                      >
                        {isRawOpen ? (
                          <ChevronDown className="h-3 w-3" />
                        ) : (
                          <ChevronRight className="h-3 w-3" />
                        )}
                        <span>Raw JSON</span>
                      </button>
                    </div>
                  </div>

                  <div className="space-y-2.5 p-3.5">
                    <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
                      <span>Input:</span>
                      <code className="rounded border border-slate-800 bg-[#070b14] px-2 py-0.5 font-mono text-[10px] text-slate-300">
                        {JSON.stringify(trace.input)}
                      </code>
                    </div>

                    <ToolStructuredBody tool={trace.tool} output={trace.output} />

                    {isRawOpen && (
                      <pre className="max-h-60 overflow-auto rounded border border-slate-800 bg-[#070b14] p-2.5 font-mono text-[11px] text-slate-300">
                        {JSON.stringify(trace, null, 2)}
                      </pre>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Human-in-the-Loop Decision Panel */}
        <div className="rounded-xl border border-slate-700/80 bg-[#111827] p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
                Human-in-the-Loop (HITL) Decision Gate
              </h4>
              <p className="mt-0.5 text-[11px] text-slate-400">
                Review the evidence above and explicitly approve or dismiss. Decisions are persisted to the audit log.
              </p>
            </div>
            {isDecided && (
              <span
                className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-semibold ${
                  investigation.status === 'approved'
                    ? 'border-emerald-500/35 bg-emerald-500/15 text-emerald-300'
                    : 'border-rose-500/35 bg-rose-500/15 text-rose-300'
                }`}
              >
                {investigation.status === 'approved' ? (
                  <CheckCircle2 className="h-3.5 w-3.5" />
                ) : (
                  <XCircle className="h-3.5 w-3.5" />
                )}
                <span>
                  {investigation.status === 'approved' ? 'Approved & Mock Rule Logged' : 'Dismissed'}
                </span>
              </span>
            )}
          </div>

          {!isDecided ? (
            <div className="mt-3 space-y-3">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div>
                  <label
                    htmlFor="triage-analyst-input"
                    className="block text-[11px] font-medium text-slate-300"
                  >
                    Analyst Name <span className="text-red-400">*</span>
                  </label>
                  <input
                    id="triage-analyst-input"
                    type="text"
                    value={analyst}
                    onChange={(e) => {
                      setAnalyst(e.target.value);
                      if (validationError) setValidationError('');
                    }}
                    placeholder="e.g. prathamesh"
                    disabled={submittingDecision}
                    className="mt-1 w-full rounded-lg border border-slate-700 bg-[#070b14] px-3 py-2 text-xs text-slate-100 placeholder-slate-500 focus:border-emerald-500/60 focus:outline-none disabled:opacity-60"
                  />
                </div>
                <div className="sm:col-span-2">
                  <label
                    htmlFor="triage-note-input"
                    className="block text-[11px] font-medium text-slate-300"
                  >
                    Triage Note (optional)
                  </label>
                  <input
                    id="triage-note-input"
                    type="text"
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    placeholder="e.g. Confirmed scan activity from lab attacker; mock rule logged for review."
                    disabled={submittingDecision}
                    className="mt-1 w-full rounded-lg border border-slate-700 bg-[#070b14] px-3 py-2 text-xs text-slate-100 placeholder-slate-500 focus:border-emerald-500/60 focus:outline-none disabled:opacity-60"
                  />
                </div>
              </div>

              {(validationError || decisionError) && (
                <p className="rounded-md border border-red-500/35 bg-red-500/10 px-3 py-2 text-xs text-red-300">
                  {validationError || decisionError}
                </p>
              )}

              <div className="flex flex-wrap items-center gap-2.5 pt-1">
                <button
                  type="button"
                  disabled={submittingDecision || !hasActionableRule}
                  title={
                    hasActionableRule
                      ? 'Approve and record mock iptables rule in HITL audit log'
                      : 'Disabled: no actionable block rule recommended (insufficient data or benign traffic)'
                  }
                  onClick={() => handleDecisionClick('approve')}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-3.5 py-2 text-xs font-semibold text-emerald-200 transition-colors hover:bg-emerald-500/25 disabled:cursor-not-allowed disabled:opacity-45"
                >
                  <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                  <span>{submittingDecision ? 'Logging...' : 'Approve & Log Mock Rule'}</span>
                </button>

                <button
                  type="button"
                  disabled={submittingDecision}
                  onClick={() => handleDecisionClick('dismiss')}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/35 bg-rose-500/10 px-3.5 py-2 text-xs font-semibold text-rose-200 transition-colors hover:bg-rose-500/20 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  <XCircle className="h-4 w-4 text-rose-400" />
                  <span>Dismiss</span>
                </button>
                {!hasActionableRule && (
                  <span className="text-[11px] text-amber-300/90">
                    No block rule recommended — dismiss to log review.
                  </span>
                )}
              </div>
            </div>
          ) : (
            <div className="mt-3 rounded-lg border border-slate-800 bg-[#0d1322] px-3.5 py-2.5 text-xs text-slate-300">
              {lastAuditEntry && lastAuditEntry.investigation_id === investigation.investigation_id ? (
                <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
                  <span>
                    Audit ID: <code className="font-mono text-slate-100">{lastAuditEntry.audit_id}</code>
                  </span>
                  <span>
                    Analyst: <strong className="text-slate-100">{lastAuditEntry.analyst}</strong>
                  </span>
                  <span>
                    Executed: <code className="font-mono text-emerald-300">{String(lastAuditEntry.executed)}</code>
                  </span>
                  {lastAuditEntry.note && (
                    <span className="text-slate-400">Note: “{lastAuditEntry.note}”</span>
                  )}
                </div>
              ) : (
                <span>
                  Decision recorded in the HITL audit log below with{' '}
                  <code className="font-mono text-emerald-300">executed: false</code>.
                </span>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
