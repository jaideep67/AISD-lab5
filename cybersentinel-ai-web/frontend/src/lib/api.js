import { API_BASE } from './types.js';

export class ApiError extends Error {
  constructor(message, status, detail) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
  }
}

async function request(path, options = {}) {
  const url = `${API_BASE}${path}`;
  const headers = {
    ...(options.body ? { 'Content-Type': 'application/json' } : {}),
    ...(options.headers || {}),
  };

  const response = await fetch(url, {
    ...options,
    headers,
  });

  const contentType = response.headers.get('content-type') || '';
  const isJson = contentType.includes('application/json');
  const payload = isJson ? await response.json().catch(() => null) : await response.text().catch(() => '');

  if (!response.ok) {
    const detail =
      (payload && typeof payload === 'object' && (payload.detail || payload.message)) ||
      (typeof payload === 'string' && payload) ||
      response.statusText;
    throw new ApiError(detail || `HTTP ${response.status}`, response.status, payload);
  }

  return payload;
}

// ---------------------------------------------------------------------------
// 4.1 Health & System Status
// ---------------------------------------------------------------------------
export function getHealth() {
  return request('/api/health');
}

// ---------------------------------------------------------------------------
// 4.2 Live Monitoring & VM Bridge
// ---------------------------------------------------------------------------
export function getLiveStatus() {
  return request('/api/live/status');
}

export function startSimulatedLive(payload) {
  return request('/api/live/start-simulated', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function stopLive() {
  return request('/api/live/stop', {
    method: 'POST',
  });
}

export function ingestLiveAlerts(payload) {
  return request('/api/live/ingest', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function getLiveIncidents() {
  return request('/api/live/incidents');
}

export function getLiveAlerts(limit = 100) {
  return request(`/api/live/alerts?limit=${encodeURIComponent(limit)}`);
}

// ---------------------------------------------------------------------------
// 4.3 Simulation / Replay Engine
// ---------------------------------------------------------------------------
export function getSimulationDatasets() {
  return request('/api/simulation/datasets');
}

export function startSimulation(payload) {
  return request('/api/simulation/start', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function pauseSimulation() {
  return request('/api/simulation/pause', { method: 'POST' });
}

export function resumeSimulation() {
  return request('/api/simulation/resume', { method: 'POST' });
}

export function stopSimulation() {
  return request('/api/simulation/stop', { method: 'POST' });
}

export function getSimulationStatus() {
  return request('/api/simulation/status');
}

export function getSimulationAlerts(limit = 200) {
  return request(`/api/simulation/alerts?limit=${encodeURIComponent(limit)}`);
}

// ---------------------------------------------------------------------------
// 4.4 Dataset & Model Analytics
// ---------------------------------------------------------------------------
export function getAnalyticsSummary() {
  return request('/api/analytics/summary');
}

export function getAnalyticsResults() {
  return request('/api/analytics/results');
}

export function getAnalyticsFeatures() {
  return request('/api/analytics/features');
}

export function getAnalyticsConfusionMatrix() {
  return request('/api/analytics/confusion-matrix');
}

export function getAnalyticsAssetUrl(filename) {
  return `${API_BASE}/api/analytics/assets/${encodeURIComponent(filename)}`;
}

// ---------------------------------------------------------------------------
// 4.5 Agentic AI Triage
// ---------------------------------------------------------------------------
export function getAgentStatus() {
  return request('/api/agent/status');
}

export function getAgentAlerts() {
  return request('/api/agent/alerts');
}

export function investigateAlert(payload) {
  return request('/api/agent/investigate', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function submitAgentDecision(payload) {
  return request('/api/agent/decision', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function getAgentAuditLog() {
  return request('/api/agent/audit-log');
}
