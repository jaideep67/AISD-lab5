import React from 'react';

const TONE_MAP = {
  default: {
    border: 'border-slate-800',
    iconBg: 'bg-slate-800/90 text-slate-300 border-slate-700',
    valueText: 'text-slate-100',
  },
  normal: {
    border: 'border-emerald-500/25',
    iconBg: 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30',
    valueText: 'text-emerald-300',
  },
  malicious: {
    border: 'border-red-500/25',
    iconBg: 'bg-red-500/10 text-red-400 border-red-500/30',
    valueText: 'text-red-300',
  },
  warning: {
    border: 'border-amber-500/25',
    iconBg: 'bg-amber-500/10 text-amber-400 border-amber-500/30',
    valueText: 'text-amber-300',
  },
  info: {
    border: 'border-sky-500/25',
    iconBg: 'bg-sky-500/10 text-sky-400 border-sky-500/30',
    valueText: 'text-sky-300',
  },
};

export default function StatCard({
  title,
  value,
  subtitle,
  icon: Icon,
  tone = 'default',
  badge,
  className = '',
}) {
  const styles = TONE_MAP[tone] || TONE_MAP.default;

  return (
    <div
      className={`rounded-xl border bg-[#0d1322] p-4 transition-colors ${styles.border} ${className}`}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
            {title}
          </p>
          <p className={`mt-1.5 font-mono text-2xl font-semibold tabular-nums ${styles.valueText}`}>
            {value}
          </p>
        </div>
        {Icon && (
          <div className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border ${styles.iconBg}`}>
            <Icon className="h-4 w-4" />
          </div>
        )}
      </div>

      {(subtitle || badge) && (
        <div className="mt-2.5 flex items-center justify-between gap-2">
          {subtitle ? (
            <p className="truncate text-xs text-slate-400">{subtitle}</p>
          ) : (
            <span />
          )}
          {badge}
        </div>
      )}
    </div>
  );
}
