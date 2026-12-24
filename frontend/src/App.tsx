import { useCallback, useEffect, useRef, useState } from 'react';
import { AdversarialBrief } from './components/AdversarialBrief';
import { ApprovalQueue } from './components/ApprovalQueue';
import { DivergenceQuadrant } from './components/DivergenceQuadrant';
import { FactCheckLab } from './components/FactCheckLab';
import { LiveChartAnalysis } from './components/LiveChartAnalysis';
import { QuantIntelSuite } from './components/QuantIntelSuite';
import { QuantOverviewStrip } from './components/QuantOverviewStrip';
import { TickerDeepDive } from './components/TickerDeepDive';
import { TopBar } from './components/TopBar';
import { TrendingRadar } from './components/TrendingRadar';
import { API_BASE, IS_REMOTE_API, api } from './lib/api';
import type {
  ApprovalRecord,
  ChartAnalysisResponse,
  ChartRange,
  DailyMarketBrief,
  HealthResponse,
  QuantIntelResponse,
  RealityAnalysisResult,
  TickerAnalysisResponse,
} from './types/api';

export default function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [backendError, setBackendError] = useState<string | null>(null);
  const [backendWaking, setBackendWaking] = useState(false);
  const healthFailuresRef = useRef(0);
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

  // Deeper Financial Intelligence Suite (peers, 1Y backtest, tone timeline)
  const [intelData, setIntelData] = useState<QuantIntelResponse | null>(null);
  const [intelLoading, setIntelLoading] = useState(false);
  const [intelError, setIntelError] = useState<string | null>(null);

  // Live Chart Analysis (Price + MA20/MA50 + Volume Spikes + News Overlay)
  const [chartRange, setChartRange] = useState<ChartRange>('3mo');
  const [chartData, setChartData] = useState<ChartAnalysisResponse | null>(null);
  const [chartLoading, setChartLoading] = useState(false);
  const [chartError, setChartError] = useState<string | null>(null);

  // Brief (Country + Sector + Live Auto-Update) & Approvals
  const [briefCountry, setBriefCountry] = useState('All Global');
  const [briefSector, setBriefSector] = useState('All Sectors');
  const [briefLiveAuto, setBriefLiveAuto] = useState(true);
  const [briefLastUpdated, setBriefLastUpdated] = useState('');
  const [brief, setBrief] = useState<DailyMarketBrief | null>(null);
  const [briefLoading, setBriefLoading] = useState(false);
  const [approvals, setApprovals] = useState<ApprovalRecord[]>([]);
  const [refreshing, setRefreshing] = useState(false);

  const markBackendHealthy = useCallback(() => {
    healthFailuresRef.current = 0;
    setBackendError(null);
    setBackendWaking(false);
  }, []);

  const loadHealth = useCallback(async () => {
    try {
      const { data } = await api.getHealth();
      setHealth(data);
      markBackendHealthy();
    } catch (e) {
      healthFailuresRef.current += 1;
      // Avoid flashing offline on a single transient mobile hiccup or cold-start wakeup
      if (healthFailuresRef.current === 1 && IS_REMOTE_API) {
        setBackendWaking(true);
      } else if (healthFailuresRef.current >= 2 || !IS_REMOTE_API) {
        setBackendWaking(false);
        setBackendError(e instanceof Error ? e.message : 'Backend unreachable');
      }
    }
  }, [markBackendHealthy]);

  const loadTrending = useCallback(
    async (customTopic?: string) => {
      setTrendingLoading(true);
      try {
        const { data } = await api.getTrending(customTopic ?? topic, 8);
        setTrendingItems(data.items);
        setLiveDataUsed(data.live_data_used);
        markBackendHealthy();
      } catch {
        setTrendingItems([]);
      } finally {
        setTrendingLoading(false);
      }
    },
    [topic, markBackendHealthy],
  );

  const loadApprovals = useCallback(async () => {
    try {
      const { data } = await api.listApprovals();
      setApprovals(data);
      markBackendHealthy();
    } catch {
      // keep existing queue on transient failure
    }
  }, [markBackendHealthy]);

  const loadBrief = useCallback(
    async (
      refresh = false,
      customAsOf?: string,
      customCountry?: string,
      customSector?: string,
    ) => {
      setBriefLoading(true);
      const targetCountry = customCountry ?? briefCountry;
      const targetSector = customSector ?? briefSector;
      const targetDate = customAsOf ?? (asOfDate || null);
      try {
        const { data } = await api.getSectorBrief(
          targetCountry,
          targetSector,
          refresh,
          targetDate,
        );
        setBrief(data);
        setBriefLastUpdated(new Date().toLocaleTimeString());
        markBackendHealthy();
      } catch {
        // leave current brief visible
      } finally {
        setBriefLoading(false);
      }
    },
    [asOfDate, briefCountry, briefSector, markBackendHealthy],
  );

  const loadIntel = useCallback(
    async (ticker: string, customAsOf?: string) => {
      if (!ticker.trim()) return;
      setIntelLoading(true);
      setIntelError(null);
      try {
        const { data } = await api.getQuantIntel(ticker, customAsOf ?? (asOfDate || null));
        setIntelData(data);
        markBackendHealthy();
      } catch (e) {
        setIntelError(e instanceof Error ? e.message : 'Failed to load market intelligence');
      } finally {
        setIntelLoading(false);
      }
    },
    [asOfDate, markBackendHealthy],
  );

  const loadChart = useCallback(
    async (ticker: string, rangeOverride?: ChartRange, customAsOf?: string) => {
      if (!ticker.trim()) return;
      setChartLoading(true);
      setChartError(null);
      try {
        const { data } = await api.getChartAnalysis(
          ticker,
          rangeOverride ?? chartRange,
          customAsOf ?? (asOfDate || null),
        );
        setChartData(data);
        markBackendHealthy();
      } catch (e) {
        setChartError(e instanceof Error ? e.message : 'Failed to load live chart');
      } finally {
        setChartLoading(false);
      }
    },
    [chartRange, asOfDate, markBackendHealthy],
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
        markBackendHealthy();
        const resolvedSymbol =
          typeof data.quote?.ticker === 'string' && data.quote.ticker
            ? data.quote.ticker
            : target;
        void loadIntel(resolvedSymbol);
        void loadChart(resolvedSymbol);
        loadApprovals();
        loadHealth();
      } catch (e) {
        setTickerError(e instanceof Error ? e.message : 'Failed to analyze ticker');
      } finally {
        setTickerLoading(false);
      }
    },
    [tickerInput, loadIntel, loadChart, loadApprovals, loadHealth, markBackendHealthy],
  );

  const refreshAll = useCallback(async () => {
    setRefreshing(true);
    await Promise.all([loadHealth(), loadTrending(), loadBrief(false), loadApprovals()]);
    setRefreshing(false);
  }, [loadHealth, loadTrending, loadBrief, loadApprovals]);

  useEffect(() => {
    void refreshAll();
    void runAnalyzeTicker('NVDA');
    const timer = window.setInterval(() => void loadHealth(), 30000);
    const onVisible = () => {
      if (document.visibilityState === 'visible') {
        void loadHealth();
      }
    };
    document.addEventListener('visibilitychange', onVisible);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', onVisible);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Optional 60-second live refresh for Country/Sector Bull-Bear Brief
  useEffect(() => {
    if (!briefLiveAuto) return;
    const id = window.setInterval(() => {
      if (document.visibilityState === 'visible') {
        void loadBrief(true);
      }
    }, 60000);
    return () => window.clearInterval(id);
  }, [briefLiveAuto, loadBrief]);

  const handleCountryChange = (nextCountry: string) => {
    setBriefCountry(nextCountry);
    void loadBrief(true, undefined, nextCountry, briefSector);
  };

  const handleSectorChange = (nextSector: string) => {
    setBriefSector(nextSector);
    void loadBrief(true, undefined, briefCountry, nextSector);
  };

  const handleAsOfDateChange = (nextDate: string) => {
    setAsOfDate(nextDate);
    void loadBrief(false, nextDate);
    const activeSym =
      typeof tickerData?.quote?.ticker === 'string' && tickerData.quote.ticker
        ? tickerData.quote.ticker
        : tickerInput;
    if (activeSym) {
      void loadIntel(activeSym, nextDate);
      void loadChart(activeSym, chartRange, nextDate);
    }
  };

  const handleChartRangeChange = (nextRange: ChartRange) => {
    setChartRange(nextRange);
    const activeSym =
      typeof tickerData?.quote?.ticker === 'string' && tickerData.quote.ticker
        ? tickerData.quote.ticker
        : tickerInput;
    if (activeSym) void loadChart(activeSym, nextRange);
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
        backendWaking={backendWaking}
        liveDataUsed={liveDataUsed}
        asOfDate={asOfDate}
        onAsOfDateChange={handleAsOfDateChange}
        onRefreshAll={() => void refreshAll()}
        refreshing={refreshing}
      />

      <main className="mx-auto max-w-[1600px] space-y-3 px-4 py-3 pb-8">
        {backendWaking && !backendError && (
          <div className="rounded border border-amber-500/40 bg-amber-500/10 px-3 py-2 font-mono text-xs text-amber-200">
            Reconnecting to live API ({API_BASE}) — Render free tier may take ~30s to wake from idle.
            Retrying automatically…
          </div>
        )}

        {backendError && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-rose-500/40 bg-rose-500/10 px-3 py-2 font-mono text-xs text-rose-300">
            {IS_REMOTE_API ? (
              <span>
                Backend API temporarily unreachable ({backendError}). Render free tier may be waking
                up at <code className="text-rose-200">{API_BASE}</code>.
              </span>
            ) : (
              <span>
                Backend API unreachable ({backendError}). Start FastAPI with:{' '}
                <code className="text-rose-200">
                  uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
                </code>
              </span>
            )}
            <button
              type="button"
              onClick={() => void refreshAll()}
              className="rounded border border-rose-400/50 bg-rose-500/20 px-2 py-0.5 text-[11px] font-semibold text-rose-100 hover:bg-rose-500/30"
            >
              Retry
            </button>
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

        {/* Row 1.5: Live Interactive Chart Analysis (Price + MA20/50 + Volume Spikes + News Pins) */}
        <LiveChartAnalysis
          data={chartData}
          range={chartRange}
          onRangeChange={handleChartRangeChange}
          loading={chartLoading}
          error={chartError}
        />

        {/* Row 2: Deeper Market Intelligence Suite (Peers, Backtester, Tone Trend) */}
        <QuantIntelSuite
          data={intelData}
          loading={intelLoading}
          error={intelError}
          onSelectTicker={handleSelectTicker}
        />

        {/* Row 3: 3-Gate Hype vs. Reality Table & Cards */}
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
              country={briefCountry}
              sector={briefSector}
              liveAutoUpdate={briefLiveAuto}
              lastUpdated={briefLastUpdated}
              onCountryChange={handleCountryChange}
              onSectorChange={handleSectorChange}
              onToggleLive={() => setBriefLiveAuto((v) => !v)}
              onRefresh={() => void loadBrief(true)}
            />
          </div>
          <div className="grid grid-cols-1 gap-3 xl:col-span-6">
            <FactCheckLab
              globalAsOfDate={asOfDate}
              onAsOfDateChange={handleAsOfDateChange}
            />
            <ApprovalQueue approvals={approvals} onRefresh={() => void loadApprovals()} />
          </div>
        </div>
      </main>
    </div>
  );
}
