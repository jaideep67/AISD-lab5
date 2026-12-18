import React, { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { AlertTriangle, ArrowUpRight, Filter } from 'lucide-react';
import { ATTACK_CLASSES } from '../lib/types.js';
import { AttackBadge } from './StatusBadge.jsx';

export default function AlertFeed({
  alerts = [],
  title = 'Incoming Alerts',
  maxHeightClass = 'max-h-[420px]',
  emptyMessage = 'No alerts recorded yet for this session.',
}) {
  const navigate = useNavigate();
  const [labelFilter, setLabelFilter] = useState('all');

  const filteredAlerts = useMemo(() => {
    if (labelFilter === 'all') return alerts;
    return alerts.filter((item) => item?.alert?.label === labelFilter);
  }, [alerts, labelFilter]);

  const handleInvestigate = (item) => {
    const flowId = item.flow_id || '';
    const attackerIp = item.alert?.attacker_ip || '';
    const params = new URLSearchParams();
    if (flowId) params.set('flow_id', flowId);
    if (attackerIp) params.set('attacker_ip', attackerIp);

    navigate(`/triage?${params.toString()}`, {
      state: {
        flow_id: flowId,
        attacker_ip: attackerIp,
        alert: item.alert,
      },
    });
  };

  return (
    <div className="soc-panel flex flex-col overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 px-4 py-3">
        <div className="flex items-center gap-2">
          <AlertTriangle className="h-4 w-4 text-red-400" />
          <h3 className="text-sm font-semibold text-slate-100">{title}</h3>
          <span className="rounded-md border border-slate-700 bg-slate-800/80 px-2 py-0.5 font-mono text-[11px] tabular-nums text-slate-300">
            {filteredAlerts.length}
          </span>
        </div>

        <div className="flex items-center gap-2">
          <Filter className="h-3.5 w-3.5 text-slate-400" />
          <select
            value={labelFilter}
            onChange={(e) => setLabelFilter(e.target.value)}
            aria-label="Filter alerts by attack class"
            className="rounded-md border border-slate-700 bg-[#111827] px-2.5 py-1 text-xs text-slate-200 focus:border-emerald-500/50 focus:outline-none"
          >
            <option value="all">All attack classes</option>
            {ATTACK_CLASSES.map((cls) => (
              <option key={cls} value={cls}>
                {cls}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className={`${maxHeightClass} overflow-auto`}>
        {filteredAlerts.length === 0 ? (
          <div className="flex h-40 items-center justify-center px-4 text-center text-xs text-slate-500">
            {emptyMessage}
          </div>
        ) : (
          <table className="w-full border-collapse text-left text-xs">
            <thead className="sticky top-0 z-10 border-b border-slate-800 bg-[#111827] text-[11px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="px-2.5 py-2 font-medium">Time</th>
                <th className="px-2.5 py-2 font-medium">Attacker IP</th>
                <th className="px-2.5 py-2 font-medium">Victim : Port</th>
                <th className="px-2.5 py-2 font-medium">Label</th>
                <th className="px-2.5 py-2 text-right font-medium">Conf</th>
                <th className="hidden px-2.5 py-2 text-right font-medium 2xl:table-cell">Predict</th>
                <th className="hidden px-2.5 py-2 text-right font-medium 2xl:table-cell">Delay</th>
                <th className="px-2.5 py-2 text-right font-medium">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {filteredAlerts.map((item, index) => {
                const a = item.alert || {};
                const key = item.flow_id || `${a.time}-${a.attacker_ip}-${a.dst_port}-${index}`;
                const confPct = typeof a.confidence === 'number' ? a.confidence.toFixed(3) : '—';
                const predictMs = typeof a.predict_ms === 'number' ? `${a.predict_ms.toFixed(2)}ms` : '—';
                const delayS = typeof a.delay_s === 'number' ? `${a.delay_s.toFixed(1)}s` : '0.0s';

                return (
                  <tr
                    key={key}
                    className="transition-colors hover:bg-slate-800/40"
                  >
                    <td className="whitespace-nowrap px-2.5 py-2 font-mono tabular-nums text-slate-300">
                      {a.time}
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-2 font-mono text-slate-100">
                      {a.attacker_ip}
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-2 font-mono tabular-nums text-slate-300">
                      {a.victim_ip}:{a.dst_port}
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-2">
                      <div className="flex items-center gap-1">
                        <AttackBadge label={a.label} size="xs" />
                        {item.rule_fired && (
                          <span
                            title="Hybrid behaviour rule override fired"
                            className="rounded border border-amber-500/30 bg-amber-500/10 px-1 py-0.5 font-mono text-[9px] font-semibold uppercase text-amber-300"
                          >
                            RULE
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-2 text-right font-mono tabular-nums text-slate-200">
                      {confPct}
                    </td>
                    <td className="hidden whitespace-nowrap px-2.5 py-2 text-right font-mono tabular-nums text-slate-400 2xl:table-cell">
                      {predictMs}
                    </td>
                    <td className="hidden whitespace-nowrap px-2.5 py-2 text-right font-mono tabular-nums text-slate-400 2xl:table-cell">
                      {delayS}
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-2 text-right">
                      <button
                        type="button"
                        onClick={() => handleInvestigate(item)}
                        className="inline-flex items-center gap-1 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2 py-1 text-[11px] font-medium text-emerald-300 transition-colors hover:bg-emerald-500/20"
                      >
                        <span>Investigate</span>
                        <ArrowUpRight className="h-3 w-3" />
                      </button>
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
