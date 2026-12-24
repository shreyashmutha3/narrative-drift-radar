import React from 'react';
import { AlertTriangle, GitBranch, Globe, Radio, RefreshCw, Scale, ShieldAlert, TrendingDown, TrendingUp } from 'lucide-react';
import type { DailyMarketBrief } from '../types/api';

const COUNTRIES = [
  'All Global',
  'United States',
  'India',
  'United Kingdom',
  'Europe',
  'Japan',
  'Hong Kong',
];

const SECTORS = [
  'All Sectors',
  'AI & Semiconductors',
  'Technology & Cloud',
  'Power & Energy',
  'Banking & Finance',
  'Autos & EV',
  'Metals & Mining',
  'Healthcare & Pharma',
  'Consumer & Retail',
];

interface AdversarialBriefProps {
  brief: DailyMarketBrief | null;
  loading: boolean;
  country: string;
  sector: string;
  liveAutoUpdate: boolean;
  lastUpdated: string;
  onCountryChange: (c: string) => void;
  onSectorChange: (s: string) => void;
  onToggleLive: () => void;
  onRefresh: () => void;
}

export const AdversarialBrief: React.FC<AdversarialBriefProps> = ({
  brief,
  loading,
  country,
  sector,
  liveAutoUpdate,
  lastUpdated,
  onCountryChange,
  onSectorChange,
  onToggleLive,
  onRefresh,
}) => {
  const convictionPct = brief ? Math.round(brief.conviction_score * 100) : 0;
  const bullCount = brief?.bull_case.length ?? 0;
  const bearCount = brief?.bear_case.length ?? 0;

  let regimeLabel = 'BALANCED / MIXED';
  let regimeCls = 'border-amber-500/40 bg-amber-500/15 text-amber-300';
  let isBullRun = false;
  if (bullCount > bearCount && convictionPct >= 45) {
    regimeLabel = 'BULL RUN MOMENTUM';
    regimeCls = 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300';
    isBullRun = true;
  } else if (bearCount > bullCount || convictionPct < 30) {
    regimeLabel = 'BEARISH PRESSURE';
    regimeCls = 'border-rose-500/40 bg-rose-500/15 text-rose-300';
  }

  return (
    <section className="panel-card flex h-full flex-col gap-3 p-3.5">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#1e293b] pb-2">
        <div className="flex flex-wrap items-center gap-2">
          <Scale className="h-4 w-4 text-purple-400" />
          <h2 className="text-xs font-bold uppercase tracking-wider text-slate-100">
            Bull vs. Bear Market Brief
          </h2>
          {brief && (
            <span
              className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 font-mono text-[9px] font-bold uppercase ${regimeCls}`}
            >
              {isBullRun ? <TrendingUp className="h-3 w-3" /> : <TrendingDown className="h-3 w-3" />}
              {regimeLabel}
            </span>
          )}
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={onToggleLive}
            className={`inline-flex items-center gap-1 rounded border px-2 py-1 font-mono text-[10px] font-semibold transition-colors ${
              liveAutoUpdate
                ? 'border-emerald-500/50 bg-emerald-500/15 text-emerald-300'
                : 'border-[#1e293b] bg-[#060911] text-slate-400 hover:text-slate-200'
            }`}
            title="Auto-refresh every 60 seconds"
          >
            <Radio className={`h-3 w-3 ${liveAutoUpdate ? 'animate-pulse' : ''}`} />
            {liveAutoUpdate ? 'LIVE ON' : 'LIVE OFF'}
          </button>
          <button type="button" onClick={onRefresh} disabled={loading} className="btn-ghost">
            <RefreshCw className={`h-3 w-3 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>
      </div>

      {/* Country & Sector Wise Filters */}
      <div className="flex flex-wrap items-center gap-2 rounded border border-[#1e293b] bg-[#060911] p-2">
        <div className="flex min-w-[140px] flex-1 items-center gap-1.5">
          <Globe className="h-3.5 w-3.5 shrink-0 text-blue-400" />
          <select
            aria-label="Filter brief by country"
            value={country}
            onChange={(e) => onCountryChange(e.target.value)}
            className="w-full rounded border border-[#1e293b] bg-[#0d1321] px-2 py-1 text-[11px] text-slate-100 focus:border-blue-500 focus:outline-none"
          >
            {COUNTRIES.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </div>
        <div className="flex min-w-[160px] flex-1 items-center gap-1.5">
          <select
            aria-label="Filter brief by sector"
            value={sector}
            onChange={(e) => onSectorChange(e.target.value)}
            className="w-full rounded border border-[#1e293b] bg-[#0d1321] px-2 py-1 text-[11px] text-slate-100 focus:border-blue-500 focus:outline-none"
          >
            {SECTORS.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </div>
        {lastUpdated && (
          <span className="font-mono text-[9px] text-slate-500 tabular-nums">
            Updated {lastUpdated}
          </span>
        )}
      </div>

      {loading && !brief ? (
        <div className="py-8 text-center font-mono text-xs text-slate-500">
          Scanning live news for {country} · {sector}…
        </div>
      ) : !brief ? (
        <div className="py-8 text-center font-mono text-xs text-slate-500">
          No market brief loaded yet.
        </div>
      ) : (
        <>
          {/* Conviction Meter */}
          <div className="rounded border border-[#1e293b] bg-[#060911] p-2.5">
            <div className="mb-1 flex flex-wrap items-center justify-between gap-2 font-mono text-[10px] text-slate-400 tabular-nums">
              <span>
                CONFIDENCE SCORE ·{' '}
                <strong className="text-slate-200">
                  {country} · {sector}
                </strong>
                {brief.dropped_unverified_claims > 0 && (
                  <span> · {brief.dropped_unverified_claims} unverified dropped</span>
                )}
              </span>
              <span className="font-bold text-slate-100">{convictionPct}%</span>
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-slate-800">
              <div
                className={`h-full transition-all ${
                  convictionPct >= 60
                    ? 'bg-emerald-500'
                    : convictionPct >= 35
                      ? 'bg-amber-500'
                      : 'bg-rose-500'
                }`}
                style={{ width: `${convictionPct}%` }}
              />
            </div>
          </div>

          {/* Side-by-side Bull vs Bear */}
          <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2">
            <div className="rounded border border-emerald-500/25 bg-[#060911] p-2.5">
              <div className="mb-2 font-mono text-[10px] font-bold uppercase tracking-wider text-emerald-400">
                ▲ Bull Case ({brief.bull_case.length})
              </div>
              <div className="space-y-2">
                {brief.bull_case.length === 0 ? (
                  <div className="py-3 text-[11px] italic text-slate-500">
                    No strong bullish signals found in this sector right now.
                  </div>
                ) : (
                  brief.bull_case.map((p, idx) => (
                    <div
                      key={`bull-${idx}`}
                      className="border-b border-[#1e293b] pb-1.5 text-[11px] last:border-none last:pb-0"
                    >
                      <p className="text-slate-200">{p.claim}</p>
                      <span className="mt-1 inline-block rounded border border-emerald-500/20 bg-emerald-500/10 px-1.5 py-0.5 font-mono text-[9px] text-emerald-300">
                        {p.citation}
                      </span>
                    </div>
                  ))
                )}
              </div>
            </div>

            <div className="rounded border border-rose-500/25 bg-[#060911] p-2.5">
              <div className="mb-2 font-mono text-[10px] font-bold uppercase tracking-wider text-rose-400">
                ▼ Bear / Risk Case ({brief.bear_case.length})
              </div>
              <div className="space-y-2">
                {brief.bear_case.length === 0 ? (
                  <div className="py-3 text-[11px] italic text-slate-500">
                    No major bearish risks found in this sector right now.
                  </div>
                ) : (
                  brief.bear_case.map((p, idx) => (
                    <div
                      key={`bear-${idx}`}
                      className="border-b border-[#1e293b] pb-1.5 text-[11px] last:border-none last:pb-0"
                    >
                      <p className="text-slate-200">{p.claim}</p>
                      <span className="mt-1 inline-block rounded border border-rose-500/20 bg-rose-500/10 px-1.5 py-0.5 font-mono text-[9px] text-rose-300">
                        {p.citation}
                      </span>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>

          {/* Contradictions + Ripples */}
          <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2">
            <div className="rounded border border-[#1e293b] bg-[#060911] p-2.5">
              <div className="mb-1.5 flex items-center gap-1.5 font-mono text-[10px] font-bold uppercase tracking-wider text-amber-400">
                <AlertTriangle className="h-3.5 w-3.5" />
                Contradictions ({brief.contradictions_found.length})
              </div>
              <div className="max-h-36 space-y-1.5 overflow-auto pr-1">
                {brief.contradictions_found.length === 0 ? (
                  <div className="text-[10px] italic text-slate-500">
                    No major thesis reversals detected in this slice.
                  </div>
                ) : (
                  brief.contradictions_found.slice(0, 5).map((c, idx) => (
                    <div
                      key={`c-${idx}`}
                      className="rounded border border-[#1e293b] bg-[#0d1321] p-1.5 text-[10px]"
                    >
                      <div className="flex justify-between font-mono">
                        <strong className="text-slate-100">
                          {c.entity} · {c.claim_type.replace(/_/g, ' ')}
                        </strong>
                        <span className="text-amber-300 tabular-nums">
                          Shift {c.hedging_delta >= 0 ? '+' : ''}
                          {c.hedging_delta.toFixed(2)}
                        </span>
                      </div>
                      <div className="mt-0.5 text-slate-400">{c.explanation}</div>
                    </div>
                  ))
                )}
              </div>
            </div>

            <div className="rounded border border-[#1e293b] bg-[#060911] p-2.5">
              <div className="mb-1.5 flex items-center gap-1.5 font-mono text-[10px] font-bold uppercase tracking-wider text-purple-400">
                <GitBranch className="h-3.5 w-3.5" />
                Supply-Chain Ripples ({brief.ripple_alerts.length})
              </div>
              <div className="max-h-36 space-y-1.5 overflow-auto pr-1">
                {brief.ripple_alerts.length === 0 ? (
                  <div className="text-[10px] italic text-slate-500">
                    No active supplier disruption ripples for this selection.
                  </div>
                ) : (
                  brief.ripple_alerts.slice(0, 5).map((r, idx) => (
                    <div
                      key={`r-${idx}`}
                      className="rounded border border-[#1e293b] bg-[#0d1321] p-1.5 text-[10px]"
                    >
                      <div className="flex justify-between font-mono">
                        <strong className="text-purple-200">
                          {r.supplier} → {r.downstream_ticker}
                        </strong>
                        <span className="uppercase text-slate-400">{r.criticality}</span>
                      </div>
                      <div className="mt-0.5 text-slate-400">
                        {r.relationship} (exp {Math.round(r.revenue_exposure_pct * 100)}%, lag{' '}
                        {r.lag_days}d)
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>

          {/* Invalidation Trigger */}
          <div className="mt-auto flex items-start gap-2 rounded border border-amber-500/35 bg-amber-500/10 p-2.5 text-[11px] text-amber-100">
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
            <div>
              <div className="font-mono text-[9px] font-bold uppercase tracking-wider text-amber-400">
                What Would Break This View
              </div>
              <div>{brief.invalidation_trigger}</div>
            </div>
          </div>
        </>
      )}
    </section>
  );
};
