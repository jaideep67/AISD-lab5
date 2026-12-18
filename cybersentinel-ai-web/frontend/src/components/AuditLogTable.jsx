import React from 'react';
import {
  CheckCircle2,
  ClipboardList,
  Lock,
  RefreshCw,
  XCircle,
} from 'lucide-react';
import { AttackBadge, SeverityBadge } from './StatusBadge.jsx';

export default function AuditLogTable({
  entries = [],
  total = 0,
  loading = false,
  onRefresh,
}) {
  return (
    <div className="soc-panel overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 px-4 py-3">
        <div className="flex items-center gap-2">
          <ClipboardList className="h-4 w-4 text-emerald-400" />
          <h3 className="text-sm font-semibold text-slate-100">
            Persisted HITL Audit Log
          </h3>
          <span className="rounded-md border border-slate-700 bg-slate-800/80 px-2 py-0.5 font-mono text-[11px] tabular-nums text-slate-300">
            {total || entries.length} entries
          </span>
          <span className="hidden items-center gap-1 rounded border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 font-mono text-[10px] text-emerald-300 sm:inline-flex">
            <Lock className="h-2.5 w-2.5" />
            <span>executed: false (mock-only audit trail)</span>
          </span>
        </div>

        {onRefresh && (
          <button
            type="button"
            onClick={onRefresh}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-700 bg-slate-800/70 px-2.5 py-1 text-xs font-medium text-slate-300 transition-colors hover:border-slate-600 hover:text-slate-100 disabled:opacity-50"
          >
            <RefreshCw className={`h-3 w-3 ${loading ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
        )}
      </div>

      <div className="max-h-[380px] overflow-auto">
        {entries.length === 0 ? (
          <div className="flex h-36 items-center justify-center px-4 text-center text-xs text-slate-500">
            No human-in-the-loop triage decisions logged yet. Approve or dismiss an investigation above to record an audit entry.
          </div>
        ) : (
          <table className="w-full border-collapse text-left text-xs">
            <thead className="sticky top-0 z-10 border-b border-slate-800 bg-[#111827] text-[11px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="px-3.5 py-2.5 font-medium">Timestamp</th>
                <th className="px-3.5 py-2.5 font-medium">Decision</th>
                <th className="px-3.5 py-2.5 font-medium">Analyst</th>
                <th className="px-3.5 py-2.5 font-medium">Attacker IP</th>
                <th className="px-3.5 py-2.5 font-medium">Label</th>
                <th className="px-3.5 py-2.5 font-medium">Severity</th>
                <th className="px-3.5 py-2.5 font-medium">Mock Block Rule</th>
                <th className="px-3.5 py-2.5 font-medium">Note</th>
                <th className="px-3.5 py-2.5 text-right font-medium">Safety</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {entries.map((entry) => {
                const isApprove = entry.decision === 'approve';
                const isUnknown = String(entry.label || '').toLowerCase() === 'unknown';

                return (
                  <tr
                    key={entry.audit_id}
                    className="align-top transition-colors hover:bg-slate-800/35"
                  >
                    <td className="whitespace-nowrap px-3.5 py-2.5 font-mono text-[11px] tabular-nums text-slate-300">
                      <div>{entry.timestamp}</div>
                      <div className="text-[10px] text-slate-500">
                        {entry.audit_id} • {entry.investigation_id}
                      </div>
                    </td>

                    <td className="whitespace-nowrap px-3.5 py-2.5">
                      <span
                        className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 font-mono text-[11px] font-semibold uppercase ${
                          isApprove
                            ? 'border-emerald-500/35 bg-emerald-500/15 text-emerald-300'
                            : 'border-rose-500/35 bg-rose-500/15 text-rose-300'
                        }`}
                      >
                        {isApprove ? (
                          <CheckCircle2 className="h-3 w-3" />
                        ) : (
                          <XCircle className="h-3 w-3" />
                        )}
                        <span>{entry.decision}</span>
                      </span>
                    </td>

                    <td className="whitespace-nowrap px-3.5 py-2.5 font-medium text-slate-200">
                      {entry.analyst}
                    </td>

                    <td className="whitespace-nowrap px-3.5 py-2.5 font-mono text-slate-100">
                      {entry.attacker_ip}
                    </td>

                    <td className="whitespace-nowrap px-3.5 py-2.5">
                      {isUnknown ? (
                        <span className="rounded border border-slate-600 bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] uppercase text-slate-300">
                          unknown
                        </span>
                      ) : (
                        <AttackBadge label={entry.label} size="xs" />
                      )}
                    </td>

                    <td className="whitespace-nowrap px-3.5 py-2.5">
                      <SeverityBadge severity={entry.severity} size="xs" />
                    </td>

                    <td className="max-w-xs px-3.5 py-2.5">
                      <code className="block break-all rounded border border-slate-800 bg-[#070b14] px-2 py-1 font-mono text-[10px] text-amber-200">
                        {entry.mock_block_rule}
                      </code>
                    </td>

                    <td className="max-w-[200px] px-3.5 py-2.5 text-slate-300">
                      {entry.note ? (
                        <span className="line-clamp-2 text-[11px]">{entry.note}</span>
                      ) : (
                        <span className="text-[11px] text-slate-500">—</span>
                      )}
                    </td>

                    <td className="whitespace-nowrap px-3.5 py-2.5 text-right">
                      <span
                        title="Mock rule logged only; zero host or firewall actions executed"
                        className="inline-flex items-center gap-1 rounded border border-emerald-500/35 bg-emerald-500/10 px-2 py-0.5 font-mono text-[10px] font-semibold text-emerald-300"
                      >
                        <Lock className="h-2.5 w-2.5" />
                        <span>executed: {String(Boolean(entry.executed))}</span>
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
