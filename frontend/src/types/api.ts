// Exact TypeScript mirrors of app/core/schemas.py Pydantic v2 models

export type ClaimType = 'guidance' | 'supply_chain' | 'litigation' | 'macro_sensitivity';
export type ClaimDirection = 'bullish' | 'bearish' | 'hedged';
export type DivergenceClass = 'confirmed' | 'priced_in_absorption' | 'unpriced_anomaly';
export type ApprovalStatus = 'pending' | 'approved' | 'rejected';
export type ImpactVerdict =
  | 'STRUCTURAL_CATALYST'
  | 'SHORT_TERM_SWING'
  | 'NOISE_OR_HYPE'
  | 'UNPRICED_ANOMALY';
export type GuardrailStatus = 'passed' | 'blocked' | 'low_confidence_refusal';

export interface HealthResponse {
  status: 'ok' | 'degraded';
  app_name: string;
  version: string;
  vector_backend: string;
  indexed_chunks: number;
  claims_count: number;
  pending_approvals: number;
  llm_provider: string;
  use_mock_reranker: boolean;
  timestamp: string;
}

export interface Citation {
  source: string;
  ticker: string;
  date: string;
  headline: string;
  source_hash: string;
  url?: string | null;
  formatted: string;
}

export interface ThesisContradiction {
  entity: string;
  claim_type: ClaimType;
  baseline_claim_id: string;
  baseline_direction: ClaimDirection;
  baseline_hedging_score: number;
  baseline_event_time: string;
  baseline_summary: string;
  latest_claim_id: string;
  latest_direction: ClaimDirection;
  latest_hedging_score: number;
  latest_event_time: string;
  latest_summary: string;
  hedging_delta: number;
  severity: number;
  explanation: string;
}

export interface SupplyChainRipple {
  supplier: string;
  downstream_ticker: string;
  relationship: string;
  revenue_exposure_pct: number;
  criticality: 'critical' | 'high' | 'medium' | 'low';
  lag_days: number;
  trigger_claim_id: string;
  trigger_direction: ClaimDirection;
  trigger_summary: string;
  trigger_event_time: string;
  severity: number;
}

export interface DriftReport {
  ticker: string;
  as_of_date?: string | null;
  baseline_hedging_avg: number;
  latest_hedging_avg: number;
  hedging_delta: number;
  dominant_direction: ClaimDirection;
  claim_count: number;
  contradictions: ThesisContradiction[];
  ripple_alerts: SupplyChainRipple[];
}

export interface DivergenceResult {
  ticker: string;
  classification: DivergenceClass;
  severity: number;
  narrative_direction: ClaimDirection;
  hedging_delta: number;
  daily_change_pct: number;
  volume_zscore: number;
  rationale: string;
  auto_queued_approval_id?: string | null;
  as_of_date?: string | null;
}

export interface QueryRequest {
  query: string;
  ticker?: string | null;
  lookback_hours?: number | null;
  as_of_date?: string | null;
  top_k?: number;
}

export interface QueryResponse {
  answer: string;
  citations: Citation[];
  time_window_used: string;
  as_of_date?: string | null;
  confidence: number;
  refusal_reason?: string | null;
  disclaimer: string;
  trace_id: string;
  drift_summary?: DriftReport | null;
  retrieval_latency_ms: number;
  llm_latency_ms: number;
  prompt_tokens: number;
  completion_tokens: number;
  estimated_cost_usd: number;
  guardrail_status: GuardrailStatus;
}

export interface BriefThesisPoint {
  claim: string;
  citation: string;
  ticker: string;
  event_date: string;
  source: string;
  confidence: number;
}

export interface DailyMarketBrief {
  brief_id: string;
  generated_at: string;
  as_of_date?: string | null;
  tickers_covered: string[];
  executive_summary: string;
  bull_case: BriefThesisPoint[];
  bear_case: BriefThesisPoint[];
  dropped_unverified_claims: number;
  contradictions_found: ThesisContradiction[];
  ripple_alerts: SupplyChainRipple[];
  conviction_score: number;
  invalidation_trigger: string;
  trace_id: string;
}

export interface RealityAnalysisResult {
  headline: string;
  ticker: string;
  impact_verdict: ImpactVerdict;
  signal_vs_noise_score: number;
  primary_source_verified: boolean;
  supporting_urls: string[];
  price_reaction_summary: string;
  daily_change_pct?: number | null;
  volume_ratio?: number | null;
  plain_english_explanation: string;
  citations: string[];
  data_sources_used: string[];
  as_of_date?: string | null;
  trace_id: string;
}

export interface TrendingAnalysisResponse {
  topic: string;
  count: number;
  live_data_used: boolean;
  items: RealityAnalysisResult[];
  fetched_at: string;
  trace_id: string;
}

export interface TickerQuotePayload {
  ticker?: string;
  company_name?: string;
  price?: number;
  prev_close?: number;
  daily_change_pct?: number;
  volume?: number;
  avg_volume_20d?: number;
  volume_ratio?: number;
  volume_zscore?: number;
  pe_ratio?: number;
  rsi_14?: number;
  ma20?: number;
  ma50?: number;
  ma200?: number;
  updated_at?: string;
  source?: string;
  error?: string;
  [key: string]: unknown;
}

export interface TickerAnalysisResponse {
  ticker: string;
  quote: TickerQuotePayload;
  technicals: {
    rsi_14?: number | null;
    ma20?: number | null;
    ma50?: number | null;
    ma200?: number | null;
    volume_ratio?: number | null;
    volume_zscore?: number | null;
  };
  drift_summary: DriftReport;
  divergence?: DivergenceResult | null;
  reality_check: RealityAnalysisResult;
  recent_news: Array<{
    headline: string;
    publisher: string;
    event_time: string;
    url?: string | null;
  }>;
  data_source: string;
  trace_id: string;
}

export interface WebEvidenceItem {
  title: string;
  url: string;
  snippet: string;
  publisher: string;
  is_primary_source: boolean;
  published_date?: string | null;
}

export interface ResearchRequest {
  claim: string;
  ticker?: string | null;
  lookback_hours?: number;
  max_web_results?: number;
}

export interface ResearchResponse {
  claim: string;
  ticker: string;
  impact_verdict: ImpactVerdict;
  signal_vs_noise_score: number;
  primary_source_verified: boolean;
  supporting_urls: string[];
  web_evidence: WebEvidenceItem[];
  rag_answer: string;
  plain_english_explanation: string;
  citations: string[];
  confidence: number;
  data_sources_used: string[];
  trace_id: string;
}

export interface ApprovalRecord {
  approval_id: string;
  action_type: string;
  ticker: string;
  condition: string;
  rationale: string;
  severity: number;
  status: ApprovalStatus;
  payload: Record<string, unknown>;
  created_at: string;
  resolved_at?: string | null;
  reviewer_note?: string | null;
}

export interface ApprovalDecisionRequest {
  decision: 'approved' | 'rejected';
  reviewer_note?: string;
}

export interface ApprovalDecisionResponse {
  approval: ApprovalRecord;
  executed: boolean;
  message: string;
  trace_id: string;
}

// ---------------------------------------------------------------------------
// Deeper Financial Intelligence Suite (Tone Timeline, Backtester, Peers)
// ---------------------------------------------------------------------------

export interface TonePoint {
  event_date: string;
  claim_type: ClaimType;
  direction: ClaimDirection;
  hedging_score: number;
  certainty_pct: number;
  summary: string;
  publisher: string;
}

export interface ToneHistoryResponse {
  ticker: string;
  as_of_date?: string | null;
  points: TonePoint[];
  certainty_delta_pct: number;
  trend_label: 'improving' | 'stable' | 'deteriorating' | 'insufficient_data';
  trace_id: string;
}

export interface ShockEvent {
  date: string;
  event_return_pct: number;
  volume_ratio: number;
  direction: 'up' | 'down';
  fwd_1d_pct?: number | null;
  fwd_5d_pct?: number | null;
  fwd_20d_pct?: number | null;
}

export interface EventBacktestResponse {
  ticker: string;
  events_found: number;
  data_source: string;
  lookback_period: string;
  avg_fwd_1d_pct?: number | null;
  avg_fwd_5d_pct?: number | null;
  avg_fwd_20d_pct?: number | null;
  win_rate_5d_pct?: number | null;
  next_earnings_date?: string | null;
  recent_events: ShockEvent[];
  summary: string;
  trace_id: string;
}

export interface PeerRow {
  ticker: string;
  company_name: string;
  currency: string;
  price?: number | null;
  daily_change_pct?: number | null;
  volume_ratio?: number | null;
  rsi_14?: number | null;
  pe_ratio?: number | null;
  hedging_delta: number;
  dominant_direction: ClaimDirection;
  is_target: boolean;
  source: string;
}

export interface PeerComparisonResponse {
  ticker: string;
  sector: string;
  peers: PeerRow[];
  relative_move_pct?: number | null;
  summary: string;
  trace_id: string;
}

export interface QuantIntelResponse {
  ticker: string;
  tone_history: ToneHistoryResponse;
  backtest: EventBacktestResponse;
  peers: PeerComparisonResponse;
  trace_id: string;
}

// ---------------------------------------------------------------------------
// Live Chart Analysis (Price + Volume Spike Detection + News Overlay)
// ---------------------------------------------------------------------------

export type ChartRange = '1mo' | '3mo' | '6mo' | '1y';
export type ChartDiagnosis =
  | 'news_confirmed'
  | 'divergence_anomaly'
  | 'silent_volume_spike'
  | 'news_only';

export interface ChartEventSignal {
  date: string;
  diagnosis: ChartDiagnosis;
  day_return_pct: number;
  volume_ratio: number;
  volume_level: 'normal' | 'elevated' | 'spike';
  news_direction?: ClaimDirection | null;
  news_headline?: string | null;
  news_publisher?: string | null;
  note: string;
}

export interface ChartCandle {
  date: string;
  close: number;
  volume: number;
  daily_return_pct: number;
  ma20?: number | null;
  ma50?: number | null;
  avg_volume_20d?: number | null;
  volume_ratio: number;
  volume_zscore: number;
  volume_level: 'normal' | 'elevated' | 'spike';
  news_count: number;
  news_direction?: ClaimDirection | null;
  news_headline?: string | null;
  news_publisher?: string | null;
  diagnosis?: ChartDiagnosis | null;
}

export interface ChartAnalysisResponse {
  ticker: string;
  range: ChartRange;
  currency: string;
  data_source: string;
  as_of_date?: string | null;
  latest_close?: number | null;
  period_return_pct?: number | null;
  trend_status: 'uptrend' | 'downtrend' | 'sideways' | 'insufficient_data';
  spike_days_count: number;
  elevated_days_count: number;
  news_events_count: number;
  verdict_summary: string;
  candles: ChartCandle[];
  key_events: ChartEventSignal[];
  trace_id: string;
}
