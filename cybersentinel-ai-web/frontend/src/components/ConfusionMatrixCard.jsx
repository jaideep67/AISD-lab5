import React, { useEffect, useMemo, useState } from 'react';
import { Grid, Image as ImageIcon, Maximize2, X } from 'lucide-react';
import { getAnalyticsAssetUrl } from '../lib/api.js';

const TABS = [
  { id: 'all', label: 'All Figures (6)' },
  { id: 'confusion_matrix', label: 'Confusion Matrices (2)' },
  { id: 'eda', label: 'EDA & Feature Selection (4)' },
];

const FALLBACK_FIGURES = [
  {
    filename: 'confusion_unseen.png',
    title: 'Unseen-Settings Confusion Matrix (v4/v5 Evaluation)',
    category: 'confusion_matrix',
    description:
      'Confusion matrix on held-out unseen attack settings (rounds 9, 10, 12), showing ML closed-port synflood->scan confusion before hybrid rules.',
    exists: true,
  },
  {
    filename: 'confusion_best.png',
    title: 'Best Model Confusion Matrix (XGBoost)',
    category: 'confusion_matrix',
    description: 'Confusion matrix for the selected 22-feature XGBoost model across evaluated classes.',
    exists: true,
  },
  {
    filename: 'class_counts.png',
    title: 'Class Balance Across Dataset',
    category: 'eda',
    description: 'Flow counts per class showing severe imbalance (normal 21,678 down to webattack 36).',
    exists: true,
  },
  {
    filename: 'correlation_top15.png',
    title: 'Top 15 Feature Correlation Matrix',
    category: 'eda',
    description:
      'Correlation structure used to drop 35 redundant features (>0.95 correlation) from 66 engineered features.',
    exists: true,
  },
  {
    filename: 'f1_vs_k.png',
    title: 'Macro-F1 vs Selected Feature Count (k)',
    category: 'eda',
    description:
      'Feature-selection curve on training validation rounds justifying k=22 over minimal k=3.',
    exists: true,
  },
  {
    filename: 'mutual_info_top20.png',
    title: 'Top 20 Features by Mutual Information',
    category: 'eda',
    description:
      'Mutual information ranking across packet-size, byte-rate, PIAT, TCP flag, and 10s window features.',
    exists: true,
  },
];

export default function ConfusionMatrixCard({ figuresData, loading = false }) {
  const [activeTab, setActiveTab] = useState('all');
  const [selectedFilename, setSelectedFilename] = useState('confusion_unseen.png');
  const [zoomedFigure, setZoomedFigure] = useState(null);
  const [imgErrors, setImgErrors] = useState({});

  const allFigures = useMemo(() => {
    const list = figuresData?.figures;
    return Array.isArray(list) && list.length > 0 ? list : FALLBACK_FIGURES;
  }, [figuresData]);

  const filteredFigures = useMemo(() => {
    if (activeTab === 'all') return allFigures;
    return allFigures.filter((f) => f.category === activeTab);
  }, [allFigures, activeTab]);

  useEffect(() => {
    if (!filteredFigures.length) return;
    const stillVisible = filteredFigures.some((f) => f.filename === selectedFilename);
    if (!stillVisible) {
      setSelectedFilename(filteredFigures[0].filename);
    }
  }, [filteredFigures, selectedFilename]);

  const activeFigure = useMemo(
    () => filteredFigures.find((f) => f.filename === selectedFilename) || filteredFigures[0] || null,
    [filteredFigures, selectedFilename]
  );

  const handleImgError = (filename) => {
    setImgErrors((prev) => ({ ...prev, [filename]: true }));
  };

  return (
    <section className="soc-panel p-5">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-800 pb-4">
        <div>
          <div className="flex items-center gap-2">
            <Grid className="h-4 w-4 text-sky-400" />
            <h2 className="text-base font-semibold text-slate-100">
              Verified Confusion Matrices &amp; EDA Artifacts
            </h2>
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Served directly from <code className="text-slate-300">cybersentinel_code/v2/results/</code> via{' '}
            <code className="text-slate-300">/api/analytics/assets/&lt;filename&gt;</code>. Click any figure to inspect full resolution.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {TABS.map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className={`rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors ${
                activeTab === tab.id
                  ? 'border-sky-500/40 bg-sky-500/15 text-sky-300'
                  : 'border-slate-700/80 bg-slate-900/60 text-slate-400 hover:border-slate-600 hover:text-slate-200'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      {/* Spotlight Viewer + Thumbnail Gallery */}
      <div className="mt-4 grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* Active Spotlight Figure */}
        <div className="rounded-xl border border-slate-800 bg-[#111827] p-4 lg:col-span-7">
          {activeFigure ? (
            <>
              <div className="mb-3 flex items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <span
                      className={`rounded border px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase ${
                        activeFigure.category === 'confusion_matrix'
                          ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                          : 'border-sky-500/30 bg-sky-500/10 text-sky-300'
                      }`}
                    >
                      {activeFigure.category === 'confusion_matrix' ? 'Confusion Matrix' : 'EDA'}
                    </span>
                    <span className="font-mono text-[11px] text-slate-400">
                      {activeFigure.filename}
                    </span>
                  </div>
                  <h3 className="mt-1 text-sm font-semibold text-slate-100">{activeFigure.title}</h3>
                </div>

                <button
                  type="button"
                  onClick={() => setZoomedFigure(activeFigure)}
                  className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-slate-700 bg-slate-800/80 px-2.5 py-1 text-xs font-medium text-slate-200 transition-colors hover:border-sky-500/40 hover:text-sky-300"
                >
                  <Maximize2 className="h-3.5 w-3.5" />
                  <span>Expand</span>
                </button>
              </div>

              <div
                onClick={() => setZoomedFigure(activeFigure)}
                role="button"
                tabIndex={0}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    setZoomedFigure(activeFigure);
                  }
                }}
                className="group relative flex min-h-[280px] cursor-pointer items-center justify-center overflow-hidden rounded-lg border border-slate-800 bg-white/95 p-2"
              >
                {loading ? (
                  <div className="text-xs text-slate-500">Loading figure...</div>
                ) : activeFigure.exists === false || imgErrors[activeFigure.filename] ? (
                  <div className="flex flex-col items-center gap-2 py-12 text-center text-xs text-slate-500">
                    <ImageIcon className="h-8 w-8 text-slate-400" />
                    <span>Asset unavailable: {activeFigure.filename}</span>
                  </div>
                ) : (
                  <img
                    src={getAnalyticsAssetUrl(activeFigure.filename)}
                    alt={activeFigure.title}
                    onError={() => handleImgError(activeFigure.filename)}
                    className="max-h-[380px] w-auto object-contain transition-transform duration-200 group-hover:scale-[1.01]"
                  />
                )}
              </div>

              <p className="mt-3 text-xs leading-relaxed text-slate-400">
                {activeFigure.description}
              </p>
            </>
          ) : (
            <div className="flex h-64 items-center justify-center text-xs text-slate-500">
              Select a figure to preview.
            </div>
          )}
        </div>

        {/* Gallery Grid */}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:col-span-5">
          {filteredFigures.map((fig) => {
            const isSelected = activeFigure?.filename === fig.filename;
            const failed = fig.exists === false || imgErrors[fig.filename];
            return (
              <button
                key={fig.filename}
                type="button"
                onClick={() => setSelectedFilename(fig.filename)}
                className={`flex flex-col overflow-hidden rounded-xl border text-left transition-all ${
                  isSelected
                    ? 'border-sky-500/60 bg-sky-500/10 ring-1 ring-sky-500/30'
                    : 'border-slate-800 bg-[#111827] hover:border-slate-700'
                }`}
              >
                <div className="flex h-28 w-full items-center justify-center overflow-hidden border-b border-slate-800 bg-white/95 p-1.5">
                  {failed ? (
                    <span className="text-[11px] text-slate-500">{fig.filename}</span>
                  ) : (
                    <img
                      src={getAnalyticsAssetUrl(fig.filename)}
                      alt={fig.title}
                      loading="lazy"
                      onError={() => handleImgError(fig.filename)}
                      className="h-full w-full object-contain"
                    />
                  )}
                </div>
                <div className="p-2.5">
                  <div className="flex items-center justify-between gap-1">
                    <span className="truncate font-mono text-[10px] text-slate-400">
                      {fig.filename}
                    </span>
                    <span
                      className={`shrink-0 rounded px-1 py-0.5 text-[9px] font-semibold uppercase ${
                        fig.category === 'confusion_matrix'
                          ? 'bg-emerald-500/15 text-emerald-300'
                          : 'bg-sky-500/15 text-sky-300'
                      }`}
                    >
                      {fig.category === 'confusion_matrix' ? 'CM' : 'EDA'}
                    </span>
                  </div>
                  <p className="mt-1 line-clamp-2 text-xs font-medium text-slate-200">{fig.title}</p>
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {/* Fullscreen Lightbox Modal */}
      {zoomedFigure && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm"
          onClick={() => setZoomedFigure(null)}
        >
          <div
            className="relative max-h-[92vh] w-full max-w-5xl overflow-auto rounded-2xl border border-slate-700 bg-[#0d1322] p-5 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mb-3 flex items-start justify-between gap-3">
              <div>
                <span className="font-mono text-xs text-sky-300">{zoomedFigure.filename}</span>
                <h3 className="text-base font-semibold text-slate-100">{zoomedFigure.title}</h3>
              </div>
              <button
                type="button"
                onClick={() => setZoomedFigure(null)}
                aria-label="Close figure modal"
                className="rounded-lg border border-slate-700 bg-slate-800 p-1.5 text-slate-300 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="flex justify-center rounded-xl bg-white p-3">
              <img
                src={getAnalyticsAssetUrl(zoomedFigure.filename)}
                alt={zoomedFigure.title}
                className="max-h-[72vh] w-auto object-contain"
              />
            </div>
            <p className="mt-3 text-xs text-slate-300">{zoomedFigure.description}</p>
          </div>
        </div>
      )}
    </section>
  );
}
