import React, { useState } from 'react';
import { ChevronDown, ChevronUp, Code2, Search, TrendingDown, TrendingUp } from 'lucide-react';
import type { TickerAnalysisResponse } from '../types/api';

interface TickerDeepDiveProps {
  tickerInput: string;
  onTickerInputChange: (t: string) => void;
  onAnalyze: (t?: string) => void;
  data: TickerAnalysisResponse | null;
  traceId: string;
  latencyMs: number;
  loading: boolean;
  error: string | null;
}

const QUICK_TICKERS = [
  'NVDA',
  'AAPL',
  'RELIANCE.NS',
  'ADANIENT.NS',
  'TCS.NS',
  '7203.T',
  '0700.HK',
  'SAP.DE',
  'HSBA.L',
  'SHOP.TO',
  'BHP.AX',
];

const CURRENCY_SYMBOLS: Record<string, string> = {
  USD: '$',
  INR: '₹',
  EUR: '€',
  GBP: '£',
  JPY: '¥',
  CNY: '¥',
  HKD: 'HK$',
  CAD: 'C$',
  AUD: 'A$',
  NZD: 'NZ$',
  KRW: '₩',
  CHF: 'CHF ',
  SGD: 'S$',
  BRL: 'R$',
  TWD: 'NT$',
  MXN: 'MX$',
  ZAR: 'R',
};

function formatPrice(price: number, currency?: unknown): string {
  const code = typeof currency === 'string' ? currency.toUpperCase() : 'USD';
  const sym = CURRENCY_SYMBOLS[code] ?? `${code} `;
  return `${sym}${price.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export const TickerDeepDive: React.FC<TickerDeepDiveProps> = ({
  tickerInput,
  onTickerInputChange,
  onAnalyze,
  data,
  traceId,
  latencyMs,
  loading,
  error,
}) => {
  const [showRaw, setShowRaw] = useState(false);

  const q = data?.quote;
  const tech = data?.technicals;
  const drift = data?.drift_summary;
  const div = data?.divergence;
  const rc = data?.reality_check;
  const pct = typeof q?.daily_change_pct === 'number' ? q.daily_change_pct : null;
  const volRatio = typeof tech?.volume_ratio === 'number' ? tech.volume_ratio : null;

  return (
    <section className="panel-card flex h-full flex-col p-3.5">
      <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2 border-b border-[#1e293b] pb-2">
        <div className="flex items-center gap-2">
          <Search className="h-4 w-4 text-blue-400" />
          <h2 className="text-xs font-bold uppercase tracking-wider text-slate-100">
            Single-Name Quant Teardown
          </h2>
          <span className="font-mono text-[10px] text-slate-500">GET /analyze/{'{ticker}'}</span>
        </div>
        <div className="flex items-center gap-1.5">
          <input
            value={tickerInput}
            onChange={(e) => onTickerInputChange(e.target.value.toUpperCase())}
            onKeyDown={(e) => e.key === 'Enter' && onAnalyze()}
            placeholder="NVDA, AAPL, RELIANCE.NS"
            className="terminal-input w-36 font-mono uppercase"
          />
          <button type="button" onClick={() => onAnalyze()} disabled={loading} className="btn-primary">
            {loading ? '…' : 'Load'}
          </button>
        </div>
      </div>

      <div className="mb-3 flex flex-wrap gap-1">
        {QUICK_TICKERS.map((t) => (
          <button
            key={t}
            type="button"
            onClick={() => {
              onTickerInputChange(t);
              onAnalyze(t);
            }}
            className={`rounded border px-1.5 py-0.5 font-mono text-[10px] transition-colors ${
              data?.ticker === t
                ? 'border-blue-500/60 bg-blue-500/20 text-blue-200'
                : 'border-[#1e293b] bg-[#060911] text-slate-400 hover:border-slate-600 hover:text-slate-100'
            }`}
          >
            {t}
          </button>
        ))}
      </div>

      {error && (
        <div className="mb-2 rounded border border-rose-500/40 bg-rose-500/10 p-2 font-mono text-[11px] text-rose-300">
          {error}
        </div>
      )}

      {!data ? (
        <div className="flex flex-1 items-center justify-center font-mono text-xs text-slate-500">
          {loading ? 'Fetching quote, technicals & drift…' : 'Enter a ticker to run teardown.'}
        </div>
      ) : (
        <div className="flex flex-1 flex-col gap-2.5">
          {/* Header Row */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <span className="font-mono text-lg font-bold text-white">{data.ticker}</span>
              {q?.company_name && (
                <span className="ml-2 text-xs text-slate-400">{q.company_name}</span>
              )}
            </div>
            <div className="flex items-center gap-1.5 font-mono text-[10px]">
              {div && (
                <span
                  className={`rounded border px-1.5 py-0.5 font-bold uppercase ${
                    div.classification === 'unpriced_anomaly'
                      ? 'border-amber-500/40 bg-amber-500/15 text-amber-300'
                      : div.classification === 'priced_in_absorption'
                        ? 'border-blue-500/40 bg-blue-500/15 text-blue-300'
                        : 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300'
                  }`}
                >
                  {div.classification.replace(/_/g, ' ')}
                </span>
              )}
              <span className="rounded border border-slate-700 bg-slate-800/70 px-1.5 py-0.5 text-slate-300">
                {data.data_source}
              </span>
            </div>
          </div>

          {q?.error && (
            <div className="rounded border border-amber-500/35 bg-amber-500/10 px-2.5 py-1.5 font-mono text-[10px] text-amber-200">
              {q.error}
            </div>
          )}

          {typeof q?.resolved_from === 'string' && (
            <div className="flex flex-wrap items-center gap-1.5 rounded border border-blue-500/30 bg-blue-500/10 px-2.5 py-1.5 font-mono text-[10px] text-blue-200">
              <span>
                Auto-resolved <strong>{q.resolved_from}</strong> →{' '}
                <strong>{String(q.ticker)}</strong>
              </span>
              {Array.isArray(q.suggested_tickers) &&
                (q.suggested_tickers as Array<{ symbol: string; name: string }>).length > 1 && (
                  <div className="flex flex-wrap gap-1">
                    {(q.suggested_tickers as Array<{ symbol: string; name: string }>).map((s) => (
                      <button
                        key={s.symbol}
                        type="button"
                        onClick={() => {
                          onTickerInputChange(s.symbol);
                          onAnalyze(s.symbol);
                        }}
                        title={s.name}
                        className={`rounded border px-1.5 py-0.5 text-[9px] transition-colors ${
                          q.ticker === s.symbol
                            ? 'border-blue-400 bg-blue-500/25 text-white'
                            : 'border-blue-500/30 bg-[#060911] text-blue-300 hover:border-blue-400'
                        }`}
                      >
                        {s.symbol}
                      </button>
                    ))}
                  </div>
                )}
            </div>
          )}

          {/* Numeric KPI Grid */}
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            <div className="rounded border border-[#1e293b] bg-[#060911] p-2">
              <div className="font-mono text-[9px] uppercase text-slate-500">Price</div>
              <div className="font-mono text-sm font-bold text-slate-100 tabular-nums">
                {typeof q?.price === 'number' ? formatPrice(q.price, q.currency) : 'N/A'}
              </div>
            </div>
            <div className="rounded border border-[#1e293b] bg-[#060911] p-2">
              <div className="font-mono text-[9px] uppercase text-slate-500">Daily Move</div>
              <div
                className={`inline-flex items-center gap-1 font-mono text-sm font-bold tabular-nums ${
                  pct === null ? 'text-slate-400' : pct >= 0 ? 'text-emerald-400' : 'text-rose-400'
                }`}
              >
                {pct !== null &&
                  (pct >= 0 ? (
                    <TrendingUp className="h-3.5 w-3.5" />
                  ) : (
                    <TrendingDown className="h-3.5 w-3.5" />
                  ))}
                {pct !== null ? `${pct >= 0 ? '+' : ''}${pct.toFixed(2)}%` : 'N/A'}
              </div>
            </div>
            <div className="rounded border border-[#1e293b] bg-[#060911] p-2">
              <div className="font-mono text-[9px] uppercase text-slate-500">Vol vs 20d Avg</div>
              <div className="font-mono text-sm font-bold text-slate-100 tabular-nums">
                {volRatio !== null ? `${volRatio.toFixed(2)}x` : 'N/A'}
              </div>
            </div>
            <div className="rounded border border-[#1e293b] bg-[#060911] p-2">
              <div className="font-mono text-[9px] uppercase text-slate-500">Hedging Δ</div>
              <div
                className={`font-mono text-sm font-bold tabular-nums ${
                  (drift?.hedging_delta ?? 0) > 0.25 ? 'text-amber-400' : 'text-emerald-400'
                }`}
              >
                {drift ? `${drift.hedging_delta >= 0 ? '+' : ''}${drift.hedging_delta.toFixed(2)}` : '0.00'}
              </div>
            </div>
          </div>

          {/* Technicals strip */}
          <div className="flex flex-wrap gap-x-4 gap-y-1 rounded border border-[#1e293b] bg-[#060911] px-2.5 py-1.5 font-mono text-[10px] text-slate-400 tabular-nums">
            <span>
              RSI-14: <strong className="text-slate-200">{tech?.rsi_14 ?? 'N/A'}</strong>
            </span>
            <span>
              MA20: <strong className="text-slate-200">{tech?.ma20 ?? 'N/A'}</strong>
            </span>
            <span>
              MA50: <strong className="text-slate-200">{tech?.ma50 ?? 'N/A'}</strong>
            </span>
            <span>
              MA200: <strong className="text-slate-200">{tech?.ma200 ?? 'N/A'}</strong>
            </span>
            <span>
              VOL Z: <strong className="text-slate-200">{tech?.volume_zscore ?? 'N/A'}</strong>
            </span>
          </div>

          {/* 3-part plain-English explanation */}
          {rc && (
            <div className="rounded border border-[#1e293b] bg-[#11192c]/60 p-2.5 text-[11px] leading-relaxed text-slate-300">
              <div className="mb-1 flex items-center justify-between font-mono text-[10px] text-blue-300">
                <span>3-PART REALITY CHECK</span>
                <span className="tabular-nums">SIGNAL: {rc.signal_vs_noise_score}/100</span>
              </div>
              <p>{rc.plain_english_explanation}</p>
            </div>
          )}

          {div?.auto_queued_approval_id && (
            <div className="rounded border border-amber-500/40 bg-amber-500/10 px-2.5 py-1.5 font-mono text-[10px] text-amber-300">
              ⚠ High-severity divergence auto-queued HITL alert:{' '}
              <strong className="text-amber-200">{div.auto_queued_approval_id}</strong>
            </div>
          )}

          {/* Raw Payload / Trace Inspector */}
          <div className="mt-auto border-t border-[#1e293b] pt-2">
            <button
              type="button"
              onClick={() => setShowRaw(!showRaw)}
              className="flex w-full items-center justify-between font-mono text-[10px] text-slate-400 hover:text-slate-200"
            >
              <span className="inline-flex items-center gap-1.5">
                <Code2 className="h-3.5 w-3.5" />
                Raw Payload / Trace Inspector
                <span className="text-slate-600">
                  ({traceId || data.trace_id || 'no-trace'} · {latencyMs} ms)
                </span>
              </span>
              {showRaw ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
            </button>
            {showRaw && (
              <pre className="mt-2 max-h-48 overflow-auto rounded border border-[#1e293b] bg-[#060911] p-2 font-mono text-[10px] text-slate-300">
                {JSON.stringify(data, null, 2)}
              </pre>
            )}
          </div>
        </div>
      )}
    </section>
  );
};
