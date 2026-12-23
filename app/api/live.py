"""Live Free-Data endpoints: GET /trending, GET /analyze/{ticker}, POST /research."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.logger import get_telemetry
from app.core.schemas import (
    ResearchRequest,
    ResearchResponse,
    TickerAnalysisResponse,
    TrendingAnalysisResponse,
)
from app.services import PlatformServices, get_services

router = APIRouter(tags=["live-intelligence"])
TICKER_PATTERN = re.compile(r"^[A-Za-z0-9.\-^]{1,15}$")


@router.get("/trending", response_model=TrendingAnalysisResponse)
def get_trending_news(
    topic: str = Query(default="markets", description="Topic, sector, or ticker symbol."),
    limit: int = Query(default=10, ge=1, le=30),
    region: str | None = Query(default=None, description="Optional RSS region (US, IN, GB, EU)."),
    services: PlatformServices = Depends(get_services),
) -> TrendingAnalysisResponse:
    """Fetch trending financial headlines, run 3-gate Reality Analyzer, and rank catalysts above hype."""
    snap = get_telemetry()
    return services.get_trending_analysis(
        topic=topic,
        limit=limit,
        region=region,
        trace_id=snap.trace_id,
    )


@router.get("/search")
def search_global_symbols(
    q: str = Query(..., min_length=1, max_length=60, description="Company name or ticker prefix across all countries."),
    limit: int = Query(default=8, ge=1, le=15),
    services: PlatformServices = Depends(get_services),
) -> dict:
    """Search equities, ETFs, indices, crypto, and futures globally across all exchanges."""
    results = services.market_data.search_symbols(q, limit=limit)
    return {"query": q, "count": len(results), "results": results}


@router.get("/analyze/{ticker}", response_model=TickerAnalysisResponse)
def analyze_ticker(
    ticker: str,
    services: PlatformServices = Depends(get_services),
) -> TickerAnalysisResponse:
    """Run live quote, technical reaction, recent news verification, drift, and divergence analysis."""
    cleaned = ticker.strip()
    if not TICKER_PATTERN.match(cleaned):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid ticker symbol '{ticker}'. Use alphanumeric symbols like NVDA, AAPL, or RELIANCE.NS.",
        )
    snap = get_telemetry()
    return services.analyze_ticker_live(ticker=cleaned, trace_id=snap.trace_id)


@router.post("/research", response_model=ResearchResponse)
async def research_market_claim(
    payload: ResearchRequest,
    services: PlatformServices = Depends(get_services),
) -> ResearchResponse:
    """Fact-check any user-submitted market claim via free Web RAG + Hybrid RAG + 3-gate check."""
    snap = get_telemetry()
    return await services.research_claim(req=payload, trace_id=snap.trace_id)
