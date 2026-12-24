import React from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Activity, AlertTriangle, TrendingDown, TrendingUp, Volume2 } from 'lucide-react';
import type { ChartAnalysisResponse, ChartCandle, ChartDiagnosis, ChartRange } from '../types/api';

interface LiveChartAnalysisProps {
  data: ChartAnalysisResponse | null;
  range: ChartRange;
  onRangeChange: (r: ChartRange) => void;
  loading: boolean;
  error: string | null;
}

const RANGES: Array<{ key: ChartRange; label: string }> = [
  { key: '1mo', label: '1M' },
  { key: '3mo', label: '3M' },
  { key: '6mo', label: '6M' },
  { key: '1y', label: '1Y' },
];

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

const DIAGNOSIS_META: Record<ChartDiagnosis, { label: string; cls: string }> = {
  news_confirmed: {
    label: 'News Confirmed',
    cls: 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300',
  },
  divergence_anomaly: {
    label: 'Divergence',
    cls: 'border-rose-500/40 bg-rose-500/10 text-rose-300',
  },
  silent_volume_spike: {
    label: 'Silent Spike',
    cls: 'border-amber-500/40 bg-amber-500/10 text-amber-300',
  },
  news_only: {
    label: 'Calm News',
    cls: 'border-blue-500/40 bg-blue-500/10 text-blue-300',
  },
};

function fmtVol(v: number): string {
  if (v >= 1_000_000_000) return `${(v / 1_000_000_000).toFixed(2)}B`;
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M`;
  if (v >= 1_000) return `${(v / 1_000).toFixed(0)}K`;
  return String(v);
}

interface CustomDotProps {
  cx?: number;
  cy?: number;
  payload?: ChartCandle;
}

const EventDot: React.FC<CustomDotProps> = ({ cx, cy, payload }) => {
  if (cx === undefined || cy === undefined || !payload) return null;
  if (!payload.news_direction && payload.volume_level !== 'spike') return null;

  let fill = '#f59e0b'; // amber default (hedged / silent spike)
  if (payload.news_direction === 'bullish') fill = '#10b981';
  else if (payload.news_direction === 'bearish') fill = '#ef4444';
  else if (payload.diagnosis === 'divergence_anomaly') fill = '#ec4899';

  const r = payload.volume_level === 'spike' ? 5.5 : 4;
  return <circle cx={cx} cy={cy} r={r} fill={fill} stroke="#060911" strokeWidth={1.5} />;
};

export const LiveChartAnalysis: React.FC<LiveChartAnalysisProps> = ({
  data,
  range,
  onRangeChange,
  loading,
  error,
}) => {
  const sym = data ? (CURRENCY_SYM[data.currency] ?? `${data.currency} `) : '$';

  return (
    <section className="panel-card space-y-3 p-3.5">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#1e293b] pb-2">
        <div className="flex flex-wrap items-center gap-2">
          <Activity className="h-4 w-4 text-blue-400" />
          <h2 className="text-xs font-bold uppercase tracking-wider text-slate-100">
            Live Chart Analysis (News &amp; Volume Detection)
          </h2>
          {data && (
            <span className="rounded border border-slate-700 bg-[#060911] px-1.5 py-0.5 font-mono text-[10px] font-bold text-blue-300">
              {data.ticker}
            </span>
          )}
          {data?.period_return_pct !== null && data?.period_return_pct !== undefined && (
            <span
              className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 font-mono text-[10px] font-bold tabular-nums ${
                data.period_return_pct >= 0
                  ? 'bg-emerald-500/15 text-emerald-300'
                  : 'bg-rose-500/15 text-rose-300'
              }`}
            >
              {data.period_return_pct >= 0 ? (
                <TrendingUp className="h-3 w-3" />
              ) : (
                <TrendingDown className="h-3 w-3" />
              )}
              {data.period_return_pct >= 0 ? '+' : ''}
              {data.period_return_pct.toFixed(2)}% ({range.toUpperCase()})
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {data && (
            <div className="hidden items-center gap-2 font-mono text-[10px] text-slate-400 sm:flex">
              <span className="inline-flex items-center gap-1">
                <span className="h-2 w-2 rounded-full bg-emerald-500" /> Bullish News
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="h-2 w-2 rounded-full bg-rose-500" /> Bearish News
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="h-2 w-2 rounded-full bg-amber-400" /> Volume Spike
              </span>
            </div>
          )}
          <div className="flex overflow-hidden rounded border border-[#1e293b] bg-[#060911] font-mono text-[10px]">
            {RANGES.map((r) => (
              <button
                key={r.key}
                type="button"
                onClick={() => onRangeChange(r.key)}
                className={`px-2.5 py-1 font-semibold transition-colors ${
                  range === r.key ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                }`}
              >
                {r.label}
              </button>
            ))}
          </div>
        </div>
      </div>

      {error && (
        <div className="rounded border border-rose-500/40 bg-rose-500/10 p-2 font-mono text-[11px] text-rose-300">
          {error}
        </div>
      )}

      {!data || data.candles.length === 0 ? (
        <div className="py-10 text-center font-mono text-xs text-slate-500">
          {loading
            ? 'Loading live price, trend averages & volume spikes…'
            : data?.verdict_summary || 'Select a stock to view live chart analysis.'}
        </div>
      ) : (
        <>
          {/* Automated Verdict Banner */}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-[#1e293b] bg-[#11192c]/60 px-3 py-2 text-xs">
            <span className="text-slate-200">{data.verdict_summary}</span>
            <div className="flex shrink-0 items-center gap-2 font-mono text-[10px] tabular-nums">
              <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-amber-300">
                {data.spike_days_count} Spike{data.spike_days_count === 1 ? '' : 's'}
              </span>
              <span className="rounded bg-slate-800 px-1.5 py-0.5 text-slate-300">
                {data.elevated_days_count} Elevated
              </span>
              <span className="rounded bg-blue-500/15 px-1.5 py-0.5 text-blue-300">
                {data.news_events_count} News Pin{data.news_events_count === 1 ? '' : 's'}
              </span>
            </div>
          </div>

          {/* Synchronized Price + MA20/MA50 Chart */}
          <div className="rounded border border-[#1e293b] bg-[#060911] p-2">
            <div className="mb-1 flex items-center justify-between px-2 font-mono text-[10px] text-slate-400">
              <span>
                PRICE &amp; MOVING AVERAGES{' '}
                <span className="text-blue-400">● MA20</span>{' '}
                <span className="text-purple-400">● MA50</span>
              </span>
              <span className="tabular-nums text-slate-200">
                Latest: {data.latest_close !== null && data.latest_close !== undefined ? `${sym}${data.latest_close.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}` : 'N/A'}
              </span>
            </div>
            <div className="h-[230px] w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={data.candles} syncId="liveStockChart" margin={{ top: 10, right: 12, left: -8, bottom: 0 }}>
                  <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" />
                  <XAxis
                    dataKey="date"
                    stroke="#64748b"
                    tick={{ fontSize: 10, fill: '#94a3b8' }}
                    minTickGap={24}
                  />
                  <YAxis
                    domain={['auto', 'auto']}
                    stroke="#64748b"
                    tick={{ fontSize: 10, fill: '#94a3b8' }}
                    width={62}
                    tickFormatter={(v) => `${sym}${Math.round(Number(v))}`}
                  />
                  <Tooltip
                    content={({ active, payload }) => {
                      if (!active || !payload?.length) return null;
                      const pt = payload[0].payload as ChartCandle;
                      const diag = pt.diagnosis ? DIAGNOSIS_META[pt.diagnosis] : null;
                      return (
                        <div className="max-w-[280px] rounded border border-[#334155] bg-[#060911] p-2.5 text-[11px] shadow-xl">
                          <div className="flex items-center justify-between gap-2 font-mono">
                            <strong className="text-slate-100">{pt.date}</strong>
                            <span
                              className={
                                pt.daily_return_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'
                              }
                            >
                              {pt.daily_return_pct >= 0 ? '+' : ''}
                              {pt.daily_return_pct.toFixed(2)}%
                            </span>
                          </div>
                          <div className="mt-1 font-mono text-[10px] text-slate-300 tabular-nums">
                            Close: <strong>{sym}{pt.close.toFixed(2)}</strong>
                            {pt.ma20 ? ` · MA20: ${sym}${pt.ma20.toFixed(2)}` : ''}
                            {pt.ma50 ? ` · MA50: ${sym}${pt.ma50.toFixed(2)}` : ''}
                          </div>
                          <div className="mt-0.5 font-mono text-[10px] text-slate-400 tabular-nums">
                            Vol: {fmtVol(pt.volume)} ({pt.volume_ratio.toFixed(2)}x avg ·{' '}
                            <span className="uppercase">{pt.volume_level}</span>)
                          </div>
                          {diag && (
                            <div className="mt-1.5">
                              <span
                                className={`inline-block rounded border px-1.5 py-0.5 font-mono text-[9px] font-bold uppercase ${diag.cls}`}
                              >
                                {diag.label}
                              </span>
                            </div>
                          )}
                          {pt.news_headline && (
                            <div className="mt-1.5 border-t border-[#1e293b] pt-1 text-[10px] text-slate-200">
                              <strong className="text-blue-300">[{pt.news_direction?.toUpperCase()}]</strong>{' '}
                              {pt.news_headline}
                              {pt.news_publisher && (
                                <span className="block font-mono text-[9px] text-slate-500">
                                  Source: {pt.news_publisher}
                                </span>
                              )}
                            </div>
                          )}
                        </div>
                      );
                    }}
                  />
                  <Line
                    type="monotone"
                    dataKey="close"
                    stroke="#e2e8f0"
                    strokeWidth={2}
                    dot={<EventDot />}
                    activeDot={{ r: 5, fill: '#3b82f6', stroke: '#fff', strokeWidth: 1 }}
                  />
                  <Line
                    type="monotone"
                    dataKey="ma20"
                    stroke="#3b82f6"
                    strokeWidth={1.3}
                    strokeDasharray="4 3"
                    dot={false}
                    connectNulls
                  />
                  <Line
                    type="monotone"
                    dataKey="ma50"
                    stroke="#a855f7"
                    strokeWidth={1.3}
                    strokeDasharray="4 3"
                    dot={false}
                    connectNulls
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>

            {/* Synchronized Volume Spike Bar Chart */}
            <div className="mt-2 flex items-center justify-between px-2 font-mono text-[10px] text-slate-400">
              <span className="inline-flex items-center gap-1">
                <Volume2 className="h-3 w-3 text-amber-400" />
                VOLUME &amp; SPIKE DETECTION (≥1.4x Elevated · ≥2.0x Spike)
              </span>
            </div>
            <div className="h-[105px] w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={data.candles} syncId="liveStockChart" margin={{ top: 4, right: 12, left: -8, bottom: 0 }}>
                  <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" vertical={false} />
                  <XAxis dataKey="date" hide />
                  <YAxis
                    stroke="#64748b"
                    tick={{ fontSize: 9, fill: '#64748b' }}
                    width={62}
                    tickFormatter={(v) => fmtVol(Number(v))}
                  />
                  <Tooltip
                    formatter={(val: number) => [fmtVol(val), 'Volume']}
                    labelStyle={{ color: '#94a3b8', fontSize: 10 }}
                    contentStyle={{
                      backgroundColor: '#060911',
                      borderColor: '#334155',
                      fontSize: 10,
                    }}
                  />
                  <Bar dataKey="volume" radius={[2, 2, 0, 0]}>
                    {data.candles.map((c, idx) => {
                      let fill = '#334155'; // normal muted slate
                      if (c.volume_level === 'spike') {
                        fill = c.daily_return_pct >= 0 ? '#10b981' : '#ef4444';
                      } else if (c.volume_level === 'elevated') {
                        fill = '#f59e0b';
                      }
                      return <Cell key={`vol-${idx}`} fill={fill} fillOpacity={0.9} />;
                    })}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* Key Detected News & Volume Events Strip */}
          {data.key_events.length > 0 && (
            <div className="grid grid-cols-1 gap-2 md:grid-cols-2 xl:grid-cols-3">
              {data.key_events.slice(0, 3).map((ev, idx) => {
                const meta = DIAGNOSIS_META[ev.diagnosis];
                return (
                  <div
                    key={`${ev.date}-${idx}`}
                    className="rounded border border-[#1e293b] bg-[#060911] p-2.5 text-[11px]"
                  >
                    <div className="flex items-center justify-between gap-2 font-mono text-[10px]">
                      <span className="font-bold text-slate-200">{ev.date}</span>
                      <span className={`rounded border px-1.5 py-0.5 text-[9px] font-bold uppercase ${meta.cls}`}>
                        {meta.label}
                      </span>
                    </div>
                    <div className="mt-1 flex items-center gap-2 font-mono text-[10px] tabular-nums">
                      <span
                        className={
                          ev.day_return_pct >= 0 ? 'text-emerald-400 font-semibold' : 'text-rose-400 font-semibold'
                        }
                      >
                        {ev.day_return_pct >= 0 ? '+' : ''}
                        {ev.day_return_pct.toFixed(2)}%
                      </span>
                      <span className="text-slate-400">{ev.volume_ratio.toFixed(2)}x avg vol</span>
                      {ev.diagnosis === 'divergence_anomaly' && (
                        <AlertTriangle className="h-3 w-3 text-rose-400" />
                      )}
                    </div>
                    <div className="mt-1 text-[10px] text-slate-300">
                      {ev.news_headline ? ev.news_headline : ev.note}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </>
      )}
    </section>
  );
};
