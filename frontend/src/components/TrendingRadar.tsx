import React, { useMemo, useState } from 'react';
import {
  ArrowUpDown,
  ExternalLink,
  LayoutGrid,
  Radar,
  ShieldAlert,
  ShieldCheck,
  Table2,
} from 'lucide-react';
import type { ImpactVerdict, RealityAnalysisResult } from '../types/api';

interface TrendingRadarProps {
  items: RealityAnalysisResult[];
  loading: boolean;
  topic: string;
  onTopicChange: (t: string) => void;
  onScan: () => void;
  onSelectTicker: (ticker: string) => void;
}

type SortKey = 'score' | 'verdict' | 'ticker';

const VERDICT_BADGE: Record<ImpactVerdict, string> = {
  STRUCTURAL_CATALYST: 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300',
  UNPRICED_ANOMALY: 'border-amber-500/40 bg-amber-500/10 text-amber-300',
  SHORT_TERM_SWING: 'border-blue-500/40 bg-blue-500/10 text-blue-300',
  NOISE_OR_HYPE: 'border-rose-500/40 bg-rose-500/10 text-rose-300',
};

const VERDICT_BAR: Record<ImpactVerdict, string> = {
  STRUCTURAL_CATALYST: 'bg-emerald-500',
  UNPRICED_ANOMALY: 'bg-amber-500',
  SHORT_TERM_SWING: 'bg-blue-500',
  NOISE_OR_HYPE: 'bg-rose-500',
};

const VERDICT_ORDER: Record<ImpactVerdict, number> = {
  STRUCTURAL_CATALYST: 4,
  UNPRICED_ANOMALY: 3,
  SHORT_TERM_SWING: 2,
  NOISE_OR_HYPE: 1,
};

export const TrendingRadar: React.FC<TrendingRadarProps> = ({
  items,
  loading,
  topic,
  onTopicChange,
  onScan,
  onSelectTicker,
}) => {
  const [viewMode, setViewMode] = useState<'table' | 'cards'>('table');
  const [sortKey, setSortKey] = useState<SortKey>('score');
  const [sortDesc, setSortDesc] = useState(true);

  const toggleSort = (key: SortKey) => {
    if (sortKey === key) setSortDesc(!sortDesc);
    else {
      setSortKey(key);
      setSortDesc(key !== 'ticker');
    }
  };

  const sorted = useMemo(() => {
    const copy = [...items];
    copy.sort((a, b) => {
      let cmp = 0;
      if (sortKey === 'score') cmp = a.signal_vs_noise_score - b.signal_vs_noise_score;
      else if (sortKey === 'verdict')
        cmp = VERDICT_ORDER[a.impact_verdict] - VERDICT_ORDER[b.impact_verdict];
      else cmp = a.ticker.localeCompare(b.ticker);
      return sortDesc ? -cmp : cmp;
    });
    return copy;
  }, [items, sortKey, sortDesc]);

  return (
    <section className="panel-card p-3.5">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-[#1e293b] pb-2">
        <div className="flex items-center gap-2">
          <Radar className="h-4 w-4 text-emerald-400" />
          <h2 className="text-xs font-bold uppercase tracking-wider text-slate-100">
            3-Gate Hype vs. Reality Radar
          </h2>
          <span className="font-mono text-[10px] text-slate-500">GET /trending</span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <input
            value={topic}
            onChange={(e) => onTopicChange(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && onScan()}
            placeholder="markets, NVDA, India..."
            className="terminal-input w-40 font-mono"
          />
          <button type="button" onClick={onScan} disabled={loading} className="btn-primary">
            {loading ? 'Scanning…' : 'Scan'}
          </button>
          <div className="flex overflow-hidden rounded border border-[#1e293b] bg-[#060911]">
            <button
              type="button"
              onClick={() => setViewMode('table')}
              className={`px-2 py-1 text-xs ${
                viewMode === 'table' ? 'bg-slate-800 text-white' : 'text-slate-400 hover:text-white'
              }`}
              title="Dense Terminal Table"
            >
              <Table2 className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              onClick={() => setViewMode('cards')}
              className={`px-2 py-1 text-xs ${
                viewMode === 'cards' ? 'bg-slate-800 text-white' : 'text-slate-400 hover:text-white'
              }`}
              title="Card View"
            >
              <LayoutGrid className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      </div>

      {sorted.length === 0 ? (
        <div className="py-8 text-center font-mono text-xs text-slate-500">
          {loading ? 'Running 3-gate verification…' : 'No items returned.'}
        </div>
      ) : viewMode === 'table' ? (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[820px] border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-[#1e293b] font-mono text-[10px] uppercase tracking-wider text-slate-400">
                <th className="py-2 pr-3">
                  <button
                    type="button"
                    onClick={() => toggleSort('ticker')}
                    className="inline-flex items-center gap-1 hover:text-white"
                  >
                    Ticker <ArrowUpDown className="h-2.5 w-2.5" />
                  </button>
                </th>
                <th className="py-2 pr-3">
                  <button
                    type="button"
                    onClick={() => toggleSort('verdict')}
                    className="inline-flex items-center gap-1 hover:text-white"
                  >
                    Verdict <ArrowUpDown className="h-2.5 w-2.5" />
                  </button>
                </th>
                <th className="py-2 pr-3">
                  <button
                    type="button"
                    onClick={() => toggleSort('score')}
                    className="inline-flex items-center gap-1 hover:text-white"
                  >
                    Signal/Noise <ArrowUpDown className="h-2.5 w-2.5" />
                  </button>
                </th>
                <th className="py-2 pr-3">Src Gate</th>
                <th className="py-2 pr-3">Tape Reaction</th>
                <th className="py-2">Headline &amp; Citations</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1e293b]/60">
              {sorted.map((item, idx) => (
                <tr
                  key={`${item.ticker}-${idx}`}
                  className="align-top transition-colors hover:bg-[#11192c]/70"
                >
                  <td className="py-2.5 pr-3">
                    <button
                      type="button"
                      onClick={() => item.ticker !== 'MKT' && onSelectTicker(item.ticker)}
                      className="rounded border border-slate-700 bg-[#060911] px-1.5 py-0.5 font-mono text-[11px] font-bold text-slate-100 hover:border-blue-500 hover:text-blue-300"
                    >
                      {item.ticker}
                    </button>
                  </td>
                  <td className="py-2.5 pr-3">
                    <span
                      className={`inline-block whitespace-nowrap rounded border px-1.5 py-0.5 font-mono text-[10px] font-semibold ${
                        VERDICT_BADGE[item.impact_verdict]
                      }`}
                    >
                      {item.impact_verdict}
                    </span>
                  </td>
                  <td className="py-2.5 pr-3 font-mono tabular-nums">
                    <div className="flex items-center gap-2">
                      <span className="w-7 text-right text-[11px] font-bold text-slate-100">
                        {item.signal_vs_noise_score}
                      </span>
                      <div className="h-1.5 w-20 overflow-hidden rounded-full bg-slate-800">
                        <div
                          className={`h-full ${VERDICT_BAR[item.impact_verdict]}`}
                          style={{ width: `${item.signal_vs_noise_score}%` }}
                        />
                      </div>
                    </div>
                  </td>
                  <td className="py-2.5 pr-3">
                    {item.primary_source_verified ? (
                      <span className="inline-flex items-center gap-1 whitespace-nowrap font-mono text-[10px] text-emerald-400">
                        <ShieldCheck className="h-3.5 w-3.5" /> VERIFIED
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 whitespace-nowrap font-mono text-[10px] text-slate-500">
                        <ShieldAlert className="h-3.5 w-3.5" /> UNVERIF
                      </span>
                    )}
                  </td>
                  <td className="py-2.5 pr-3 font-mono text-[11px] tabular-nums whitespace-nowrap">
                    {item.daily_change_pct !== null && item.daily_change_pct !== undefined ? (
                      <span
                        className={
                          item.daily_change_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'
                        }
                      >
                        {item.daily_change_pct >= 0 ? '+' : ''}
                        {item.daily_change_pct.toFixed(2)}%
                      </span>
                    ) : (
                      <span className="text-slate-500">N/A</span>
                    )}
                    {item.volume_ratio !== null && item.volume_ratio !== undefined && (
                      <span className="ml-1.5 text-[10px] text-slate-400">
                        {item.volume_ratio.toFixed(2)}x
                      </span>
                    )}
                  </td>
                  <td className="py-2.5">
                    <div className="font-medium text-slate-200">{item.headline}</div>
                    <div className="mt-1 flex flex-wrap gap-1">
                      {item.citations.slice(0, 3).map((cit, cIdx) => {
                        const url = item.supporting_urls[cIdx];
                        return url ? (
                          <a
                            key={cIdx}
                            href={url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 rounded border border-blue-500/25 bg-blue-500/10 px-1.5 py-0.5 font-mono text-[9px] text-blue-300 hover:bg-blue-500/20"
                          >
                            {cit} <ExternalLink className="h-2.5 w-2.5" />
                          </a>
                        ) : (
                          <span
                            key={cIdx}
                            className="rounded border border-slate-700 bg-slate-800/70 px-1.5 py-0.5 font-mono text-[9px] text-slate-300"
                          >
                            {cit}
                          </span>
                        );
                      })}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2 xl:grid-cols-4">
          {sorted.map((item, idx) => (
            <article
              key={`${item.ticker}-card-${idx}`}
              className="flex flex-col gap-2 rounded border border-[#1e293b] bg-[#060911] p-3 transition-colors hover:border-slate-600"
            >
              <div className="flex items-center justify-between gap-2">
                <span
                  className={`rounded border px-1.5 py-0.5 font-mono text-[9px] font-bold ${
                    VERDICT_BADGE[item.impact_verdict]
                  }`}
                >
                  {item.impact_verdict}
                </span>
                <button
                  type="button"
                  onClick={() => item.ticker !== 'MKT' && onSelectTicker(item.ticker)}
                  className="font-mono text-xs font-bold text-slate-100 hover:text-blue-400"
                >
                  {item.ticker}
                </button>
              </div>
              <div className="line-clamp-2 text-xs font-medium text-slate-200">{item.headline}</div>
              <div className="mt-auto space-y-1.5 pt-1">
                <div className="flex justify-between font-mono text-[10px] text-slate-400 tabular-nums">
                  <span>Signal/Noise</span>
                  <span className="font-bold text-slate-100">{item.signal_vs_noise_score}/100</span>
                </div>
                <div className="h-1.5 overflow-hidden rounded-full bg-slate-800">
                  <div
                    className={`h-full ${VERDICT_BAR[item.impact_verdict]}`}
                    style={{ width: `${item.signal_vs_noise_score}%` }}
                  />
                </div>
                <div className="flex items-center justify-between font-mono text-[10px]">
                  {item.primary_source_verified ? (
                    <span className="inline-flex items-center gap-1 text-emerald-400">
                      <ShieldCheck className="h-3 w-3" /> Verified
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 text-slate-500">
                      <ShieldAlert className="h-3 w-3" /> Unverified
                    </span>
                  )}
                  <span className="tabular-nums text-slate-300">
                    {item.daily_change_pct !== null && item.daily_change_pct !== undefined
                      ? `${item.daily_change_pct >= 0 ? '+' : ''}${item.daily_change_pct.toFixed(2)}%`
                      : 'N/A'}{' '}
                    {item.volume_ratio ? `· ${item.volume_ratio.toFixed(2)}x` : ''}
                  </span>
                </div>
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  );
};
