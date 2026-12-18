import React from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import Navbar from './components/Navbar.jsx';
import { WsProvider, useWsContext } from './lib/ws.js';
import LivePage from './pages/LivePage.jsx';
import SimulationPage from './pages/SimulationPage.jsx';
import AnalyticsPage from './pages/AnalyticsPage.jsx';
import TriagePage from './pages/TriagePage.jsx';

function AppShell() {
  const { connectionState } = useWsContext();

  return (
    <div className="min-h-screen bg-[#070b14] text-slate-100">
      <Navbar wsState={connectionState} />
      <main className="mx-auto max-w-[1440px] px-4 py-5 sm:px-6">
        <Routes>
          <Route path="/" element={<LivePage />} />
          <Route path="/simulation" element={<SimulationPage />} />
          <Route path="/analytics" element={<AnalyticsPage />} />
          <Route path="/triage" element={<TriagePage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </div>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <WsProvider>
        <AppShell />
      </WsProvider>
    </BrowserRouter>
  );
}
