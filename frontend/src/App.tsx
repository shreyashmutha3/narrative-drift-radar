import { useCallback, useEffect, useState } from 'react';
import { AdversarialBrief } from './components/AdversarialBrief';
import { ApprovalQueue } from './components/ApprovalQueue';
import { DivergenceQuadrant } from './components/DivergenceQuadrant';
import { FactCheckLab } from './components/FactCheckLab';
import { QuantOverviewStrip } from './components/QuantOverviewStrip';
import { TickerDeepDive } from './components/TickerDeepDive';
import { TopBar } from './components/TopBar';
import { TrendingRadar } from './components/TrendingRadar';
import { api } from './lib/api';
import type {
  ApprovalRecord,
  DailyMarketBrief,
  HealthResponse,
  RealityAnalysisResult,
  TickerAnalysisResponse,
} from './types/api';

export default function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [backendError, setBackendError] = useState<string | null>(null);
  const [asOfDate, setAsOfDate] = useState('');

  // Trending
  const [topic, setTopic] = useState('markets');
  const [trendingItems, setTrendingItems] = useState<RealityAnalysisResult[]>([]);
  const [liveDataUsed, setLiveDataUsed] = useState(false);
  const [trendingLoading, setTrendingLoading] = useState(false);

  // Ticker deep dive
  const [tickerInput, setTickerInput] = useState('NVDA');
  const [tickerData, setTickerData] = useState<TickerAnalysisResponse | null>(null);
  const [tickerTrace, setTickerTrace] = useState('');
  const [tickerLatency, setTickerLatency] = useState(0);
  const [tickerLoading, setTickerLoading] = useState(false);
  const [tickerError, setTickerError] = useState<string | null>(null);

  // Brief & Approvals
  const [brief, setBrief] = useState<DailyMarketBrief | null>(null);
  const [briefLoading, setBriefLoading] = useState(false);
  const [approvals, setApprovals] = useState<ApprovalRecord[]>([]);
  const [refreshing, setRefreshing] = useState(false);

  const loadHealth = useCallback(async () => {
    try {
      const { data } = await api.getHealth();
      setHealth(data);
      setBackendError(null);
    } catch (e) {
      setBackendError(e instanceof Error ? e.message : 'Backend unreachable');
    }
  }, []);

  const loadTrending = useCallback(
    async (customTopic?: string) => {
      setTrendingLoading(true);
      try {
        const { data } = await api.getTrending(customTopic ?? topic, 8);
        setTrendingItems(data.items);
        setLiveDataUsed(data.live_data_used);
      } catch {
        setTrendingItems([]);
      } finally {
        setTrendingLoading(false);
      }
    },
    [topic],
  );

  const loadApprovals = useCallback(async () => {
    try {
      const { data } = await api.listApprovals();
      setApprovals(data);
    } catch {
      // keep existing queue on transient failure
    }
  }, []);

  const loadBrief = useCallback(
    async (refresh = false, customAsOf?: string) => {
      setBriefLoading(true);
      try {
        const { data } = await api.getBriefLatest(refresh, customAsOf ?? (asOfDate || null));
        setBrief(data);
      } catch {
        // leave current brief visible
      } finally {
        setBriefLoading(false);
      }
    },
    [asOfDate],
  );

  const runAnalyzeTicker = useCallback(
    async (customTicker?: string) => {
      const target = (customTicker ?? tickerInput).trim().toUpperCase();
      if (!target) return;
      setTickerLoading(true);
      setTickerError(null);
      try {
        const { data, traceId, latencyMs } = await api.analyzeTicker(target);
        setTickerData(data);
        setTickerTrace(traceId);
        setTickerLatency(latencyMs);
        loadApprovals();
        loadHealth();
      } catch (e) {
        setTickerError(e instanceof Error ? e.message : 'Failed to analyze ticker');
      } finally {
        setTickerLoading(false);
      }
    },
    [tickerInput, loadApprovals, loadHealth],
  );

  const refreshAll = useCallback(async () => {
    setRefreshing(true);
    await Promise.all([loadHealth(), loadTrending(), loadBrief(false), loadApprovals()]);
    setRefreshing(false);
  }, [loadHealth, loadTrending, loadBrief, loadApprovals]);

  useEffect(() => {
    void refreshAll();
    void runAnalyzeTicker('NVDA');
    const timer = window.setInterval(() => void loadHealth(), 15000);
    return () => window.clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleAsOfDateChange = (nextDate: string) => {
    setAsOfDate(nextDate);
    void loadBrief(false, nextDate);
  };

  const handleSelectTicker = (ticker: string) => {
    setTickerInput(ticker);
    void runAnalyzeTicker(ticker);
  };

  const pendingCount = approvals.filter((a) => a.status === 'pending').length;

  return (
    <div className="min-h-screen bg-[#060911] text-slate-100">
      <TopBar
        health={health}
        backendError={backendError}
        liveDataUsed={liveDataUsed}
        asOfDate={asOfDate}
        onAsOfDateChange={handleAsOfDateChange}
        onRefreshAll={() => void refreshAll()}
        refreshing={refreshing}
      />

      <main className="mx-auto max-w-[1600px] space-y-3 px-4 py-3 pb-8">
        {backendError && (
          <div className="rounded border border-rose-500/40 bg-rose-500/10 px-3 py-2 font-mono text-xs text-rose-300">
            Backend API unreachable ({backendError}). Start FastAPI with:{' '}
            <code className="text-rose-200">uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload</code>
          </div>
        )}

        <QuantOverviewStrip
          trendingItems={trendingItems}
          brief={brief}
          pendingApprovals={pendingCount}
        />

        {/* Row 1: Divergence Quadrant + Ticker Teardown */}
        <div className="grid grid-cols-1 gap-3 xl:grid-cols-12">
          <div className="xl:col-span-6">
            <DivergenceQuadrant
              trendingItems={trendingItems}
              tickerAnalysis={tickerData}
              onSelectTicker={handleSelectTicker}
            />
          </div>
          <div className="xl:col-span-6">
            <TickerDeepDive
              tickerInput={tickerInput}
              onTickerInputChange={setTickerInput}
              onAnalyze={(t) => void runAnalyzeTicker(t)}
              data={tickerData}
              traceId={tickerTrace}
              latencyMs={tickerLatency}
              loading={tickerLoading}
              error={tickerError}
            />
          </div>
        </div>

        {/* Row 2: 3-Gate Hype vs. Reality Table & Cards */}
        <TrendingRadar
          items={trendingItems}
          loading={trendingLoading}
          topic={topic}
          onTopicChange={setTopic}
          onScan={() => void loadTrending()}
          onSelectTicker={handleSelectTicker}
        />

        {/* Row 3: Adversarial Brief + Fact-Check Lab + Governance Gate */}
        <div className="grid grid-cols-1 gap-3 xl:grid-cols-12">
          <div className="xl:col-span-6">
            <AdversarialBrief
              brief={brief}
              loading={briefLoading}
              onRefresh={() => void loadBrief(true)}
            />
          </div>
          <div className="grid grid-cols-1 gap-3 xl:col-span-6">
            <FactCheckLab globalAsOfDate={asOfDate} />
            <ApprovalQueue approvals={approvals} onRefresh={() => void loadApprovals()} />
          </div>
        </div>
      </main>
    </div>
  );
}
