import React from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowUpRight, ShieldAlert } from 'lucide-react';
import { AttackBadge } from './StatusBadge.jsx';

export default function IncidentTable({
  incidents = [],
  title = 'Active Incidents (Per-Attacker Summary)',
  emptyMessage = 'No active attacker incidents aggregated yet.',
}) {
  const navigate = useNavigate();

  return (
    <div className="soc-panel flex flex-col overflow-hidden">
      <div className="flex items-center justify-between gap-2 border-b border-slate-800 px-4 py-3">
        <div className="flex items-center gap-2">
          <ShieldAlert className="h-4 w-4 text-amber-400" />
          <h3 className="text-sm font-semibold text-slate-100">{title}</h3>
        </div>
        <span className="rounded-md border border-slate-700 bg-slate-800/80 px-2 py-0.5 font-mono text-[11px] tabular-nums text-slate-300">
          {incidents.length} hosts
        </span>
      </div>

      <div className="max-h-[340px] overflow-auto">
        {incidents.length === 0 ? (
          <div className="flex h-36 items-center justify-center px-4 text-center text-xs text-slate-500">
            {emptyMessage}
          </div>
        ) : (
          <table className="w-full border-collapse text-left text-xs">
            <thead className="sticky top-0 z-10 border-b border-slate-800 bg-[#111827] text-[11px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="px-3.5 py-2.5 font-medium">Attacker IP</th>
                <th className="px-3.5 py-2.5 font-medium">First Seen</th>
                <th className="px-3.5 py-2.5 font-medium">Last Seen</th>
                <th className="px-3.5 py-2.5 font-medium">Attack Types</th>
                <th className="px-3.5 py-2.5 text-right font-medium">Flows</th>
                <th className="px-3.5 py-2.5 text-right font-medium">Distinct Ports</th>
                <th className="px-3.5 py-2.5 text-right font-medium">Victims</th>
                <th className="px-3.5 py-2.5 text-right font-medium">Triage</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {incidents.map((inc) => {
                const attackList = String(inc.attacks || '')
                  .split(',')
                  .map((s) => s.trim())
                  .filter(Boolean);

                return (
                  <tr
                    key={inc.attacker_ip}
                    className="transition-colors hover:bg-slate-800/40"
                  >
                    <td className="whitespace-nowrap px-3.5 py-2.5 font-mono font-semibold text-slate-100">
                      {inc.attacker_ip}
                    </td>
                    <td className="whitespace-nowrap px-3.5 py-2.5 font-mono tabular-nums text-slate-400">
                      {inc.first_seen}
                    </td>
                    <td className="whitespace-nowrap px-3.5 py-2.5 font-mono tabular-nums text-slate-300">
                      {inc.last_seen}
                    </td>
                    <td className="px-3.5 py-2.5">
                      <div className="flex flex-wrap gap-1">
                        {attackList.map((atk) => (
                          <AttackBadge key={atk} label={atk} size="xs" showDot={false} />
                        ))}
                      </div>
                    </td>
                    <td className="whitespace-nowrap px-3.5 py-2.5 text-right font-mono tabular-nums text-slate-200">
                      {inc.flows}
                    </td>
                    <td className="whitespace-nowrap px-3.5 py-2.5 text-right font-mono tabular-nums text-slate-200">
                      {inc.distinct_ports}
                    </td>
                    <td className="whitespace-nowrap px-3.5 py-2.5 text-right font-mono tabular-nums text-slate-200">
                      {inc.victims}
                    </td>
                    <td className="whitespace-nowrap px-3.5 py-2.5 text-right">
                      <button
                        type="button"
                        onClick={() =>
                          navigate(`/triage?attacker_ip=${encodeURIComponent(inc.attacker_ip)}`, {
                            state: { attacker_ip: inc.attacker_ip },
                          })
                        }
                        className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-slate-800/80 px-2 py-1 text-[11px] font-medium text-slate-200 transition-colors hover:border-emerald-500/40 hover:text-emerald-300"
                      >
                        <span>Triage</span>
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
