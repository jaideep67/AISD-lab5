import React, { useEffect, useRef, useState } from 'react';
import { Check, Copy, Lock, Terminal, Trash2, Unlock } from 'lucide-react';

export default function TerminalPanel({
  lines = [],
  title = 'Detector Terminal Output',
  sourceTag,
  onClear,
  heightClass = 'h-72',
  emptyMessage = 'Awaiting detector output (detect_core.alert_text lines will stream here)...',
}) {
  const [autoScroll, setAutoScroll] = useState(true);
  const [copied, setCopied] = useState(false);
  const scrollRef = useRef(null);

  useEffect(() => {
    if (autoScroll && scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [lines, autoScroll]);

  const normalizedLines = lines.map((item, idx) =>
    typeof item === 'string' ? { id: idx, text: item } : { id: item.id || idx, text: item.text || '' }
  );

  const handleCopy = async () => {
    if (!normalizedLines.length) return;
    try {
      await navigator.clipboard.writeText(normalizedLines.map((l) => l.text).join('\n'));
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // clipboard unavailable
    }
  };

  return (
    <div className="flex flex-col overflow-hidden rounded-xl border border-slate-800 bg-[#080c16]">
      {/* Terminal Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 bg-[#0d1322] px-3.5 py-2.5">
        <div className="flex items-center gap-2">
          <Terminal className="h-4 w-4 text-emerald-400" />
          <span className="text-xs font-semibold tracking-wide text-slate-200">{title}</span>
          {sourceTag && (
            <span className="rounded border border-slate-700 bg-slate-800/80 px-2 py-0.5 font-mono text-[10px] text-slate-300">
              {sourceTag}
            </span>
          )}
          <span className="font-mono text-[11px] tabular-nums text-slate-500">
            {normalizedLines.length} lines
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setAutoScroll((prev) => !prev)}
            className={`inline-flex items-center gap-1 rounded border px-2 py-1 text-[11px] font-medium transition-colors ${
              autoScroll
                ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                : 'border-slate-700 bg-slate-800/70 text-slate-400 hover:text-slate-200'
            }`}
            title="Toggle automatic scroll to latest alert line"
          >
            {autoScroll ? <Lock className="h-3 w-3" /> : <Unlock className="h-3 w-3" />}
            <span>Auto-scroll</span>
          </button>

          <button
            type="button"
            onClick={handleCopy}
            disabled={!normalizedLines.length}
            className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-800/70 px-2 py-1 text-[11px] font-medium text-slate-300 transition-colors hover:bg-slate-700/70 disabled:opacity-40"
            title="Copy all terminal lines"
          >
            {copied ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
            <span>{copied ? 'Copied' : 'Copy'}</span>
          </button>

          {onClear && (
            <button
              type="button"
              onClick={onClear}
              disabled={!normalizedLines.length}
              className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-800/70 px-2 py-1 text-[11px] font-medium text-slate-300 transition-colors hover:border-red-500/40 hover:text-red-300 disabled:opacity-40"
              title="Clear terminal buffer"
            >
              <Trash2 className="h-3 w-3" />
              <span>Clear</span>
            </button>
          )}
        </div>
      </div>

      {/* Terminal Body */}
      <div
        ref={scrollRef}
        className={`${heightClass} overflow-y-auto px-3.5 py-2.5 font-mono text-xs leading-relaxed`}
      >
        {normalizedLines.length === 0 ? (
          <div className="flex h-full items-center justify-center text-slate-500">
            <span>{emptyMessage}</span>
          </div>
        ) : (
          <div className="space-y-0.5">
            {normalizedLines.map((line) => {
              const isAlert = line.text.includes('[ALERT]');
              return (
                <div
                  key={line.id}
                  className={`whitespace-pre rounded px-1.5 py-0.5 ${
                    isAlert
                      ? 'text-slate-200 hover:bg-slate-800/50'
                      : 'text-slate-400 hover:bg-slate-800/40'
                  }`}
                >
                  {isAlert ? (
                    <AlertLineHighlight text={line.text} />
                  ) : (
                    <span>{line.text}</span>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}

function AlertLineHighlight({ text }) {
  const marker = '[ALERT]';
  const idx = text.indexOf(marker);
  if (idx === -1) return <span>{text}</span>;

  const prefix = text.slice(0, idx);
  const rest = text.slice(idx + marker.length);
  const fromIdx = rest.indexOf('from ');
  const labelPart = fromIdx >= 0 ? rest.slice(0, fromIdx) : rest;
  const suffixPart = fromIdx >= 0 ? rest.slice(fromIdx) : '';

  return (
    <>
      <span className="text-slate-400">{prefix}</span>
      <span className="font-semibold text-red-400">{marker}</span>
      <span className="font-semibold text-amber-300">{labelPart}</span>
      <span className="text-slate-300">{suffixPart}</span>
    </>
  );
}
