import React from 'react';
import { Activity, Clock, Database, Lock, Radio, RefreshCw } from 'lucide-react';
import type { HealthResponse } from '../types/api';

interface TopBarProps {
  health: HealthResponse | null;
  backendError: string | null;
  backendWaking?: boolean;
  liveDataUsed: boolean;
  asOfDate: string;
  onAsOfDateChange: (value: string) => void;
  onRefreshAll: () => void;
  refreshing: boolean;
}

const PRESET_DATES = ['2026-12-10', '2026-12-12', '2026-12-22', '2026-12-23'];

export const TopBar: React.FC<TopBarProps> = ({
  health,
  backendError,
  backendWaking = false,
  liveDataUsed,
  asOfDate,
  onAsOfDateChange,
  onRefreshAll,
  refreshing,
}) => {
  const isPitLocked = Boolean(asOfDate.trim());
  const healthy = health?.status === 'ok' && !backendError && !backendWaking;

  return (
    <header className="sticky top-0 z-40 border-b border-[#1e293b] bg-[#060911]/95 backdrop-blur-md">
      <div className="mx-auto flex max-w-[1600px] flex-wrap items-center justify-between gap-3 px-4 py-2.5">
        {/* Left: Brand & Status */}
        <div className="flex items-center gap-3">
          <div className="flex h-8 w-8 items-center justify-center rounded border border-blue-500/40 bg-blue-500/10 text-blue-400">
            <Activity className="h-4 w-4" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-sm font-bold tracking-tight text-slate-100">
                Narrative Drift &amp; Contradiction Radar
              </h1>
              <span className="hidden rounded border border-slate-700 bg-slate-800/70 px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-slate-300 sm:inline">
                Quant Terminal
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-2.5 font-mono text-[10px] text-slate-400 tabular-nums">
              <span className="inline-flex items-center gap-1.5">
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    healthy
                      ? 'bg-emerald-400 shadow-[0_0_8px_#34d399]'
                      : backendWaking
                        ? 'animate-pulse bg-amber-400'
                        : 'bg-rose-500'
                  }`}
                />
                {healthy ? 'API ONLINE' : backendWaking ? 'API WAKING' : 'API OFFLINE'}
              </span>
              {health && (
                <>
                  <span className="text-slate-600">|</span>
                  <span className="inline-flex items-center gap-1">
                    <Database className="h-3 w-3 text-slate-500" />
                    {health.vector_backend.toUpperCase()}
                  </span>
                  <span className="text-slate-600">|</span>
                  <span>{health.indexed_chunks} CHUNKS</span>
                  <span className="text-slate-600">|</span>
                  <span>{health.claims_count} CLAIMS</span>
                  <span className="text-slate-600">|</span>
                  <span>LLM:{health.llm_provider.toUpperCase()}</span>
                </>
              )}
              <span className="text-slate-600">|</span>
              <span
                className={`inline-flex items-center gap-1 rounded px-1.5 py-0.2 font-semibold ${
                  liveDataUsed
                    ? 'bg-emerald-500/15 text-emerald-300'
                    : 'bg-slate-800 text-slate-300'
                }`}
              >
                <Radio className="h-2.5 w-2.5" />
                {liveDataUsed ? 'LIVE FEED' : 'OFFLINE FIXTURE'}
              </span>
            </div>
          </div>
        </div>

        {/* Right: Global as_of_date Time-Machine */}
        <div className="flex flex-wrap items-center gap-2">
          <div
            className={`flex items-center gap-2 rounded border px-2 py-1 ${
              isPitLocked
                ? 'border-amber-500/50 bg-amber-500/10'
                : 'border-[#1e293b] bg-[#0d1321]'
            }`}
          >
            {isPitLocked ? (
              <Lock className="h-3.5 w-3.5 text-amber-400" />
            ) : (
              <Clock className="h-3.5 w-3.5 text-slate-400" />
            )}
            <span
              className={`font-mono text-[10px] font-bold tracking-wider ${
                isPitLocked ? 'text-amber-300' : 'text-emerald-400'
              }`}
            >
              {isPitLocked ? 'UP TO DATE' : 'ALL LATEST'}
            </span>
            <input
              type="date"
              aria-label="Show news only up to this date"
              value={asOfDate}
              onChange={(e) => onAsOfDateChange(e.target.value)}
              className="rounded border border-[#1e293b] bg-[#060911] px-1.5 py-0.5 font-mono text-[11px] text-slate-200 tabular-nums focus:border-amber-400 focus:outline-none"
            />
            {isPitLocked && (
              <button
                type="button"
                onClick={() => onAsOfDateChange('')}
                className="font-mono text-[10px] text-amber-300 hover:text-white"
              >
                CLEAR
              </button>
            )}
          </div>

          <div className="hidden items-center gap-1 xl:flex">
            {PRESET_DATES.map((dt) => (
              <button
                key={dt}
                type="button"
                onClick={() => onAsOfDateChange(dt)}
                className={`rounded border px-1.5 py-1 font-mono text-[10px] tabular-nums transition-colors ${
                  asOfDate === dt
                    ? 'border-amber-500/60 bg-amber-500/20 text-amber-200'
                    : 'border-[#1e293b] bg-[#0d1321] text-slate-400 hover:border-slate-600 hover:text-slate-200'
                }`}
              >
                {dt.slice(5)}
              </button>
            ))}
          </div>

          <button type="button" onClick={onRefreshAll} disabled={refreshing} className="btn-ghost">
            <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? 'animate-spin' : ''}`} />
            Sync
          </button>
        </div>
      </div>
    </header>
  );
};
