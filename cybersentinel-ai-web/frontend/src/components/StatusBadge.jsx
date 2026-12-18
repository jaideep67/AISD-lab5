import React from 'react';
import { getAttackMeta, SEVERITY_META, STATUS_META } from '../lib/types.js';

const SIZE_CLASSES = {
  xs: 'px-1.5 py-0.5 text-[10px]',
  sm: 'px-2 py-0.5 text-xs',
  md: 'px-2.5 py-1 text-xs',
};

export function StatusBadge({ status = 'idle', label, size = 'sm', showDot = true, className = '' }) {
  const key = String(status || 'idle').toLowerCase();
  const meta = STATUS_META[key] || STATUS_META.idle;
  const sizeCls = SIZE_CLASSES[size] || SIZE_CLASSES.sm;

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md border font-medium tracking-wide ${meta.badgeClass} ${sizeCls} ${className}`}
    >
      {showDot && <span className={`h-1.5 w-1.5 rounded-full ${meta.dotClass}`} />}
      <span>{label || meta.label}</span>
    </span>
  );
}

export function AttackBadge({ label = 'normal', size = 'sm', showDot = true, className = '' }) {
  const meta = getAttackMeta(label);
  const sizeCls = SIZE_CLASSES[size] || SIZE_CLASSES.sm;

  return (
    <span
      title={meta.description}
      className={`inline-flex items-center gap-1.5 rounded-md border font-mono font-semibold uppercase tracking-wider ${meta.badgeClass} ${sizeCls} ${className}`}
    >
      {showDot && <span className={`h-1.5 w-1.5 rounded-full ${meta.dotClass}`} />}
      <span>{meta.shortLabel}</span>
    </span>
  );
}

export function SeverityBadge({ severity = 'medium', label, size = 'sm', showDot = true, className = '' }) {
  const key = String(severity || 'medium').toLowerCase();
  const meta = SEVERITY_META[key] || SEVERITY_META.medium;
  const sizeCls = SIZE_CLASSES[size] || SIZE_CLASSES.sm;

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md border font-mono font-semibold uppercase tracking-wider ${meta.badgeClass} ${sizeCls} ${className}`}
    >
      {showDot && <span className={`h-1.5 w-1.5 rounded-full ${meta.dotClass}`} />}
      <span>{label || meta.label}</span>
    </span>
  );
}

export default StatusBadge;
