"""FastMCP server exposing financial intelligence tools, resources, and prompts."""

from __future__ import annotations

import json
from typing import Any

try:
    # mcp >= 1.2 classic import path
    from mcp.server.fastmcp import FastMCP
except ImportError:
    # mcp 2.x fallback path
    from mcp.server.mcpserver import MCPServer as FastMCP  # type: ignore

from app.mcp_server.tools import FinanceMCPTools
from app.services import get_services

mcp = FastMCP(
    "narrative-drift-radar",
    instructions=(
        "Institutional Financial Market Intelligence server. Read-only by default. "
        "All write actions (research alerts and divergence escalations) queue a pending "
        "approval_id requiring explicit human approval via POST /approve/{approval_id}."
    ),
)


def _tools() -> FinanceMCPTools:
    return FinanceMCPTools(get_services())


# ---------------------------------------------------------------------------
# MCP Tools
# ---------------------------------------------------------------------------


@mcp.tool()
def get_market_quote(ticker: str) -> dict[str, Any]:
    """Get latest market price, daily percentage change, and volume z-score for a ticker."""
    return _tools().get_market_quote(ticker)


@mcp.tool()
def get_technical_indicators(ticker: str, indicators: list[str] | None = None) -> dict[str, Any]:
    """Get technical indicators (RSI, MA20, MA50, MA200, VOLUME_ZSCORE) for a ticker."""
    return _tools().get_technical_indicators(ticker, indicators=indicators)


@mcp.tool()
async def search_financial_news(
    query: str,
    ticker: str | None = None,
    lookback_hours: int = 24,
    as_of_date: str | None = None,
) -> dict[str, Any]:
    """Search market news & filings using Time-Aware Bi-Temporal Hybrid RAG."""
    return await _tools().search_financial_news(
        query=query,
        ticker=ticker,
        lookback_hours=lookback_hours,
        as_of_date=as_of_date,
    )


@mcp.tool()
def detect_divergence(ticker: str, lookback_hours: int = 24) -> dict[str, Any]:
    """Cross-reference narrative drift & hedging_delta with price move & volume z-score.

    Classifies events as confirmed, priced_in_absorption, or unpriced_anomaly.
    Auto-queues a pending human approval when severity exceeds configured threshold.
    """
    return _tools().detect_divergence(ticker=ticker, lookback_hours=lookback_hours)


@mcp.tool()
def create_research_alert(ticker: str, condition: str, rationale: str) -> dict[str, Any]:
    """Queue a research alert for human-in-the-loop approval (does NOT execute immediately)."""
    return _tools().create_research_alert(ticker=ticker, condition=condition, rationale=rationale)


@mcp.tool()
def get_trending_news_analysis(topic_or_ticker: str = "markets", limit: int = 5) -> dict[str, Any]:
    """Fetch trending news (Google News RSS or offline fixtures) and rank via 3-gate Reality Analyzer."""
    return _tools().get_trending_news_analysis(topic_or_ticker=topic_or_ticker, limit=limit)


@mcp.tool()
async def deep_research_claim(claim: str, ticker: str | None = None) -> dict[str, Any]:
    """Fact-check any market claim via DuckDuckGo Web RAG + bi-temporal Hybrid RAG + 3-gate verdict."""
    return await _tools().deep_research_claim(claim=claim, ticker=ticker)


# ---------------------------------------------------------------------------
# MCP Resources
# ---------------------------------------------------------------------------


@mcp.resource("market://daily-brief/latest")
async def resource_latest_daily_brief() -> str:
    """Return the latest verified Adversarial Daily Market Brief as JSON."""
    brief = await get_services().get_or_generate_latest_brief(refresh=False)
    return brief.model_dump_json(indent=2)


@mcp.resource("market://portfolio/watchlist")
def resource_portfolio_watchlist() -> str:
    """Return tracked watchlist tickers and narrative drift / divergence risk thresholds."""
    return json.dumps(_tools().get_watchlist_resource(), indent=2)


# ---------------------------------------------------------------------------
# MCP Prompts
# ---------------------------------------------------------------------------


@mcp.prompt()
def daily_analyst_brief(ticker: str) -> str:
    """Generate a structured analyst prompt combining quote, technicals, drift score, and 24h news."""
    return _tools().build_daily_analyst_prompt(ticker)


if __name__ == "__main__":
    mcp.run()
