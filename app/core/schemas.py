"""Pydantic v2 domain models for ingestion, bi-temporal claims, RAG, briefs, and approvals."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field

ClaimType = Literal["guidance", "supply_chain", "litigation", "macro_sensitivity"]
ClaimDirection = Literal["bullish", "bearish", "hedged"]
DivergenceClass = Literal["confirmed", "priced_in_absorption", "unpriced_anomaly"]
ApprovalStatus = Literal["pending", "approved", "rejected"]
DocType = Literal["news", "filing", "earnings_markdown", "earnings_pdf"]
ImpactVerdict = Literal[
    "STRUCTURAL_CATALYST",
    "SHORT_TERM_SWING",
    "NOISE_OR_HYPE",
    "UNPRICED_ANOMALY",
]


def utc_now() -> datetime:
    """Timezone-aware UTC timestamp helper."""
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# Ingestion & Bi-Temporal Claim Ledger
# ---------------------------------------------------------------------------


class MarketArticleInput(BaseModel):
    """Input news article or filing record for ingestion."""

    article_id: str | None = None
    headline: str = Field(..., min_length=3, max_length=500)
    body: str = Field(..., min_length=10, max_length=100_000)
    tickers: list[str] = Field(default_factory=list)
    publisher: str = Field(default="Unknown Wire", max_length=200)
    event_time: datetime
    ingested_time: datetime | None = None
    url: str | None = None
    doc_type: DocType = "news"


class ChunkRecord(BaseModel):
    """Deterministic content chunk stored in both vector and BM25 indices."""

    chunk_id: str
    article_id: str
    source_hash: str
    headline: str
    text: str
    tickers: list[str]
    publisher: str
    event_time: datetime
    ingested_time: datetime
    url: str | None = None
    doc_type: DocType = "news"
    chunk_index: int = 0


class ClaimTriple(BaseModel):
    """Bi-temporal structured claim persisted in SQLite Claim Ledger."""

    claim_id: str
    entity: str
    claim_type: ClaimType
    direction: ClaimDirection
    hedging_score: float = Field(..., ge=0.0, le=1.0)
    summary: str
    evidence_snippet: str
    event_time: datetime
    ingested_time: datetime
    source_hash: str
    publisher: str = "Unknown Wire"


class ThesisContradiction(BaseModel):
    """Detected contradiction between baseline and latest claims for a ticker."""

    entity: str
    claim_type: ClaimType
    baseline_claim_id: str
    baseline_direction: ClaimDirection
    baseline_hedging_score: float
    baseline_event_time: datetime
    baseline_summary: str
    latest_claim_id: str
    latest_direction: ClaimDirection
    latest_hedging_score: float
    latest_event_time: datetime
    latest_summary: str
    hedging_delta: float
    severity: float = Field(..., ge=0.0, le=1.0)
    explanation: str


class SupplyChainRipple(BaseModel):
    """Second-order ripple alert triggered by an upstream supplier shock."""

    supplier: str
    downstream_ticker: str
    relationship: str
    revenue_exposure_pct: float
    criticality: Literal["critical", "high", "medium", "low"]
    lag_days: int
    trigger_claim_id: str
    trigger_direction: ClaimDirection
    trigger_summary: str
    trigger_event_time: datetime
    severity: float = Field(..., ge=0.0, le=1.0)


class DriftReport(BaseModel):
    """Aggregated narrative drift report for a ticker or entire watchlist."""

    ticker: str
    as_of_date: datetime | None = None
    baseline_hedging_avg: float
    latest_hedging_avg: float
    hedging_delta: float
    dominant_direction: ClaimDirection
    claim_count: int
    contradictions: list[ThesisContradiction] = Field(default_factory=list)
    ripple_alerts: list[SupplyChainRipple] = Field(default_factory=list)


class IngestRequest(BaseModel):
    """API request for POST /ingest."""

    articles: list[MarketArticleInput] = Field(default_factory=list)
    use_sample_fixtures: bool = False
    filing_paths: list[str] = Field(default_factory=list)


class IngestResponse(BaseModel):
    """API response for POST /ingest."""

    articles_received: int
    articles_ingested: int
    articles_skipped_duplicate: int
    chunks_indexed: int
    claims_extracted: int
    contradictions_detected: int
    ripple_alerts_triggered: int
    trace_id: str


# ---------------------------------------------------------------------------
# Retrieval & Guarded Query Responses
# ---------------------------------------------------------------------------


class ParsedQuery(BaseModel):
    """Hard metadata filters extracted deterministically before retrieval."""

    raw_query: str
    tickers: list[str] = Field(default_factory=list)
    lookback_hours: int | None = None
    as_of_date: datetime | None = None
    window_start: datetime | None = None
    window_end: datetime | None = None
    time_window_label: str = "all_available"
    detected_metrics: list[str] = Field(default_factory=list)


class RetrievedChunk(BaseModel):
    """Chunk scored by hybrid search, RRF, recency decay, and cross-encoder reranking."""

    chunk: ChunkRecord
    dense_score: float = 0.0
    bm25_score: float = 0.0
    rrf_score: float = 0.0
    recency_factor: float = 1.0
    rerank_score: float = 0.0
    final_score: float = 0.0


class Citation(BaseModel):
    """Structured citation anchored to exact source, ticker, and event date."""

    source: str
    ticker: str
    date: str
    headline: str
    source_hash: str
    url: str | None = None
    formatted: str

    @classmethod
    def from_chunk(cls, chunk: ChunkRecord) -> "Citation":
        ticker = chunk.tickers[0] if chunk.tickers else "MKT"
        date_str = chunk.event_time.astimezone(timezone.utc).strftime("%Y-%m-%d")
        return cls(
            source=chunk.publisher,
            ticker=ticker,
            date=date_str,
            headline=chunk.headline,
            source_hash=chunk.source_hash,
            url=chunk.url,
            formatted=f"[{chunk.publisher} | {ticker} | {date_str}]",
        )


class QueryRequest(BaseModel):
    """API request for POST /query."""

    query: str
    ticker: str | None = None
    lookback_hours: int | None = Field(default=None, ge=1, le=24 * 365)
    as_of_date: str | None = None
    top_k: int = Field(default=6, ge=1, le=20)


class QueryResponse(BaseModel):
    """Strict Pydantic JSON response returned by the guarded RAG pipeline."""

    answer: str
    citations: list[Citation] = Field(default_factory=list)
    time_window_used: str
    as_of_date: str | None = None
    confidence: float = Field(..., ge=0.0, le=1.0)
    refusal_reason: str | None = None
    disclaimer: str = (
        "Informational market intelligence only. Not investment, legal, or tax advice. "
        "Verify all citations against primary regulatory filings before trading decisions."
    )
    trace_id: str
    drift_summary: DriftReport | None = None
    retrieval_latency_ms: float = 0.0
    llm_latency_ms: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    estimated_cost_usd: float = 0.0
    guardrail_status: Literal["passed", "blocked", "low_confidence_refusal"] = "passed"


# ---------------------------------------------------------------------------
# Adversarial Bull / Bear Brief
# ---------------------------------------------------------------------------


class BriefThesisPoint(BaseModel):
    """Verified evidence point inside an adversarial brief."""

    claim: str
    citation: str
    ticker: str
    event_date: str
    source: str
    confidence: float = Field(..., ge=0.0, le=1.0)


class DailyMarketBrief(BaseModel):
    """Adversarial daily market brief verified for strict inline citations."""

    brief_id: str
    generated_at: datetime
    as_of_date: str | None = None
    tickers_covered: list[str]
    executive_summary: str
    bull_case: list[BriefThesisPoint] = Field(default_factory=list)
    bear_case: list[BriefThesisPoint] = Field(default_factory=list)
    dropped_unverified_claims: int = 0
    contradictions_found: list[ThesisContradiction] = Field(default_factory=list)
    ripple_alerts: list[SupplyChainRipple] = Field(default_factory=list)
    conviction_score: float = Field(..., ge=0.0, le=1.0)
    invalidation_trigger: str
    trace_id: str


# ---------------------------------------------------------------------------
# Market Data, Divergence Gate & Human-in-the-Loop Approvals
# ---------------------------------------------------------------------------


class MarketQuote(BaseModel):
    """Quote snapshot for a ticker."""

    ticker: str
    company_name: str
    price: float
    prev_close: float
    daily_change_pct: float
    volume: int
    avg_volume_20d: int
    volume_zscore: float
    market_cap_b: float = 0.0
    pe_ratio: float = 0.0
    rsi_14: float = 50.0
    ma20: float = 0.0
    ma50: float = 0.0
    ma200: float = 0.0
    updated_at: datetime
    source: str = "offline_fixture"


class DivergenceResult(BaseModel):
    """Price-vs-narrative divergence gate evaluation."""

    ticker: str
    classification: DivergenceClass
    severity: float = Field(..., ge=0.0, le=1.0)
    narrative_direction: ClaimDirection
    hedging_delta: float
    daily_change_pct: float
    volume_zscore: float
    rationale: str
    auto_queued_approval_id: str | None = None
    as_of_date: str | None = None


class ApprovalRecord(BaseModel):
    """Human-in-the-loop approval record stored in SQLite."""

    approval_id: str
    action_type: str
    ticker: str
    condition: str
    rationale: str
    severity: float = Field(default=0.5, ge=0.0, le=1.0)
    status: ApprovalStatus = "pending"
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    resolved_at: datetime | None = None
    reviewer_note: str | None = None


class ApprovalDecisionRequest(BaseModel):
    """API request for POST /approve/{approval_id}."""

    decision: Literal["approved", "rejected"] = "approved"
    reviewer_note: str = Field(default="Reviewed via API", max_length=500)


class ApprovalDecisionResponse(BaseModel):
    """API response for POST /approve/{approval_id}."""

    approval: ApprovalRecord
    executed: bool
    message: str
    trace_id: str


# ---------------------------------------------------------------------------
# Observability & Health
# ---------------------------------------------------------------------------


class TelemetrySnapshot(BaseModel):
    """Per-request telemetry stored in contextvars for structured JSON logging."""

    trace_id: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    estimated_cost_usd: float = 0.0
    retrieval_latency_ms: float = 0.0
    llm_latency_ms: float = 0.0
    guardrail_status: str = "passed"
    endpoint: str = ""


class HealthResponse(BaseModel):
    """API response for GET /health."""

    status: Literal["ok", "degraded"]
    app_name: str
    version: str
    vector_backend: str
    indexed_chunks: int
    claims_count: int
    pending_approvals: int
    llm_provider: str
    use_mock_reranker: bool
    timestamp: datetime


# ---------------------------------------------------------------------------
# Live Free-Data Connectors & 3-Gate "Hype vs. Reality" Impact Analyzer
# ---------------------------------------------------------------------------


class WebEvidenceItem(BaseModel):
    """Single fact-checking result retrieved from DuckDuckGo or primary web sources."""

    title: str
    url: str
    snippet: str
    publisher: str = "Web"
    is_primary_source: bool = False
    published_date: str | None = None


class RealityAnalysisResult(BaseModel):
    """3-Gate Hype vs. Reality impact assessment for a headline or ticker."""

    headline: str
    ticker: str
    impact_verdict: ImpactVerdict
    signal_vs_noise_score: int = Field(..., ge=0, le=100)
    primary_source_verified: bool
    supporting_urls: list[str] = Field(default_factory=list)
    price_reaction_summary: str
    daily_change_pct: float | None = None
    volume_ratio: float | None = None
    plain_english_explanation: str
    citations: list[str] = Field(default_factory=list)
    data_sources_used: list[str] = Field(default_factory=list)
    as_of_date: str | None = None
    trace_id: str = ""


class TrendingAnalysisResponse(BaseModel):
    """Response for GET /trending?topic=markets&limit=10."""

    topic: str
    count: int
    live_data_used: bool
    items: list[RealityAnalysisResult] = Field(default_factory=list)
    fetched_at: datetime
    trace_id: str = ""


class TickerAnalysisResponse(BaseModel):
    """Response for GET /analyze/{ticker}."""

    ticker: str
    quote: dict[str, Any] = Field(default_factory=dict)
    technicals: dict[str, Any] = Field(default_factory=dict)
    drift_summary: DriftReport
    divergence: DivergenceResult | None = None
    reality_check: RealityAnalysisResult
    recent_news: list[dict[str, Any]] = Field(default_factory=list)
    data_source: str = "offline_fixture"
    trace_id: str = ""


class ResearchRequest(BaseModel):
    """Request for POST /research."""

    claim: str = Field(..., min_length=5, max_length=1000)
    ticker: str | None = None
    lookback_hours: int = Field(default=72, ge=1, le=24 * 365)
    max_web_results: int = Field(default=5, ge=1, le=10)


class ResearchResponse(BaseModel):
    """Response for POST /research fact-checking a user-submitted market claim."""

    claim: str
    ticker: str
    impact_verdict: ImpactVerdict
    signal_vs_noise_score: int = Field(..., ge=0, le=100)
    primary_source_verified: bool
    supporting_urls: list[str] = Field(default_factory=list)
    web_evidence: list[WebEvidenceItem] = Field(default_factory=list)
    rag_answer: str
    plain_english_explanation: str
    citations: list[str] = Field(default_factory=list)
    confidence: float = Field(..., ge=0.0, le=1.0)
    data_sources_used: list[str] = Field(default_factory=list)
    trace_id: str = ""


# ---------------------------------------------------------------------------
# Deeper Financial Intelligence Suite (Tone Timeline, Backtester, Peers)
# ---------------------------------------------------------------------------


class TonePoint(BaseModel):
    """Single chronological management tone / hedging point from bi-temporal Claim Ledger."""

    event_date: str
    claim_type: ClaimType
    direction: ClaimDirection
    hedging_score: float = Field(..., ge=0.0, le=1.0)
    certainty_pct: int = Field(..., ge=0, le=100)
    summary: str
    publisher: str


class ToneHistoryResponse(BaseModel):
    """Tone drift trajectory for a ticker across time."""

    ticker: str
    as_of_date: str | None = None
    points: list[TonePoint] = Field(default_factory=list)
    certainty_delta_pct: int = 0
    trend_label: Literal["improving", "stable", "deteriorating", "insufficient_data"] = "insufficient_data"
    trace_id: str = ""


class ShockEvent(BaseModel):
    """Historical high-volume shock day and realized forward price reactions."""

    date: str
    event_return_pct: float
    volume_ratio: float
    direction: Literal["up", "down"]
    fwd_1d_pct: float | None = None
    fwd_5d_pct: float | None = None
    fwd_20d_pct: float | None = None


class EventBacktestResponse(BaseModel):
    """Empirical 'What happened last time?' forward return statistics."""

    ticker: str
    events_found: int
    data_source: str
    lookback_period: str = "1y"
    avg_fwd_1d_pct: float | None = None
    avg_fwd_5d_pct: float | None = None
    avg_fwd_20d_pct: float | None = None
    win_rate_5d_pct: float | None = None
    next_earnings_date: str | None = None
    recent_events: list[ShockEvent] = Field(default_factory=list)
    summary: str
    trace_id: str = ""


class PeerRow(BaseModel):
    """Compact side-by-side peer comparison metric row."""

    ticker: str
    company_name: str
    currency: str = "USD"
    price: float | None = None
    daily_change_pct: float | None = None
    volume_ratio: float | None = None
    rsi_14: float | None = None
    pe_ratio: float | None = None
    hedging_delta: float = 0.0
    dominant_direction: ClaimDirection = "hedged"
    is_target: bool = False
    source: str = "offline_fixture"


class PeerComparisonResponse(BaseModel):
    """Side-by-side sector peer contagion comparison."""

    ticker: str
    sector: str
    peers: list[PeerRow] = Field(default_factory=list)
    relative_move_pct: float | None = None
    summary: str
    trace_id: str = ""


class QuantIntelResponse(BaseModel):
    """Unified Financial Intelligence payload combining tone timeline, backtester, and peers."""

    ticker: str
    tone_history: ToneHistoryResponse
    backtest: EventBacktestResponse
    peers: PeerComparisonResponse
    trace_id: str = ""


# ---------------------------------------------------------------------------
# Live Chart Analysis (Price + Volume Spike Detection + News Overlay)
# ---------------------------------------------------------------------------


class ChartEventSignal(BaseModel):
    """Diagnosed news or abnormal volume event pinned to a trading date."""

    date: str
    diagnosis: Literal["news_confirmed", "divergence_anomaly", "silent_volume_spike", "news_only"]
    day_return_pct: float
    volume_ratio: float
    volume_level: Literal["normal", "elevated", "spike"]
    news_direction: ClaimDirection | None = None
    news_headline: str | None = None
    news_publisher: str | None = None
    note: str


class ChartCandle(BaseModel):
    """Single daily bar enriched with MA20/MA50, volume anomaly level, and news overlay."""

    date: str
    close: float
    volume: int
    daily_return_pct: float
    ma20: float | None = None
    ma50: float | None = None
    avg_volume_20d: int | None = None
    volume_ratio: float = 1.0
    volume_zscore: float = 0.0
    volume_level: Literal["normal", "elevated", "spike"] = "normal"
    news_count: int = 0
    news_direction: ClaimDirection | None = None
    news_headline: str | None = None
    news_publisher: str | None = None
    diagnosis: Literal["news_confirmed", "divergence_anomaly", "silent_volume_spike", "news_only"] | None = None


class ChartAnalysisResponse(BaseModel):
    """Full live chart analysis payload for GET /chart/{ticker}."""

    ticker: str
    range: Literal["1mo", "3mo", "6mo", "1y"] = "3mo"
    currency: str = "USD"
    data_source: str
    as_of_date: str | None = None
    latest_close: float | None = None
    period_return_pct: float | None = None
    trend_status: Literal["uptrend", "downtrend", "sideways", "insufficient_data"] = "insufficient_data"
    spike_days_count: int = 0
    elevated_days_count: int = 0
    news_events_count: int = 0
    verdict_summary: str
    candles: list[ChartCandle] = Field(default_factory=list)
    key_events: list[ChartEventSignal] = Field(default_factory=list)
    trace_id: str = ""
