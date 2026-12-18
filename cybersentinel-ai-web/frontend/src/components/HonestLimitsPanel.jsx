import React from 'react';
import { AlertOctagon, AlertTriangle, FileWarning, Scale } from 'lucide-react';

export default function HonestLimitsPanel({
  limitations = [],
  realityGapTable = [],
  bottomLine = '',
}) {
  const realAttackLimit = limitations.find((l) => l.id === 7);

  return (
    <section className="space-y-5">
      {/* Prominent Red/Amber Callout: Real-Attack Sensitivity Unproven */}
      <div className="rounded-xl border-2 border-red-500/45 bg-gradient-to-r from-red-950/45 via-amber-950/25 to-[#0d1322] p-5">
        <div className="flex items-start gap-3">
          <div className="mt-0.5 flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-red-500/40 bg-red-500/15 text-red-400">
            <AlertOctagon className="h-5 w-5" />
          </div>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded border border-red-500/45 bg-red-500/20 px-2 py-0.5 font-mono text-[10px] font-bold uppercase tracking-wider text-red-200">
                CRITICAL SCIENTIFIC CAVEAT
              </span>
              <span className="rounded border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 font-mono text-[10px] font-semibold text-amber-300">
                HONEST_REPORT §4 · PROJECT_BIBLE §9
              </span>
            </div>
            <h2 className="mt-1.5 text-base font-bold text-red-200">
              Real-Attack Sensitivity on the Public Internet is UNPROVEN
            </h2>
            <p className="mt-1 text-xs leading-relaxed text-slate-200">
              {realAttackLimit?.measured_fact ||
                'v5 earned 0.9717 (0.97) specificity on 2,300 held-out real benign browsing flows, but 0 real-world attacks have been tested against the detector.'}{' '}
              <span className="text-amber-200">
                {realAttackLimit?.impact ||
                  'All attack detection metrics (0.989 hybrid / 0.966 v5 lab) come exclusively from controlled lab-generated attacks.'}
              </span>
            </p>
          </div>
        </div>
      </div>

      {/* 8 Measured Honest Limits from all_flows_v4.csv */}
      <div className="soc-panel p-5">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-800 pb-4">
          <div>
            <div className="flex items-center gap-2">
              <FileWarning className="h-4 w-4 text-amber-400" />
              <h3 className="text-base font-semibold text-slate-100">
                8 Measured Honest Limitations (all_flows_v4.csv &amp; Capture Audit)
              </h3>
            </div>
            <p className="mt-1 text-xs text-slate-400">
              Every constraint below is directly measured from the dataset and evaluation logs rather than assumed.
            </p>
          </div>
          <span className="rounded border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 font-mono text-[11px] font-semibold text-amber-300">
            {limitations.length || 8} Measured Limits
          </span>
        </div>

        <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2">
          {limitations.map((item) => {
            const isCritical = item.id === 7;
            return (
              <div
                key={item.id}
                className={`rounded-lg border p-4 ${
                  isCritical
                    ? 'border-red-500/40 bg-red-950/20'
                    : 'border-slate-800 bg-[#111827]'
                }`}
              >
                <div className="flex items-start gap-2.5">
                  <span
                    className={`mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-md border font-mono text-xs font-bold ${
                      isCritical
                        ? 'border-red-500/40 bg-red-500/20 text-red-300'
                        : 'border-amber-500/30 bg-amber-500/10 text-amber-300'
                    }`}
                  >
                    #{item.id}
                  </span>
                  <div className="min-w-0">
                    <h4 className="text-sm font-semibold text-slate-100">{item.title}</h4>
                    <p className="mt-1.5 text-xs leading-relaxed text-slate-300">
                      <span className="font-semibold text-slate-200">Measured: </span>
                      {item.measured_fact}
                    </p>
                    <p className="mt-1 text-xs leading-relaxed text-amber-300/90">
                      <span className="font-semibold">Impact: </span>
                      {item.impact}
                    </p>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Reality-Gap Comparison Table */}
      <div className="soc-panel p-5">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-800 pb-4">
          <div>
            <div className="flex items-center gap-2">
              <Scale className="h-4 w-4 text-sky-400" />
              <h3 className="text-base font-semibold text-slate-100">
                Reality-Gap Comparison: Lab Dataset vs Production Monitored Network
              </h3>
            </div>
            <p className="mt-1 text-xs text-slate-400">
              Side-by-side audit explaining why lab metrics must never be extrapolated into enterprise-wide claims.
            </p>
          </div>
        </div>

        <div className="mt-4 overflow-x-auto rounded-lg border border-slate-800 bg-[#111827]">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-[11px] uppercase tracking-wider text-slate-400">
                <th className="px-3 py-2.5 font-medium">Dimension</th>
                <th className="px-3 py-2.5 font-medium">Our Dataset (Measured)</th>
                <th className="px-3 py-2.5 font-medium">Real Monitored Network</th>
                <th className="px-3 py-2.5 font-medium">Measured Gap</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/80">
              {realityGapTable.map((row) => (
                <tr key={row.dimension} className="hover:bg-slate-800/30">
                  <td className="px-3 py-2.5 font-semibold text-slate-200">{row.dimension}</td>
                  <td className="px-3 py-2.5 font-mono text-[11px] text-slate-300">
                    {row.our_dataset}
                  </td>
                  <td className="px-3 py-2.5 text-slate-300">{row.real_network}</td>
                  <td className="px-3 py-2.5">
                    <span className="inline-flex items-center gap-1 rounded border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 text-[11px] font-medium text-amber-300">
                      <AlertTriangle className="h-3 w-3 shrink-0" />
                      {row.gap}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {bottomLine && (
          <div className="mt-4 rounded-lg border border-slate-700/80 bg-[#0b1120] p-3.5 text-xs text-slate-300">
            <span className="font-semibold uppercase tracking-wider text-emerald-300">
              Bottom Line:{' '}
            </span>
            <span>{bottomLine}</span>
          </div>
        )}
      </div>
    </section>
  );
}
