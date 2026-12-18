/**
 * Shared constants, attack class metadata, severity colors, and URL helpers
 * matching CyberSentinel AI ARCHITECTURE_CONTRACT.md.
 */

export const API_BASE = import.meta.env?.VITE_API_BASE || '';

export function getWsUrl(path = '/ws/alerts') {
  const envWs = import.meta.env?.VITE_WS_URL;
  if (envWs) {
    return `${envWs.replace(/\/$/, '')}${path}`;
  }
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${protocol}//${window.location.host}${path}`;
}

export const ATTACK_CLASSES = [
  'bruteforce',
  'scan',
  'slowloris',
  'synflood',
  'udpflood',
  'webattack',
];

export const ALL_CLASSES = ['normal', ...ATTACK_CLASSES];

export const ATTACK_META = {
  normal: {
    label: 'Normal',
    shortLabel: 'NORMAL',
    severity: 'normal',
    color: '#10b981',
    badgeClass: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
    dotClass: 'bg-emerald-400',
    description: 'Benign network flow consistent with normal baseline traffic.',
  },
  synflood: {
    label: 'SYN Flood',
    shortLabel: 'SYNFLOOD',
    severity: 'critical',
    color: '#ef4444',
    badgeClass: 'bg-red-500/15 text-red-300 border-red-500/35',
    dotClass: 'bg-red-500',
    description: 'High-rate TCP SYN half-open flood exhausting target connection state.',
  },
  udpflood: {
    label: 'UDP Flood',
    shortLabel: 'UDPFLOOD',
    severity: 'critical',
    color: '#f97316',
    badgeClass: 'bg-orange-500/15 text-orange-300 border-orange-500/35',
    dotClass: 'bg-orange-500',
    description: 'Volumetric UDP packet flood saturating target ports or bandwidth.',
  },
  bruteforce: {
    label: 'Brute Force',
    shortLabel: 'BRUTEFORCE',
    severity: 'high',
    color: '#f43f5e',
    badgeClass: 'bg-rose-500/15 text-rose-300 border-rose-500/35',
    dotClass: 'bg-rose-500',
    description: 'Repeated authentication attempts targeting SSH, FTP, or login services.',
  },
  slowloris: {
    label: 'Slowloris',
    shortLabel: 'SLOWLORIS',
    severity: 'high',
    color: '#f59e0b',
    badgeClass: 'bg-amber-500/15 text-amber-300 border-amber-500/35',
    dotClass: 'bg-amber-400',
    description: 'Low-rate HTTP connection exhaustion keeping sockets open with partial headers.',
  },
  scan: {
    label: 'Port Scan',
    shortLabel: 'SCAN',
    severity: 'medium',
    color: '#eab308',
    badgeClass: 'bg-yellow-500/15 text-yellow-300 border-yellow-500/35',
    dotClass: 'bg-yellow-400',
    description: 'Host or port reconnaissance probing many destination ports across a short window.',
  },
  webattack: {
    label: 'Web Attack',
    shortLabel: 'WEBATTACK',
    severity: 'high',
    color: '#ec4899',
    badgeClass: 'bg-pink-500/15 text-pink-300 border-pink-500/35',
    dotClass: 'bg-pink-500',
    description: 'Application-layer HTTP exploit attempt (SQLi, XSS, path probing, or payload injection).',
  },
};

export const SEVERITY_META = {
  critical: {
    label: 'CRITICAL',
    badgeClass: 'bg-red-500/15 text-red-300 border-red-500/40',
    dotClass: 'bg-red-500',
  },
  high: {
    label: 'HIGH',
    badgeClass: 'bg-orange-500/15 text-orange-300 border-orange-500/40',
    dotClass: 'bg-orange-400',
  },
  medium: {
    label: 'MEDIUM',
    badgeClass: 'bg-amber-500/15 text-amber-300 border-amber-500/40',
    dotClass: 'bg-amber-400',
  },
  low: {
    label: 'LOW',
    badgeClass: 'bg-sky-500/15 text-sky-300 border-sky-500/40',
    dotClass: 'bg-sky-400',
  },
  normal: {
    label: 'NORMAL',
    badgeClass: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/35',
    dotClass: 'bg-emerald-400',
  },
};

export const STATUS_META = {
  connected: {
    label: 'Connected',
    badgeClass: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/35',
    dotClass: 'bg-emerald-400',
  },
  running: {
    label: 'Running',
    badgeClass: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/35',
    dotClass: 'bg-emerald-400 animate-pulse',
  },
  paused: {
    label: 'Paused',
    badgeClass: 'bg-amber-500/15 text-amber-300 border-amber-500/35',
    dotClass: 'bg-amber-400',
  },
  reconnecting: {
    label: 'Reconnecting',
    badgeClass: 'bg-amber-500/15 text-amber-300 border-amber-500/35',
    dotClass: 'bg-amber-400 animate-pulse',
  },
  connecting: {
    label: 'Connecting',
    badgeClass: 'bg-amber-500/15 text-amber-300 border-amber-500/35',
    dotClass: 'bg-amber-400 animate-pulse',
  },
  completed: {
    label: 'Completed',
    badgeClass: 'bg-sky-500/15 text-sky-300 border-sky-500/35',
    dotClass: 'bg-sky-400',
  },
  stopped: {
    label: 'Stopped',
    badgeClass: 'bg-slate-700/60 text-slate-300 border-slate-600/60',
    dotClass: 'bg-slate-400',
  },
  idle: {
    label: 'Idle',
    badgeClass: 'bg-slate-800/80 text-slate-400 border-slate-700',
    dotClass: 'bg-slate-500',
  },
  disconnected: {
    label: 'Disconnected',
    badgeClass: 'bg-red-500/15 text-red-300 border-red-500/35',
    dotClass: 'bg-red-500',
  },
  error: {
    label: 'Error',
    badgeClass: 'bg-red-500/15 text-red-300 border-red-500/35',
    dotClass: 'bg-red-500',
  },
};

export function getAttackMeta(label) {
  const key = String(label || 'normal').toLowerCase();
  return (
    ATTACK_META[key] || {
      label: key.toUpperCase(),
      shortLabel: key.toUpperCase(),
      severity: 'medium',
      color: '#94a3b8',
      badgeClass: 'bg-slate-700/60 text-slate-200 border-slate-600',
      dotClass: 'bg-slate-400',
      description: 'Detected anomalous traffic classification.',
    }
  );
}
