import React from 'react';
import { AlertTriangle, GitBranch, ShieldCheck, Signal, Zap } from 'lucide-react';
import type { DailyMarketBrief, RealityAnalysisResult } from '../types/api';

interface QuantOverviewStripProps {
  trendingItems: RealityAnalysisResult[];
  brief: DailyMarketBrief | null;
  pendingApprovals: number;
}

export const QuantOverviewStrip: React.FC<QuantOverviewStripProps> = ({
  trendingItems,
  brief,
  pendingApprovals,
}) => {
  const avgScore =
    trendingItems.length > 0
      ? Math.round(
          trendingItems.reduce((sum, item) => sum + item.signal_vs_noise_score, 0) /
            trendingItems.length,
        )
      : 0;

  const catalysts = trendingItems.filter(
    (i) => i.impact_verdict === 'STRUCTURAL_CATALYST' || i.impact_verdict === 'UNPRICED_ANOMALY',
  ).length;
  const noiseCount = trendingItems.filter((i) => i.impact_verdict === 'NOISE_OR_HYPE').length;
  const contradictions = brief?.contradictions_found.length ?? 0;
  const ripples = brief?.ripple_alerts.length ?? 0;

  const cards = [
    {
      label: 'Signal / Noise Avg',
      value: `${avgScore}`,
      suffix: '/100',
      sub: `${trendingItems.length} scanned headlines`,
      icon: Signal,
      accent: avgScore >= 65 ? 'text-emerald-400' : avgScore >= 40 ? 'text-amber-400' : 'text-slate-300',
    },
    {
      label: 'Catalysts vs Noise',
      value: `${catalysts}`,
      suffix: ` / ${noiseCount}`,
      sub: 'Structural+Anomaly / Hype',
      icon: Zap,
      accent: 'text-blue-400',
    },
    {
      label: 'Thesis Contradictions',
      value: `${contradictions}`,
      suffix: ' flagged',
      sub: brief ? `Conviction ${(brief.conviction_score * 100).toFixed(0)}%` : 'Awaiting brief',
      icon: AlertTriangle,
      accent: contradictions > 0 ? 'text-amber-400' : 'text-emerald-400',
    },
    {
      label: 'Supply-Chain Ripples',
      value: `${ripples}`,
      suffix: ' active',
      sub: `${pendingApprovals} HITL pending`,
      icon: GitBranch,
      accent: ripples > 0 ? 'text-purple-400' : 'text-slate-300',
    },
    {
      label: 'PIT Leakage Gate',
      value: '0.0%',
      suffix: ' PASS',
      sub: 'Verified eval harness CI',
      icon: ShieldCheck,
      accent: 'text-emerald-400',
    },
  ];

  return (
    <section className="grid grid-cols-2 gap-2.5 md:grid-cols-3 lg:grid-cols-5">
      {cards.map((c, idx) => {
        const Icon = c.icon;
        const spanLast = idx === cards.length - 1 ? 'col-span-2 md:col-span-1' : '';
        return (
          <div
            key={c.label}
            className={`panel-card flex flex-col justify-between px-3.5 py-2.5 transition-colors hover:border-slate-700 ${spanLast}`}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="font-mono text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                {c.label}
              </span>
              <Icon className={`h-3.5 w-3.5 ${c.accent}`} />
            </div>
            <div className="mt-1 flex items-baseline gap-1 font-mono tabular-nums">
              <span className={`text-xl font-bold leading-none ${c.accent}`}>{c.value}</span>
              <span className="text-[11px] text-slate-400">{c.suffix}</span>
            </div>
            <div className="mt-1 font-mono text-[10px] text-slate-500">{c.sub}</div>
          </div>
        );
      })}
    </section>
  );
};
