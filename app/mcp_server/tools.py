"""Domain tool implementations exposed by the FastMCP server (offline-first with live fallback)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.core.schemas import QueryRequest, ResearchRequest
from app.retrieval.time_parser import parse_as_of_datetime
from app.services import PlatformServices


def load_quotes_fixture(path: Path | str) -> dict[str, dict[str, Any]]:
    """Load offline market quote & technical fixture JSON."""
    p = Path(path)
    if not p.exists():
        return {}
    data = json.loads(p.read_text(encoding="utf-8"))
    return {k.upper(): v for k, v in data.get("quotes", {}).items()}


class FinanceMCPTools:
    """Encapsulates MCP tools, resources, and prompts over shared PlatformServices."""

    def __init__(self, services: PlatformServices) -> None:
        self.services = services
        self._quotes = load_quotes_fixture(services.settings.sample_quotes_path)

    def get_market_quote(self, ticker: str) -> dict[str, Any]:
        """Return latest price, daily change, and volume snapshot."""
        norm = ticker.upper().strip()
        quote = self._quotes.get(norm)
        if quote is None:
            return {
                "ticker": norm,
                "error": f"No market quote available for ticker '{norm}' in offline fixture.",
                "available_tickers": sorted(self._quotes.keys()),
            }
        return {
            "ticker": norm,
            "company_name": quote.get("company_name", norm),
            "price": quote["price"],
            "prev_close": quote["prev_close"],
            "daily_change_pct": quote["daily_change_pct"],
            "volume": quote["volume"],
            "avg_volume_20d": quote["avg_volume_20d"],
            "volume_zscore": quote["volume_zscore"],
            "pe_ratio": quote.get("pe_ratio", 0.0),
            "updated_at": quote.get("updated_at"),
            "source": "offline_fixture",
        }

    def get_technical_indicators(
        self,
        ticker: str,
        indicators: list[str] | None = None,
    ) -> dict[str, Any]:
        """Return requested technical indicators (RSI, MA20, MA50, MA200, volume_zscore)."""
        norm = ticker.upper().strip()
        quote = self._quotes.get(norm)
        if quote is None:
            return {
                "ticker": norm,
                "error": f"No technical data available for ticker '{norm}'.",
            }
        available = {
            "RSI": quote.get("rsi_14", 50.0),
            "RSI_14": quote.get("rsi_14", 50.0),
            "MA20": quote.get("ma20", 0.0),
            "MA50": quote.get("ma50", 0.0),
            "MA200": quote.get("ma200", 0.0),
            "VOLUME_ZSCORE": quote.get("volume_zscore", 0.0),
            "P/E": quote.get("pe_ratio", 0.0),
        }
        requested = [i.upper().strip() for i in (indicators or ["RSI", "MA20", "MA50", "MA200", "VOLUME_ZSCORE"])]
        selected: dict[str, Any] = {}
        for key in requested:
            if key in available:
                selected[key] = available[key]
            elif key == "VOL_Z":
                selected[key] = available["VOLUME_ZSCORE"]
        return {
            "ticker": norm,
            "price": quote["price"],
            "indicators": selected,
            "trend_signal": (
                "above_ma50_and_ma200"
                if quote["price"] > quote["ma50"] > quote["ma200"]
                else "below_ma50"
                if quote["price"] < quote["ma50"]
                else "mixed_consolidation"
            ),
            "updated_at": quote.get("updated_at"),
        }

    async def search_financial_news(
        self,
        query: str,
        ticker: str | None = None,
        lookback_hours: int = 24,
        as_of_date: str | None = None,
    ) -> dict[str, Any]:
        """Route query through the Time-Aware Hybrid RAG pipeline."""
        req = QueryRequest(
            query=query,
            ticker=ticker,
            lookback_hours=lookback_hours,
            as_of_date=as_of_date,
        )
        resp = await self.services.execute_rag_query(req)
        return resp.model_dump(mode="json")

    def detect_divergence(
        self,
        ticker: str,
        lookback_hours: int = 24,
        as_of_date: str | None = None,
    ) -> dict[str, Any]:
        """Cross-reference narrative drift with price action & volume z-score."""
        norm = ticker.upper().strip()
        quote = self._quotes.get(norm)
        if quote is None:
            return {"ticker": norm, "error": f"No quote data for '{norm}'."}
        as_of_dt = parse_as_of_datetime(as_of_date)
        result = self.services.build_divergence_report(norm, quote, as_of_date=as_of_dt)
        out = result.model_dump(mode="json")
        out["lookback_hours"] = lookback_hours
        return out

    def create_research_alert(
        self,
        ticker: str,
        condition: str,
        rationale: str,
    ) -> dict[str, Any]:
        """Store a pending human-in-the-loop approval instead of executing immediately."""
        record = self.services.approval_store.create_pending(
            action_type="research_alert",
            ticker=ticker,
            condition=condition,
            rationale=rationale,
            severity=0.60,
            payload={"ticker": ticker.upper(), "condition": condition, "rationale": rationale},
        )
        return {
            "approval_id": record.approval_id,
            "status": record.status,
            "executed": False,
            "message": "Alert queued for human-in-the-loop approval. Call POST /approve/{approval_id} to execute.",
            "record": record.model_dump(mode="json"),
        }

    def get_watchlist_resource(self) -> dict[str, Any]:
        return {
            "watchlist": self.services.drift_detector.get_watchlist(),
            "supply_chain_edges": len(self.services.drift_detector.edges),
        }

    def build_daily_analyst_prompt(self, ticker: str) -> str:
        norm = ticker.upper().strip()
        quote = self.get_market_quote(norm)
        tech = self.get_technical_indicators(norm, ["RSI", "MA20", "MA50", "MA200", "VOLUME_ZSCORE"])
        drift = self.services.drift_detector.analyze_ticker(norm)
        recent = self.services.retriever.get_recent_chunks(tickers=[norm], limit=5)
        news_bullets = "\n".join(
            f"- [{c.publisher} | {norm} | {c.event_time.strftime('%Y-%m-%d')}] {c.headline}"
            for c in recent
        ) or "- No recent articles indexed."

        return (
            f"Produce an institutional daily analyst brief for {norm}.\n\n"
            f"## Market Quote\n{json.dumps(quote, indent=2)}\n\n"
            f"## Technical Indicators\n{json.dumps(tech, indent=2)}\n\n"
            f"## Narrative Drift Summary\n"
            f"- Baseline Hedging: {drift.baseline_hedging_avg:.2f}\n"
            f"- Latest Hedging: {drift.latest_hedging_avg:.2f}\n"
            f"- Hedging Delta: {drift.hedging_delta:+.2f}\n"
            f"- Dominant Direction: {drift.dominant_direction}\n"
            f"- Contradictions: {len(drift.contradictions)}\n"
            f"- Upstream Ripple Alerts: {len(drift.ripple_alerts)}\n\n"
            f"## Recent Evidence\n{news_bullets}\n\n"
            "Requirements: Cite every factual statement inline as [source | ticker | YYYY-MM-DD], "
            "highlight any price-vs-narrative divergence, and define a falsifiable invalidation trigger."
        )

    def get_trending_news_analysis(self, topic_or_ticker: str = "markets", limit: int = 5) -> dict[str, Any]:
        """Fetch trending RSS headlines and rank them with the 3-gate Hype vs. Reality Analyzer."""
        resp = self.services.get_trending_analysis(topic=topic_or_ticker, limit=limit)
        return resp.model_dump(mode="json")

    async def deep_research_claim(self, claim: str, ticker: str | None = None) -> dict[str, Any]:
        """Fact-check a user-submitted market claim via free Web RAG + Hybrid RAG + 3-gate analysis."""
        req = ResearchRequest(claim=claim, ticker=ticker)
        resp = await self.services.research_claim(req)
        return resp.model_dump(mode="json")
