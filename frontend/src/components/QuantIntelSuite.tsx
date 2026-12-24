import React, { useState } from 'react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { BarChart3, CalendarClock, History, TrendingDown, TrendingUp, Users } from 'lucide-react';
import type { QuantIntelResponse } from '../types/api';

interface QuantIntelSuiteProps {
  data: QuantIntelResponse | null;
  loading: boolean;
  error: string | null;
  onSelectTicker: (ticker: string) => void;
}

const CURRENCY_SYM: Record<string, string> = {
  USD: '$',
  INR: '₹',
  EUR: '€',
  GBP: '£',
  JPY: '¥',
  CNY: '¥',
  HKD: 'HK$',
  CAD: 'C$',
  AUD: 'A$',
};

function fmtSigned(val: number | null | undefined, suffix = '%'): string {
  if (val === null || val === undefined) return 'N/A';
  return `${val >= 0 ? '+' : ''}${val.toFixed(2)}${suffix}`;
}

export const QuantIntelSuite: React.FC<QuantIntelSuiteProps> = ({
  data,
  loading,
  error,
  onSelectTicker,
}) => {
  const [tab, setTab] = useState<'peers' | 'backtest' | 'tone'>('peers');

  const tone = data?.tone_history;
  const bt = data?.backtest;
  const peers = data?.peers;

  return (
    <section className="panel-card p-3.5">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-[#1e293b] pb-2">
        <div className="flex flex-wrap items-center gap-2">
          <BarChart3 className="h-4 w-4 text-emerald-400" />
          <h2 className="text-xs font-bold uppercase tracking-wider text-slate-100">
            Deeper Market Intelligence
          </h2>
          {data && (
            <span className="rounded border border-slate-700 bg-[#060911] px-1.5 py-0.5 font-mono text-[10px] font-bold text-blue-300">
              {data.ticker}
            </span>
          )}
          {bt?.next_earnings_date && (
            <span className="inline-flex items-center gap-1 rounded border border-amber-500/30 bg-amber-500/10 px-1.5 py-0.5 font-mono text-[10px] text-amber-200">
              <CalendarClock className="h-3 w-3" />
              Next Earnings: {bt.next_earnings_date}
            </span>
          )}
        </div>

        <div className="flex flex-wrap overflow-hidden rounded border border-[#1e293b] bg-[#060911] text-[11px] font-medium">
          <button
            type="button"
            onClick={() => setTab('peers')}
            className={`inline-flex items-center gap-1 px-2.5 py-1 transition-colors ${
              tab === 'peers' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
            }`}
          >
            <Users className="h-3 w-3" /> Competitor Check
          </button>
          <button
            type="button"
            onClick={() => setTab('backtest')}
            className={`inline-flex items-center gap-1 px-2.5 py-1 transition-colors ${
              tab === 'backtest' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
            }`}
          >
            <History className="h-3 w-3" /> Past Shock Moves
          </button>
          <button
            type="button"
            onClick={() => setTab('tone')}
            className={`inline-flex items-center gap-1 px-2.5 py-1 transition-colors ${
              tab === 'tone' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
            }`}
          >
            <TrendingUp className="h-3 w-3" /> Confidence Trend
          </button>
        </div>
      </div>

      {error && (
        <div className="mb-2 rounded border border-rose-500/40 bg-rose-500/10 p-2 font-mono text-[11px] text-rose-300">
          {error}
        </div>
      )}

      {!data ? (
        <div className="py-8 text-center font-mono text-xs text-slate-500">
          {loading ? 'Loading peers, backtest & confidence timeline…' : 'Select a stock to compare.'}
        </div>
      ) : tab === 'peers' && peers ? (
        <div className="space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-300">
            <span>
              <strong className="text-slate-100">{peers.sector}</strong> — {peers.summary}
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-[#1e293b] font-mono text-[10px] uppercase tracking-wider text-slate-400">
                  <th className="py-2 pr-3">Stock</th>
                  <th className="py-2 pr-3">Price</th>
                  <th className="py-2 pr-3">Today</th>
                  <th className="py-2 pr-3">Vol vs 20d</th>
                  <th className="py-2 pr-3">RSI-14</th>
                  <th className="py-2 pr-3">News Tone</th>
                  <th className="py-2">Tone Shift</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1e293b]/60 font-mono tabular-nums">
                {peers.peers.map((p) => {
                  const sym = CURRENCY_SYM[p.currency] ?? `${p.currency} `;
                  return (
                    <tr
                      key={p.ticker}
                      onClick={() => onSelectTicker(p.ticker)}
                      className={`cursor-pointer transition-colors hover:bg-[#11192c] ${
                        p.is_target ? 'bg-blue-500/10' : ''
                      }`}
                    >
                      <td className="py-2 pr-3">
                        <span className="font-bold text-slate-100">{p.ticker}</span>
                        {p.is_target && (
                          <span className="ml-1.5 rounded bg-blue-500/20 px-1 py-0.5 text-[9px] text-blue-300">
                            ACTIVE
                          </span>
                        )}
                      </td>
                      <td className="py-2 pr-3 text-slate-200">
                        {p.price !== null && p.price !== undefined
                          ? `${sym}${p.price.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
                          : 'N/A'}
                      </td>
                      <td
                        className={`py-2 pr-3 font-semibold ${
                          p.daily_change_pct === null || p.daily_change_pct === undefined
                            ? 'text-slate-500'
                            : p.daily_change_pct >= 0
                              ? 'text-emerald-400'
                              : 'text-rose-400'
                        }`}
                      >
                        {fmtSigned(p.daily_change_pct)}
                      </td>
                      <td className="py-2 pr-3 text-slate-300">
                        {p.volume_ratio !== null && p.volume_ratio !== undefined
                          ? `${p.volume_ratio.toFixed(2)}x`
                          : 'N/A'}
                      </td>
                      <td className="py-2 pr-3 text-slate-300">
                        {p.rsi_14 !== null && p.rsi_14 !== undefined ? p.rsi_14.toFixed(1) : 'N/A'}
                      </td>
                      <td className="py-2 pr-3">
                        <span
                          className={`rounded px-1.5 py-0.5 text-[10px] uppercase ${
                            p.dominant_direction === 'bullish'
                              ? 'bg-emerald-500/15 text-emerald-300'
                              : p.dominant_direction === 'bearish'
                                ? 'bg-rose-500/15 text-rose-300'
                                : 'bg-slate-800 text-slate-300'
                          }`}
                        >
                          {p.dominant_direction}
                        </span>
                      </td>
                      <td
                        className={`py-2 ${
                          p.hedging_delta > 0.25 ? 'text-amber-400' : 'text-emerald-400'
                        }`}
                      >
                        {fmtSigned(p.hedging_delta, '')}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="text-[10px] text-slate-500">
            Click any competitor row to load its full teardown above.
          </div>
        </div>
      ) : tab === 'backtest' && bt ? (
        <div className="space-y-3">
          <div className="text-xs text-slate-300">{bt.summary}</div>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            <div className="rounded border border-[#1e293b] bg-[#060911] p-2.5">
              <div className="font-mono text-[9px] uppercase text-slate-500">Avg +1 Day</div>
              <div
                className={`mt-0.5 font-mono text-base font-bold tabular-nums ${
                  (bt.avg_fwd_1d_pct ?? 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'
                }`}
              >
                {fmtSigned(bt.avg_fwd_1d_pct)}
              </div>
            </div>
            <div className="rounded border border-[#1e293b] bg-[#060911] p-2.5">
              <div className="font-mono text-[9px] uppercase text-slate-500">Avg +5 Days</div>
              <div
                className={`mt-0.5 font-mono text-base font-bold tabular-nums ${
                  (bt.avg_fwd_5d_pct ?? 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'
                }`}
              >
                {fmtSigned(bt.avg_fwd_5d_pct)}
              </div>
            </div>
            <div className="rounded border border-[#1e293b] bg-[#060911] p-2.5">
              <div className="font-mono text-[9px] uppercase text-slate-500">Avg +20 Days</div>
              <div
                className={`mt-0.5 font-mono text-base font-bold tabular-nums ${
                  (bt.avg_fwd_20d_pct ?? 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'
                }`}
              >
                {fmtSigned(bt.avg_fwd_20d_pct)}
              </div>
            </div>
            <div className="rounded border border-[#1e293b] bg-[#060911] p-2.5">
              <div className="font-mono text-[9px] uppercase text-slate-500">5-Day Win Rate</div>
              <div className="mt-0.5 font-mono text-base font-bold text-blue-400 tabular-nums">
                {bt.win_rate_5d_pct !== null && bt.win_rate_5d_pct !== undefined
                  ? `${bt.win_rate_5d_pct.toFixed(0)}%`
                  : 'N/A'}
              </div>
            </div>
          </div>

          {bt.recent_events.length > 0 && (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[540px] border-collapse text-left font-mono text-[11px] tabular-nums">
                <thead>
                  <tr className="border-b border-[#1e293b] text-[10px] uppercase text-slate-400">
                    <th className="py-1.5 pr-3">Shock Date</th>
                    <th className="py-1.5 pr-3">Day Move</th>
                    <th className="py-1.5 pr-3">Volume</th>
                    <th className="py-1.5 pr-3">+1d</th>
                    <th className="py-1.5 pr-3">+5d</th>
                    <th className="py-1.5">+20d</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#1e293b]/60">
                  {bt.recent_events.map((ev) => (
                    <tr key={ev.date}>
                      <td className="py-1.5 pr-3 text-slate-200">{ev.date}</td>
                      <td
                        className={`py-1.5 pr-3 font-semibold ${
                          ev.direction === 'up' ? 'text-emerald-400' : 'text-rose-400'
                        }`}
                      >
                        <span className="inline-flex items-center gap-1">
                          {ev.direction === 'up' ? (
                            <TrendingUp className="h-3 w-3" />
                          ) : (
                            <TrendingDown className="h-3 w-3" />
                          )}
                          {fmtSigned(ev.event_return_pct)}
                        </span>
                      </td>
                      <td className="py-1.5 pr-3 text-slate-300">{ev.volume_ratio.toFixed(2)}x</td>
                      <td
                        className={`py-1.5 pr-3 ${
                          (ev.fwd_1d_pct ?? 0) >= 0 ? 'text-emerald-300' : 'text-rose-300'
                        }`}
                      >
                        {fmtSigned(ev.fwd_1d_pct)}
                      </td>
                      <td
                        className={`py-1.5 pr-3 ${
                          (ev.fwd_5d_pct ?? 0) >= 0 ? 'text-emerald-300' : 'text-rose-300'
                        }`}
                      >
                        {fmtSigned(ev.fwd_5d_pct)}
                      </td>
                      <td
                        className={`py-1.5 ${
                          (ev.fwd_20d_pct ?? 0) >= 0 ? 'text-emerald-300' : 'text-rose-300'
                        }`}
                      >
                        {fmtSigned(ev.fwd_20d_pct)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ) : tone ? (
        <div className="space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="text-slate-300">
              Tracks how confident vs. cautious news &amp; management tone has been over time
              {tone.as_of_date ? ` (up to ${tone.as_of_date})` : ''}.
            </span>
            <span
              className={`rounded px-2 py-0.5 font-mono text-[10px] font-bold uppercase ${
                tone.trend_label === 'deteriorating'
                  ? 'bg-rose-500/15 text-rose-300'
                  : tone.trend_label === 'improving'
                    ? 'bg-emerald-500/15 text-emerald-300'
                    : 'bg-slate-800 text-slate-300'
              }`}
            >
              {tone.trend_label} ({tone.certainty_delta_pct >= 0 ? '+' : ''}
              {tone.certainty_delta_pct} pts)
            </span>
          </div>

          {tone.points.length === 0 ? (
            <div className="py-6 text-center font-mono text-xs text-slate-500">
              No saved tone history for {tone.ticker} yet. Scan it via Trending or Check a News Claim to start tracking.
            </div>
          ) : (
            <div className="h-[220px] w-full rounded border border-[#1e293b] bg-[#060911] p-2">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={tone.points} margin={{ top: 10, right: 16, left: -16, bottom: 0 }}>
                  <defs>
                    <linearGradient id="certaintyGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#10b981" stopOpacity={0.35} />
                      <stop offset="95%" stopColor="#10b981" stopOpacity={0.02} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" />
                  <XAxis
                    dataKey="event_date"
                    stroke="#64748b"
                    tick={{ fontSize: 10, fill: '#94a3b8' }}
                  />
                  <YAxis
                    domain={[0, 100]}
                    stroke="#64748b"
                    tick={{ fontSize: 10, fill: '#94a3b8' }}
                    unit="%"
                  />
                  <Tooltip
                    content={({ active, payload }) => {
                      if (!active || !payload?.length) return null;
                      const pt = payload[0].payload;
                      return (
                        <div className="max-w-[260px] rounded border border-[#334155] bg-[#060911] p-2 text-[11px] shadow-xl">
                          <div className="flex justify-between font-mono text-[10px]">
                            <strong className="text-slate-100">{pt.event_date}</strong>
                            <span className="text-emerald-400">Certainty {pt.certainty_pct}%</span>
                          </div>
                          <div className="mt-1 text-slate-300">{pt.summary}</div>
                          <div className="mt-1 font-mono text-[9px] text-slate-500">
                            {pt.publisher} · {pt.claim_type} · {pt.direction}
                          </div>
                        </div>
                      );
                    }}
                  />
                  <Area
                    type="monotone"
                    dataKey="certainty_pct"
                    stroke="#10b981"
                    strokeWidth={2}
                    dot={{ r: 4, fill: '#10b981', stroke: '#060911', strokeWidth: 1.5 }}
                    activeDot={{ r: 5.5, fill: '#34d399', stroke: '#060911', strokeWidth: 1.5 }}
                    fill="url(#certaintyGrad)"
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      ) : null}
    </section>
  );
};
