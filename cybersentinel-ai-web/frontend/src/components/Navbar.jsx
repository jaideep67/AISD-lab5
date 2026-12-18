import React, { useEffect, useState } from 'react';
import { NavLink } from 'react-router-dom';
import { Activity, BarChart3, Bot, PlayCircle, Radio, Shield } from 'lucide-react';
import { getHealth } from '../lib/api.js';
import StatusBadge from './StatusBadge.jsx';

const NAV_ITEMS = [
  { to: '/', label: 'Live Monitoring', icon: Activity, end: true },
  { to: '/simulation', label: 'Simulation', icon: PlayCircle },
  { to: '/analytics', label: 'Dataset & Model', icon: BarChart3 },
  { to: '/triage', label: 'Agentic AI', icon: Bot },
];

export default function Navbar({ wsState }) {
  const [health, setHealth] = useState(null);
  const [apiReachable, setApiReachable] = useState(true);

  useEffect(() => {
    let active = true;

    const fetchHealth = async () => {
      try {
        const data = await getHealth();
        if (active) {
          setHealth(data);
          setApiReachable(true);
        }
      } catch {
        if (active) {
          setApiReachable(false);
        }
      }
    };

    fetchHealth();
    const timer = setInterval(fetchHealth, 12000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);

  const activeSourceLabel = (() => {
    if (!apiReachable) return 'API Offline';
    if (health?.active_live_source === 'live_vm') return 'Source: Live VM Stream';
    if (health?.active_live_source === 'simulated_live') return 'Source: Simulated Replay';
    if (health?.active_simulation_state === 'running') return 'Source: Batch Simulation';
    return 'Source: Standby';
  })();

  const activeSourceStatus = (() => {
    if (!apiReachable) return 'error';
    if (health?.active_live_source === 'live_vm') return 'running';
    if (health?.active_live_source === 'simulated_live') return 'paused';
    if (health?.active_simulation_state === 'running') return 'running';
    return 'idle';
  })();

  const effectiveWsStatus = wsState || (apiReachable ? 'connected' : 'disconnected');

  return (
    <header className="sticky top-0 z-40 border-b border-slate-800/90 bg-[#070b14]/95 backdrop-blur-md">
      <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-3 px-4 py-2.5 sm:px-6">
        {/* Brand */}
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-emerald-500/30 bg-emerald-500/10 text-emerald-400">
            <Shield className="h-5 w-5" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="text-sm font-bold tracking-tight text-slate-100">
                CyberSentinel AI
              </span>
              <span className="rounded border border-slate-700 bg-slate-800/80 px-1.5 py-0.5 font-mono text-[10px] font-medium text-slate-300">
                {health?.model_version || 'v5'} Hybrid
              </span>
            </div>
            <p className="text-[11px] text-slate-400">Network Intrusion Detection SOC</p>
          </div>
        </div>

        {/* Navigation Links */}
        <nav className="flex flex-wrap items-center gap-1" aria-label="Primary">
          {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                `inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                  isActive
                    ? 'border border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                    : 'border border-transparent text-slate-400 hover:bg-slate-800/70 hover:text-slate-200'
                }`
              }
            >
              <Icon className="h-3.5 w-3.5" />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>

        {/* Connection & Active Source Telemetry */}
        <div className="flex items-center gap-2">
          <div className="hidden items-center gap-1.5 rounded-md border border-slate-800 bg-[#0d1322] px-2.5 py-1 text-[11px] text-slate-300 md:inline-flex">
            <Radio className="h-3 w-3 text-slate-400" />
            <span>{health ? `${health.features_count} features` : 'SOC Bridge'}</span>
          </div>
          <StatusBadge
            status={activeSourceStatus}
            label={activeSourceLabel}
            size="xs"
          />
          <StatusBadge
            status={effectiveWsStatus}
            label={`WS: ${effectiveWsStatus}`}
            size="xs"
          />
        </div>
      </div>
    </header>
  );
}
