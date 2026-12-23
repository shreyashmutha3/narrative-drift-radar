import React, { useMemo } from 'react';
import {
  CartesianGrid,
  Cell,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from 'recharts';
import { Crosshair } from 'lucide-react';
import type { ImpactVerdict, RealityAnalysisResult, TickerAnalysisResponse } from '../types/api';

interface DivergenceQuadrantProps {
  trendingItems: RealityAnalysisResult[];
  tickerAnalysis: TickerAnalysisResponse | null;
  onSelectTicker: (ticker: string) => void;
}

interface QuadrantPoint {
  ticker: string;
  headline: string;
  signalScore: number; // X-axis 0..100
  reactionZ: number; // Y-axis clamped -4..+4
  verdict: ImpactVerdict;
  regime: string;
  size: number;
  dailyChangePct: number | null;
  volumeRatio: number | null;
}

const VERDICT_COLORS: Record<ImpactVerdict, string> = {
  STRUCTURAL_CATALYST: '#10b981',
  UNPRICED_ANOMALY: '#f59e0b',
  SHORT_TERM_SWING: '#3b82f6',
  NOISE_OR_HYPE: '#f43f5e',
};

function inferRegime(x: number, y: number, verdict: ImpactVerdict): string {
  if (verdict === 'UNPRICED_ANOMALY' || (x >= 55 && Math.abs(y) >= 1.5 && verdict !== 'STRUCTURAL_CATALYST')) {
    return 'Unpriced Anomaly';
  }
  if (x >= 55 && y >= 0.8) return 'Confirmed Move';
  if (x >= 55 && y < 0.8) return 'Priced-In Absorption';
  if (x < 55 && y >= 1.2) return 'Unpriced Anomaly';
  return 'Hype / Noise';
}

export const DivergenceQuadrant: React.FC<DivergenceQuadrantProps> = ({
  trendingItems,
  tickerAnalysis,
  onSelectTicker,
}) => {
  const points = useMemo<QuadrantPoint[]>(() => {
    const out: QuadrantPoint[] = trendingItems.map((item) => {
      const pct = item.daily_change_pct ?? 0;
      const vol = item.volume_ratio ?? 1.0;
      // Combine volume surge and magnitude of move into reaction z-score proxy
      const rawZ = (vol - 1.0) * 1.45 + Math.abs(pct) * 0.25;
      const z = Math.max(-0.8, Math.min(3.8, Math.round(rawZ * 100) / 100));
      return {
        ticker: item.ticker,
        headline: item.headline,
        signalScore: item.signal_vs_noise_score,
        reactionZ: z,
        verdict: item.impact_verdict,
        regime: inferRegime(item.signal_vs_noise_score, z, item.impact_verdict),
        size: Math.max(80, Math.min(260, Math.round(vol * 100))),
        dailyChangePct: item.daily_change_pct ?? null,
        volumeRatio: item.volume_ratio ?? null,
      };
    });

    if (
      tickerAnalysis &&
      tickerAnalysis.divergence &&
      !out.some((p) => p.ticker === tickerAnalysis.ticker)
    ) {
      const div = tickerAnalysis.divergence;
      const z = Math.max(-0.8, Math.min(3.8, Math.round(div.volume_zscore * 100) / 100));
      const x = tickerAnalysis.reality_check.signal_vs_noise_score;
      out.push({
        ticker: tickerAnalysis.ticker,
        headline: tickerAnalysis.reality_check.headline,
        signalScore: x,
        reactionZ: z,
        verdict: tickerAnalysis.reality_check.impact_verdict,
        regime: div.classification.replace(/_/g, ' '),
        size: 180,
        dailyChangePct: div.daily_change_pct,
        volumeRatio: tickerAnalysis.technicals.volume_ratio ?? null,
      });
    }
    return out;
  }, [trendingItems, tickerAnalysis]);

  return (
    <section className="panel-card flex h-full flex-col p-3.5">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2 border-b border-[#1e293b] pb-2">
        <div className="flex items-center gap-2">
          <Crosshair className="h-4 w-4 text-blue-400" />
          <h2 className="text-xs font-bold uppercase tracking-wider text-slate-100">
            Price vs. Narrative Divergence Quadrant
          </h2>
        </div>
        <div className="flex flex-wrap items-center gap-2 font-mono text-[10px] text-slate-400">
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-full bg-emerald-500" /> Catalyst
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-full bg-amber-500" /> Anomaly
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-full bg-blue-500" /> Swing
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-full bg-rose-500" /> Noise
          </span>
        </div>
      </div>

      {/* Regime legend strip */}
      <div className="mb-2 grid grid-cols-2 gap-1.5 font-mono text-[9px] uppercase tracking-wider text-slate-400 sm:grid-cols-4">
        <div className="rounded border border-amber-500/25 bg-amber-500/5 px-2 py-1 text-amber-300">
          Q2: Unpriced Anomaly
        </div>
        <div className="rounded border border-emerald-500/25 bg-emerald-500/5 px-2 py-1 text-emerald-300">
          Q1: Confirmed Move
        </div>
        <div className="rounded border border-rose-500/25 bg-rose-500/5 px-2 py-1 text-rose-300">
          Q3: Hype / Noise
        </div>
        <div className="rounded border border-blue-500/25 bg-blue-500/5 px-2 py-1 text-blue-300">
          Q4: Priced-In Absorption
        </div>
      </div>

      <div className="min-h-[260px] flex-1">
        {points.length === 0 ? (
          <div className="flex h-full items-center justify-center font-mono text-xs text-slate-500">
            No radar points loaded yet.
          </div>
        ) : (
          <ResponsiveContainer width="100%" height={270}>
            <ScatterChart margin={{ top: 14, right: 16, bottom: 18, left: -12 }}>
              <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" />
              <ReferenceArea x1={0} x2={55} y1={1.2} y2={4} fill="#f59e0b" fillOpacity={0.05} />
              <ReferenceArea x1={55} x2={100} y1={1.2} y2={4} fill="#10b981" fillOpacity={0.05} />
              <ReferenceArea x1={0} x2={55} y1={-1} y2={1.2} fill="#f43f5e" fillOpacity={0.04} />
              <ReferenceArea x1={55} x2={100} y1={-1} y2={1.2} fill="#3b82f6" fillOpacity={0.05} />

              <XAxis
                type="number"
                dataKey="signalScore"
                name="Signal Score"
                domain={[0, 100]}
                stroke="#64748b"
                tick={{ fontSize: 10, fill: '#94a3b8' }}
                label={{
                  value: 'Signal / Catalyst Score (Noise → Structural)',
                  position: 'bottom',
                  offset: 2,
                  fill: '#64748b',
                  fontSize: 10,
                }}
              />
              <YAxis
                type="number"
                dataKey="reactionZ"
                name="Reaction Z"
                domain={[-1, 4]}
                stroke="#64748b"
                tick={{ fontSize: 10, fill: '#94a3b8' }}
                label={{
                  value: 'Price / Vol Z-Score',
                  angle: -90,
                  position: 'insideLeft',
                  offset: 20,
                  fill: '#64748b',
                  fontSize: 10,
                }}
              />
              <ZAxis type="number" dataKey="size" range={[70, 240]} />
              <ReferenceLine x={55} stroke="#334155" strokeDasharray="4 4" />
              <ReferenceLine y={1.2} stroke="#334155" strokeDasharray="4 4" />
              <Tooltip
                cursor={{ strokeDasharray: '3 3', stroke: '#475569' }}
                content={({ active, payload }) => {
                  if (!active || !payload?.length) return null;
                  const p = payload[0].payload as QuadrantPoint;
                  return (
                    <div className="max-w-[260px] rounded border border-[#334155] bg-[#060911] p-2.5 text-[11px] shadow-xl">
                      <div className="flex items-center justify-between gap-2 font-mono">
                        <span className="font-bold text-slate-100">{p.ticker}</span>
                        <span style={{ color: VERDICT_COLORS[p.verdict] }}>{p.verdict}</span>
                      </div>
                      <div className="mt-1 line-clamp-2 text-slate-300">{p.headline}</div>
                      <div className="mt-1.5 flex justify-between border-t border-[#1e293b] pt-1 font-mono text-[10px] text-slate-400 tabular-nums">
                        <span>Score: {p.signalScore}/100</span>
                        <span>Z: {p.reactionZ.toFixed(2)}</span>
                        <span>
                          Δ:{' '}
                          {p.dailyChangePct !== null
                            ? `${p.dailyChangePct >= 0 ? '+' : ''}${p.dailyChangePct.toFixed(2)}%`
                            : 'N/A'}
                        </span>
                      </div>
                      <div className="mt-0.5 font-mono text-[10px] text-blue-400">
                        Regime: {p.regime} · Click dot to inspect
                      </div>
                    </div>
                  );
                }}
              />
              <Scatter
                data={points}
                onClick={(entry) => {
                  const pt = entry as unknown as QuadrantPoint;
                  if (pt?.ticker && pt.ticker !== 'MKT') onSelectTicker(pt.ticker);
                }}
              >
                {points.map((pt, i) => (
                  <Cell
                    key={`${pt.ticker}-${i}`}
                    fill={VERDICT_COLORS[pt.verdict]}
                    fillOpacity={0.85}
                    stroke="#060911"
                    strokeWidth={1.5}
                    className="cursor-pointer"
                  />
                ))}
              </Scatter>
            </ScatterChart>
          </ResponsiveContainer>
        )}
      </div>
    </section>
  );
};
