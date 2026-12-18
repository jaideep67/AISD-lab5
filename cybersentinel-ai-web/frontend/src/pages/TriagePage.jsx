import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useLocation, useSearchParams } from 'react-router-dom';
import {
  AlertTriangle,
  Bot,
  Cpu,
  Lock,
  Radio,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  Wrench,
} from 'lucide-react';
import {
  getAgentAlerts,
  getAgentAuditLog,
  getAgentStatus,
  investigateAlert,
  submitAgentDecision,
} from '../lib/api.js';
import StatCard from '../components/StatCard.jsx';
import { AttackBadge } from '../components/StatusBadge.jsx';
import TriageCard from '../components/TriageCard.jsx';
import AuditLogTable from '../components/AuditLogTable.jsx';

export default function TriagePage() {
  const [searchParams] = useSearchParams();
  const location = useLocation();

  // Agent status & guardrails
  const [agentStatus, setAgentStatus] = useState(null);
  const [statusError, setStatusError] = useState('');

  // Triage queue (/api/agent/alerts)
  const [alertsQueue, setAlertsQueue] = useState([]);
  const [queueOrigin, setQueueOrigin] = useState('sample');
  const [loadingQueue, setLoadingQueue] = useState(false);

  // Manual IP + active selection
  const [manualIp, setManualIp] = useState('');
  const [selectedFlowId, setSelectedFlowId] = useState('');

  // Active investigation (TriageCard)
  const [activeInvestigation, setActiveInvestigation] = useState(null);
  const [investigating, setInvestigating] = useState(false);
  const [investigateError, setInvestigateError] = useState('');

  // HITL decision & audit log
  const [submittingDecision, setSubmittingDecision] = useState(false);
  const [decisionError, setDecisionError] = useState('');
  const [lastAuditEntry, setLastAuditEntry] = useState(null);
  const [auditLog, setAuditLog] = useState({ entries: [], total: 0 });
  const [loadingAudit, setLoadingAudit] = useState(false);

  const autoInvestigatedKeyRef = useRef('');

  const loadAuditLog = useCallback(async () => {
    setLoadingAudit(true);
    try {
      const res = await getAgentAuditLog();
      setAuditLog({
        entries: Array.isArray(res?.entries) ? res.entries : [],
        total: Number(res?.total || 0),
      });
    } catch (err) {
      setStatusError((prev) => prev || err?.message || 'Failed to load audit log.');
    } finally {
      setLoadingAudit(false);
    }
  }, []);

  const loadInitialData = useCallback(async () => {
    setLoadingQueue(true);
    setStatusError('');
    try {
      const [statusRes, alertsRes, auditRes] = await Promise.all([
        getAgentStatus(),
        getAgentAlerts(),
        getAgentAuditLog(),
      ]);
      setAgentStatus(statusRes);
      setAlertsQueue(Array.isArray(alertsRes?.alerts) ? alertsRes.alerts : []);
      setQueueOrigin(alertsRes?.origin || 'sample');
      setAuditLog({
        entries: Array.isArray(auditRes?.entries) ? auditRes.entries : [],
        total: Number(auditRes?.total || 0),
      });
    } catch (err) {
      setStatusError(err?.message || 'Unable to reach Agentic AI triage endpoints.');
    } finally {
      setLoadingQueue(false);
    }
  }, []);

  useEffect(() => {
    loadInitialData();
  }, [loadInitialData]);

  const runInvestigation = useCallback(async ({ flow_id, attacker_ip, alert }) => {
    setInvestigating(true);
    setInvestigateError('');
    setDecisionError('');
    setLastAuditEntry(null);

    try {
      const payload = {};
      if (flow_id) payload.flow_id = flow_id;
      if (attacker_ip) payload.attacker_ip = attacker_ip;
      if (alert) payload.alert = alert;

      const result = await investigateAlert(payload);
      setActiveInvestigation(result);
    } catch (err) {
      setInvestigateError(err?.message || 'Investigation failed.');
    } finally {
      setInvestigating(false);
    }
  }, []);

  // Seamless navigation from LivePage / SimulationPage (AlertFeed or IncidentTable)
  useEffect(() => {
    const paramFlowId = searchParams.get('flow_id') || location.state?.flow_id || '';
    const paramIp = searchParams.get('attacker_ip') || location.state?.attacker_ip || '';
    const stateAlert = location.state?.alert || null;

    if (!paramFlowId && !paramIp) return;

    const navKey = `${paramFlowId}|${paramIp}`;
    if (autoInvestigatedKeyRef.current === navKey) return;
    autoInvestigatedKeyRef.current = navKey;

    if (paramIp) setManualIp(paramIp);
    setSelectedFlowId(paramFlowId);

    runInvestigation({
      flow_id: paramFlowId || undefined,
      attacker_ip: paramIp || undefined,
      alert: stateAlert || undefined,
    });
  }, [searchParams, location.state, runInvestigation]);

  const handleSelectAlert = (item) => {
    const flowId = item?.flow_id || '';
    const ip = item?.alert?.attacker_ip || '';
    setSelectedFlowId(flowId);
    if (ip) setManualIp(ip);
    runInvestigation({
      flow_id: flowId || undefined,
      attacker_ip: ip || undefined,
      alert: item?.alert || undefined,
    });
  };

  const handleManualInvestigate = (e) => {
    e.preventDefault();
    const trimmedIp = manualIp.trim();
    if (!trimmedIp) {
      setInvestigateError('Enter an attacker IP address (e.g. 10.10.10.1 or 192.0.2.99) to investigate.');
      return;
    }
    setSelectedFlowId('');
    runInvestigation({ attacker_ip: trimmedIp });
  };

  const handleDecisionSubmit = async (payload) => {
    setSubmittingDecision(true);
    setDecisionError('');
    try {
      const entry = await submitAgentDecision(payload);
      setLastAuditEntry(entry);
      setActiveInvestigation((prev) =>
        prev && prev.investigation_id === payload.investigation_id
          ? {
              ...prev,
              status: payload.decision === 'approve' ? 'approved' : 'dismissed',
            }
          : prev
      );
      await loadAuditLog();
    } catch (err) {
      setDecisionError(err?.message || 'Failed to persist HITL decision.');
    } finally {
      setSubmittingDecision(false);
    }
  };

  const isFallbackMode =
    !agentStatus?.llm_enabled || agentStatus?.provider === 'deterministic_fallback';
  const tools = Array.isArray(agentStatus?.tools)
    ? agentStatus.tools
    : ['get_incident', 'query_flows', 'explain_flow'];
  const guardrails = Array.isArray(agentStatus?.guardrails) ? agentStatus.guardrails : [];

  return (
    <div className="space-y-5">
      {/* Page Header */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-lg font-bold tracking-tight text-slate-100">
              Agentic AI Alert Triage
            </h1>
            <span className="inline-flex items-center gap-1 rounded-md border border-emerald-500/35 bg-emerald-500/10 px-2 py-0.5 text-[11px] font-medium text-emerald-300">
              <Lock className="h-3 w-3" />
              <span>Human-in-the-Loop Safe Mode</span>
            </span>
          </div>
          <p className="mt-1 text-xs text-slate-400">
            3-tool grounded SOC investigation (
            <code className="font-mono text-slate-300">get_incident</code> →{' '}
            <code className="font-mono text-slate-300">query_flows</code> →{' '}
            <code className="font-mono text-slate-300">explain_flow</code>) with deterministic severity validation and mock-only rule logging.
          </p>
        </div>

        <button
          type="button"
          onClick={loadInitialData}
          disabled={loadingQueue}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-[#0d1322] px-3 py-1.5 text-xs font-medium text-slate-200 transition-colors hover:border-slate-600 hover:bg-slate-800/70 disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loadingQueue ? 'animate-spin' : ''}`} />
          <span>Refresh Queue & Status</span>
        </button>
      </div>

      {statusError && (
        <div className="flex items-center gap-2 rounded-lg border border-red-500/35 bg-red-500/10 px-4 py-2.5 text-xs text-red-300">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <span>{statusError}</span>
        </div>
      )}

      {/* Top KPI / Agent Status Row */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard
          title="Agent Framework"
          value={agentStatus?.framework || 'custom_tool_loop'}
          subtitle="Workflow: investigate → explain → HITL"
          icon={Bot}
          tone="info"
        />
        <StatCard
          title="Reasoning Provider"
          value={
            isFallbackMode
              ? 'Deterministic Fallback'
              : String(agentStatus?.provider || 'LLM').toUpperCase()
          }
          subtitle={
            isFallbackMode
              ? 'No LLM key configured — grounded rule engine'
              : 'External LLM active + severity validation'
          }
          icon={isFallbackMode ? Cpu : Sparkles}
          tone={isFallbackMode ? 'warning' : 'normal'}
          badge={
            <span
              className={`rounded border px-1.5 py-0.5 font-mono text-[10px] font-semibold ${
                isFallbackMode
                  ? 'border-amber-500/35 bg-amber-500/10 text-amber-300'
                  : 'border-emerald-500/35 bg-emerald-500/10 text-emerald-300'
              }`}
            >
              {agentStatus?.provider || 'deterministic_fallback'}
            </span>
          }
        />
        <StatCard
          title="Investigation Tools"
          value={`${tools.length} Grounded`}
          subtitle={tools.join(' • ')}
          icon={Wrench}
          tone="default"
        />
        <StatCard
          title="Audit Log Decisions"
          value={auditLog.total}
          subtitle="All entries: executed = false"
          icon={ShieldCheck}
          tone="normal"
        />
      </div>

      {/* Prominent Safety Guardrails & Tools Banner */}
      <div className="soc-panel p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-emerald-400" />
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
              Active Safety Guardrails & Grounded Tools
            </h2>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {tools.map((toolName) => (
              <span
                key={toolName}
                className="rounded border border-sky-500/30 bg-sky-500/10 px-2 py-0.5 font-mono text-[11px] text-sky-300"
              >
                {toolName}()
              </span>
            ))}
          </div>
        </div>

        <div className="mt-3 grid grid-cols-1 gap-2 md:grid-cols-2">
          {guardrails.map((rule, idx) => (
            <div
              key={idx}
              className="flex items-start gap-2 rounded-lg border border-slate-800 bg-[#111827] px-3 py-2 text-xs text-slate-300"
            >
              <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-400" />
              <span>{rule}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Main Triage Workspace: Left (Manual IP + Alert Queue) | Right (TriageCard) */}
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
        {/* Left Sidebar: Manual IP Lookup + Alert Queue */}
        <div className="space-y-4 xl:col-span-5">
          {/* Manual Attacker IP Investigation */}
          <div className="soc-panel p-4">
            <div className="flex items-center gap-2">
              <Search className="h-4 w-4 text-emerald-400" />
              <h3 className="text-sm font-semibold text-slate-100">
                Manual IP Investigation
              </h3>
            </div>
            <p className="mt-1 text-xs text-slate-400">
              Investigate any source IP from the active session, dataset, or an unknown IP to verify insufficient-data guardrails.
            </p>

            <form onSubmit={handleManualInvestigate} className="mt-3 flex gap-2">
              <input
                type="text"
                value={manualIp}
                onChange={(e) => setManualIp(e.target.value)}
                placeholder="e.g. 10.10.10.1 or 192.0.2.99"
                aria-label="Attacker IP address"
                className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-[#070b14] px-3 py-2 font-mono text-xs text-slate-100 placeholder-slate-500 focus:border-emerald-500/60 focus:outline-none"
              />
              <button
                type="submit"
                disabled={investigating}
                className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-3.5 py-2 text-xs font-semibold text-emerald-200 transition-colors hover:bg-emerald-500/25 disabled:opacity-50"
              >
                <Bot className="h-3.5 w-3.5" />
                <span>{investigating ? 'Running...' : 'Investigate'}</span>
              </button>
            </form>

            <div className="mt-2.5 flex flex-wrap items-center gap-1.5 text-[11px]">
              <span className="text-slate-500">Quick test:</span>
              <button
                type="button"
                onClick={() => {
                  setManualIp('192.0.2.99');
                  setSelectedFlowId('');
                }}
                className="rounded border border-slate-700 bg-slate-800/70 px-2 py-0.5 font-mono text-[10px] text-amber-300 hover:border-amber-500/40"
              >
                192.0.2.99 (unknown IP)
              </button>
              {alertsQueue[0]?.alert?.attacker_ip && (
                <button
                  type="button"
                  onClick={() => {
                    setManualIp(alertsQueue[0].alert.attacker_ip);
                    setSelectedFlowId('');
                  }}
                  className="rounded border border-slate-700 bg-slate-800/70 px-2 py-0.5 font-mono text-[10px] text-slate-300 hover:border-emerald-500/40"
                >
                  {alertsQueue[0].alert.attacker_ip}
                </button>
              )}
            </div>

            {investigateError && (
              <p className="mt-2.5 rounded-md border border-red-500/35 bg-red-500/10 px-3 py-2 text-xs text-red-300">
                {investigateError}
              </p>
            )}
          </div>

          {/* Alert Triage Queue */}
          <div className="soc-panel overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 px-4 py-3">
              <div className="flex items-center gap-2">
                <Radio className="h-4 w-4 text-sky-400" />
                <h3 className="text-sm font-semibold text-slate-100">
                  Alert Triage Queue
                </h3>
                <span className="rounded-md border border-slate-700 bg-slate-800/80 px-2 py-0.5 font-mono text-[11px] tabular-nums text-slate-300">
                  {alertsQueue.length}
                </span>
              </div>

              <span
                title={
                  queueOrigin === 'stream'
                    ? 'Alerts captured from active/recent Live or Simulation stream'
                    : 'Seeded representative alerts from all_flows_v4.csv (test_unseen) because no stream has emitted alerts yet'
                }
                className={`rounded-md border px-2 py-0.5 font-mono text-[10px] font-semibold uppercase ${
                  queueOrigin === 'stream'
                    ? 'border-emerald-500/35 bg-emerald-500/15 text-emerald-300'
                    : 'border-sky-500/35 bg-sky-500/15 text-sky-300'
                }`}
              >
                origin: {queueOrigin}
              </span>
            </div>

            <div className="border-b border-slate-800/70 bg-[#111827]/60 px-4 py-2 text-[11px] text-slate-400">
              {queueOrigin === 'stream'
                ? 'Showing live/simulation stream alerts from runtime memory.'
                : 'No live/simulation stream active yet — showing seeded representative alerts (origin: sample) from test_unseen.'}
            </div>

            <div className="max-h-[480px] divide-y divide-slate-800/70 overflow-auto">
              {alertsQueue.length === 0 ? (
                <div className="flex h-36 items-center justify-center px-4 text-center text-xs text-slate-500">
                  No alerts available in queue. Start a live or simulation stream or enter an IP manually above.
                </div>
              ) : (
                alertsQueue.map((item, idx) => {
                  const a = item.alert || {};
                  const itemOrigin = item.origin || queueOrigin;
                  const isSelected = Boolean(
                    selectedFlowId && item.flow_id && selectedFlowId === item.flow_id
                  );

                  return (
                    <div
                      key={item.flow_id || `${a.attacker_ip}-${a.dst_port}-${idx}`}
                      className={`flex items-center justify-between gap-3 px-4 py-3 transition-colors hover:bg-slate-800/35 ${
                        isSelected ? 'bg-emerald-500/5 ring-1 ring-inset ring-emerald-500/30' : ''
                      }`}
                    >
                      <div className="min-w-0 space-y-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <AttackBadge label={a.label} size="xs" />
                          <span className="font-mono text-xs font-semibold text-slate-100">
                            {a.attacker_ip}
                          </span>
                          <span className="text-xs text-slate-500">→</span>
                          <span className="font-mono text-[11px] tabular-nums text-slate-300">
                            {a.victim_ip}:{a.dst_port}
                          </span>
                        </div>

                        <div className="flex flex-wrap items-center gap-2 font-mono text-[10px] text-slate-400">
                          <span>{item.flow_id}</span>
                          <span>•</span>
                          <span className="tabular-nums">{a.time}</span>
                          <span>•</span>
                          <span className="tabular-nums">
                            conf {typeof a.confidence === 'number' ? a.confidence.toFixed(3) : '—'}
                          </span>
                          {item.rule_fired && (
                            <span className="rounded border border-amber-500/30 bg-amber-500/10 px-1 py-0.5 text-[9px] font-semibold uppercase text-amber-300">
                              RULE
                            </span>
                          )}
                          <span
                            className={`rounded border px-1 py-0.5 text-[9px] uppercase ${
                              itemOrigin === 'stream'
                                ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                                : 'border-sky-500/30 bg-sky-500/10 text-sky-300'
                            }`}
                          >
                            {itemOrigin}
                          </span>
                        </div>
                      </div>

                      <button
                        type="button"
                        disabled={investigating}
                        onClick={() => handleSelectAlert(item)}
                        className="shrink-0 rounded-md border border-emerald-500/35 bg-emerald-500/10 px-2.5 py-1.5 text-[11px] font-medium text-emerald-300 transition-colors hover:bg-emerald-500/20 disabled:opacity-50"
                      >
                        Investigate
                      </button>
                    </div>
                  );
                })
              )}
            </div>
          </div>
        </div>

        {/* Right Main Column: TriageCard */}
        <div className="xl:col-span-7">
          <TriageCard
            investigation={activeInvestigation}
            loading={investigating}
            submittingDecision={submittingDecision}
            onSubmitDecision={handleDecisionSubmit}
            decisionError={decisionError}
            lastAuditEntry={lastAuditEntry}
          />
        </div>
      </div>

      {/* Bottom Audit Log Table */}
      <AuditLogTable
        entries={auditLog.entries}
        total={auditLog.total}
        loading={loadingAudit}
        onRefresh={loadAuditLog}
      />
    </div>
  );
}
