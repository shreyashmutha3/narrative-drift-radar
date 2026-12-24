"""Financial Intelligence Suite endpoints: /intel/{ticker}, /tone-history, /backtest, /peers."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.logger import get_telemetry
from app.core.schemas import (
    ChartAnalysisResponse,
    EventBacktestResponse,
    PeerComparisonResponse,
    QuantIntelResponse,
    ToneHistoryResponse,
)
from app.pipelines.chart_analysis import ChartRange, get_live_chart_analysis
from app.pipelines.intel_suite import (
    build_peer_comparison,
    build_quant_intel_bundle,
    compute_event_backtest,
    compute_tone_timeline,
)
from app.retrieval.time_parser import parse_as_of_datetime
from app.services import PlatformServices, get_services

router = APIRouter(tags=["financial-intelligence"])
TICKER_RE = re.compile(r"^[A-Za-z0-9.\-^=]{1,15}$")


def _validate_ticker(ticker: str) -> str:
    cleaned = ticker.strip().upper()
    if not TICKER_RE.match(cleaned):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid ticker symbol '{ticker}'.",
        )
    return cleaned


def _safe_as_of(raw: str | None):
    if not raw:
        return None
    try:
        return parse_as_of_datetime(raw)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid as_of_date '{raw}'. Expected YYYY-MM-DD.",
        ) from exc


@router.get("/intel/{ticker}", response_model=QuantIntelResponse)
def get_quant_intel(
    ticker: str,
    as_of_date: str | None = Query(default=None),
    services: PlatformServices = Depends(get_services),
) -> QuantIntelResponse:
    """Return Tone Drift Timeline, 1Y Event Backtester, and Sector Peer Comparison."""
    norm = _validate_ticker(ticker)
    as_of_dt = _safe_as_of(as_of_date)
    tid = get_telemetry().trace_id
    claims = services.ensure_live_news_for_ticker(norm, min_claims=2, as_of_date=as_of_dt, trace_id=tid)
    return build_quant_intel_bundle(
        ledger=services.ledger,
        drift_detector=services.drift_detector,
        market_data=services.market_data,
        ticker=norm,
        as_of_date=as_of_dt,
        trace_id=tid,
        claims_override=claims,
    )


@router.get("/tone-history/{ticker}", response_model=ToneHistoryResponse)
def get_tone_history(
    ticker: str,
    as_of_date: str | None = Query(default=None),
    services: PlatformServices = Depends(get_services),
) -> ToneHistoryResponse:
    """Return chronological management certainty vs. hedging score from SQLite Claim Ledger."""
    norm = _validate_ticker(ticker)
    as_of_dt = _safe_as_of(as_of_date)
    tid = get_telemetry().trace_id
    claims = services.ensure_live_news_for_ticker(norm, min_claims=2, as_of_date=as_of_dt, trace_id=tid)
    return compute_tone_timeline(
        services.ledger,
        norm,
        as_of_date=as_of_dt,
        trace_id=tid,
        claims_override=claims,
    )


@router.get("/backtest/{ticker}", response_model=EventBacktestResponse)
def get_event_backtest(
    ticker: str,
    services: PlatformServices = Depends(get_services),
) -> EventBacktestResponse:
    """Return empirical +1d/+5d/+20d returns following past high-volume shock days."""
    norm = _validate_ticker(ticker)
    return compute_event_backtest(services.market_data, norm, trace_id=get_telemetry().trace_id)


@router.get("/peers/{ticker}", response_model=PeerComparisonResponse)
def get_peer_comparison(
    ticker: str,
    as_of_date: str | None = Query(default=None),
    services: PlatformServices = Depends(get_services),
) -> PeerComparisonResponse:
    """Return side-by-side sector peer performance, valuation, RSI, and narrative drift."""
    norm = _validate_ticker(ticker)
    as_of_dt = _safe_as_of(as_of_date)
    return build_peer_comparison(
        market_data=services.market_data,
        drift_detector=services.drift_detector,
        ticker=norm,
        as_of_date=as_of_dt,
        trace_id=get_telemetry().trace_id,
    )


@router.get("/chart/{ticker}", response_model=ChartAnalysisResponse)
def get_chart_analysis(
    ticker: str,
    range: ChartRange = Query(default="3mo", description="Chart window: 1mo | 3mo | 6mo | 1y"),
    as_of_date: str | None = Query(default=None),
    services: PlatformServices = Depends(get_services),
) -> ChartAnalysisResponse:
    """Return live price/MA20/MA50 chart with abnormal volume spike detection and news overlay."""
    norm = _validate_ticker(ticker)
    as_of_dt = _safe_as_of(as_of_date)
    tid = get_telemetry().trace_id
    # Auto-bootstrap live RSS news pins for ANY global stock when online & unrestricted
    services.ensure_live_news_for_ticker(norm, min_claims=2, as_of_date=as_of_dt, trace_id=tid)
    return get_live_chart_analysis(
        ledger=services.ledger,
        market_data=services.market_data,
        ticker=norm,
        chart_range=range,
        as_of_date=as_of_dt,
        trace_id=tid,
    )
