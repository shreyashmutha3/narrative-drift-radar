"""Shared application service container wiring pipelines, RAG, brief generator, and MCP tools."""

from __future__ import annotations

import re
import time
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any

from app.config import Settings, get_settings
from app.connectors.market_data import UnifiedMarketDataConnector
from app.connectors.news_rss import GoogleNewsRSSConnector
from app.connectors.web_rag import WebFactCheckConnector
from app.core.cache import SQLiteTTLCache
from app.core.logger import get_telemetry, log_event, get_logger, new_trace_id
from app.core.schemas import (
    Citation,
    DailyMarketBrief,
    DivergenceResult,
    QueryRequest,
    QueryResponse,
    ResearchRequest,
    ResearchResponse,
    TickerAnalysisResponse,
    TrendingAnalysisResponse,
)
from app.generation.adversarial_brief import AdversarialBriefGenerator
from app.generation.llm_client import LLMClient
from app.generation.prompts import SYSTEM_RAG_PROMPT
from app.guardrails.validator import build_refusal_response, validate_query_input
from app.mcp_server.approval_store import ApprovalStore
from app.pipelines.claim_extractor import ClaimLedger
from app.pipelines.drift_detector import DriftDetector
from app.pipelines.market_news import MarketNewsPipeline, load_articles_from_json
from app.pipelines.reality_analyzer import RealityAnalyzer
from app.retrieval.hybrid import HybridRetriever
from app.retrieval.time_parser import extract_tickers, parse_as_of_datetime, parse_query_filters

logger = get_logger(__name__)


class PlatformServices:
    """Central service registry shared by FastAPI routes, FastMCP server, and eval harness."""

    def __init__(self, settings: Settings | None = None, auto_bootstrap: bool = False) -> None:
        self.settings = settings or get_settings()
        self.ledger = ClaimLedger(self.settings.claims_db_path)
        self.drift_detector = DriftDetector(
            ledger=self.ledger,
            supply_chain_path=self.settings.supply_chain_path,
            hedging_alert_threshold=self.settings.hedging_drift_alert_threshold,
        )
        self.retriever = HybridRetriever(
            persist_dir=self.settings.chroma_persist_dir,
            collection_name=self.settings.chroma_collection,
            vector_backend=self.settings.vector_backend,
            use_mock_reranker=self.settings.use_mock_reranker,
            reranker_model=self.settings.reranker_model,
            rrf_k=self.settings.rrf_k,
            recency_half_life_hours=self.settings.recency_half_life_hours,
        )
        self.news_pipeline = MarketNewsPipeline(
            ledger=self.ledger,
            indexer=self.retriever,
            drift_detector=self.drift_detector,
            default_now_fn=self.settings.get_now,
        )
        self.llm_client = LLMClient(
            provider=self.settings.llm_provider,
            model=self.settings.llm_model,
            openai_api_key=self.settings.openai_api_key,
            gemini_api_key=self.settings.gemini_api_key,
            anthropic_api_key=self.settings.anthropic_api_key,
            temperature=self.settings.llm_temperature,
            max_tokens=self.settings.llm_max_tokens,
        )
        self.brief_generator = AdversarialBriefGenerator(
            retriever=self.retriever,
            drift_detector=self.drift_detector,
            llm_client=self.llm_client,
            cache_path=self.settings.brief_cache_path,
        )
        self.approval_store = ApprovalStore(self.settings.approvals_db_path)

        # Free live-data layer (strictly gated by LIVE_DATA_ENABLED with SQLite TTL cache & offline fallback)
        self.cache = SQLiteTTLCache(
            db_path=self.settings.cache_db_path,
            default_ttl_seconds=self.settings.cache_ttl_seconds,
        )
        self.rss_connector = GoogleNewsRSSConnector(
            cache=self.cache,
            live_enabled=self.settings.live_data_enabled,
            cache_ttl_seconds=self.settings.news_cache_ttl_seconds,
            default_region=self.settings.default_market_region,
            sample_news_path=self.settings.sample_news_path,
        )
        self.market_data = UnifiedMarketDataConnector(
            cache=self.cache,
            live_enabled=self.settings.live_data_enabled,
            finnhub_api_key=self.settings.finnhub_api_key,
            twelvedata_api_key=self.settings.twelvedata_api_key,
            sample_quotes_path=self.settings.sample_quotes_path,
            cache_ttl_seconds=self.settings.cache_ttl_seconds,
        )
        self.web_fact_checker = WebFactCheckConnector(
            cache=self.cache,
            live_enabled=self.settings.live_data_enabled,
            cache_ttl_seconds=self.settings.news_cache_ttl_seconds,
        )
        self.reality_analyzer = RealityAnalyzer(
            retriever=self.retriever,
            market_data=self.market_data,
            web_fact_checker=self.web_fact_checker,
        )

        if auto_bootstrap:
            self.bootstrap_if_empty()

    def bootstrap_if_empty(self) -> None:
        """Idempotently load sample financial news fixtures when starting on a clean store."""
        if self.retriever.count_chunks() == 0 and self.settings.sample_news_path.exists():
            articles = load_articles_from_json(self.settings.sample_news_path)
            self.news_pipeline.ingest(articles, trace_id="bootstrap")
            log_event(logger, "bootstrapped_sample_fixtures", count=len(articles))

    async def execute_rag_query(self, req: QueryRequest, trace_id: str | None = None) -> QueryResponse:
        """Run full guarded, bi-temporal, hybrid RAG query pipeline."""
        snap = get_telemetry()
        tid = trace_id or snap.trace_id or new_trace_id()
        now = self.settings.get_now()

        # 1. Input guardrail check (empty, oversized, prompt injection)
        guard = validate_query_input(req.query, max_length=self.settings.max_query_length)
        if not guard.allowed:
            snap.guardrail_status = "blocked"
            return build_refusal_response(
                reason=guard.reason or "Input rejected by guardrail.",
                time_window_used="none",
                as_of_date=req.as_of_date,
                trace_id=tid,
                guardrail_status="blocked",
            )

        # 2. Deterministic temporal & ticker parsing (hard metadata filters)
        parsed = parse_query_filters(
            query=req.query,
            now=now,
            explicit_ticker=req.ticker,
            explicit_lookback_hours=req.lookback_hours,
            explicit_as_of_date=req.as_of_date,
        )
        as_of_str = parsed.as_of_date.strftime("%Y-%m-%d") if parsed.as_of_date else None

        # 3. Hybrid retrieval + RRF + recency decay + cross-encoder reranking
        t0 = time.perf_counter()
        results = self.retriever.retrieve(
            parsed=parsed,
            reference_now=now,
            top_k_candidates=self.settings.top_k_candidates,
            top_k_final=min(req.top_k, self.settings.top_k_final),
        )
        ret_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        snap.retrieval_latency_ms = round(snap.retrieval_latency_ms + ret_ms, 2)

        top_score = results[0].final_score if results else 0.0
        if not results or top_score < self.settings.confidence_threshold:
            snap.guardrail_status = "low_confidence_refusal"
            return build_refusal_response(
                reason=(
                    f"No chunks matched filters ({parsed.time_window_label})."
                    if not results
                    else f"Top reranked confidence ({top_score:.3f}) below cutoff ({self.settings.confidence_threshold:.2f})."
                ),
                time_window_used=parsed.time_window_label,
                as_of_date=as_of_str,
                trace_id=tid,
                guardrail_status="low_confidence_refusal",
                confidence=top_score,
                retrieval_latency_ms=ret_ms,
            )

        # 4. Build citations & drift context strictly as of parsed.as_of_date
        citations: list[Citation] = []
        seen_hashes: set[str] = set()
        evidence_lines: list[str] = []
        for item in results:
            cit = Citation.from_chunk(item.chunk)
            if item.chunk.source_hash not in seen_hashes:
                citations.append(cit)
                seen_hashes.add(item.chunk.source_hash)
            clean_text = re.sub(r"\s+", " ", item.chunk.text).strip()
            evidence_lines.append(f"{cit.formatted} :: {clean_text}")

        drift_report = None
        drift_context_str = "None"
        if parsed.tickers:
            primary_ticker = parsed.tickers[0]
            drift_report = self.drift_detector.analyze_ticker(
                primary_ticker,
                as_of_date=parsed.as_of_date,
            )
            parts = [
                f"{primary_ticker} hedging_delta={drift_report.hedging_delta:+.2f} "
                f"(baseline={drift_report.baseline_hedging_avg:.2f}, latest={drift_report.latest_hedging_avg:.2f}, "
                f"direction={drift_report.dominant_direction})"
            ]
            if drift_report.contradictions:
                parts.append(f"{len(drift_report.contradictions)} thesis contradiction(s) flagged")
            if drift_report.ripple_alerts:
                suppliers = ", ".join(sorted({r.supplier for r in drift_report.ripple_alerts}))
                parts.append(f"upstream ripple alert(s) from {suppliers}")
            drift_context_str = "; ".join(parts)

        user_prompt = (
            f"QUESTION: {req.query}\n"
            f"TIME_WINDOW: {parsed.time_window_label}\n"
            f"DRIFT_CONTEXT: {drift_context_str}\n"
            f"EVIDENCE:\n" + "\n".join(evidence_lines)
        )

        # 5. LLM generation
        answer, usage = await self.llm_client.generate(SYSTEM_RAG_PROMPT, user_prompt)
        snap.guardrail_status = "passed"

        return QueryResponse(
            answer=answer,
            citations=citations,
            time_window_used=parsed.time_window_label,
            as_of_date=as_of_str,
            confidence=round(min(0.99, top_score), 4),
            refusal_reason=None,
            trace_id=tid,
            drift_summary=drift_report,
            retrieval_latency_ms=ret_ms,
            llm_latency_ms=usage.latency_ms,
            prompt_tokens=usage.prompt_tokens,
            completion_tokens=usage.completion_tokens,
            estimated_cost_usd=usage.estimated_cost_usd,
            guardrail_status="passed",
        )

    async def get_or_generate_latest_brief(
        self,
        refresh: bool = False,
        as_of_date: str | None = None,
        trace_id: str = "",
    ) -> DailyMarketBrief:
        """Return cached brief unless refresh or custom as_of_date is requested."""
        if not refresh and not as_of_date:
            cached = self.brief_generator.load_cached()
            if cached is not None:
                return cached
        as_of_dt = parse_as_of_datetime(as_of_date)
        return await self.brief_generator.generate_brief(as_of_date=as_of_dt, trace_id=trace_id, persist=(as_of_date is None))

    def build_divergence_report(
        self,
        ticker: str,
        quote_data: dict[str, Any],
        as_of_date: datetime | None = None,
    ) -> DivergenceResult:
        """Classify price-vs-narrative divergence and auto-queue approval when severity exceeds threshold."""
        norm = ticker.upper().strip()
        drift = self.drift_detector.analyze_ticker(norm, as_of_date=as_of_date)
        daily_pct = float(quote_data.get("daily_change_pct", 0.0))
        vol_z = float(quote_data.get("volume_zscore", 0.0))
        h_delta = drift.hedging_delta
        direction = drift.dominant_direction

        # Narrative negativity proxy: bearish/hedged or strong positive hedging_delta
        narrative_negative = direction == "bearish" or h_delta >= 0.25
        narrative_positive = direction == "bullish" and h_delta <= 0.15

        # Divergence classification rules
        if (narrative_negative and daily_pct >= 1.5 and vol_z >= 1.8) or (
            narrative_positive and daily_pct <= -1.5 and vol_z >= 1.8
        ):
            classification = "unpriced_anomaly"
            severity = min(1.0, round(0.55 + abs(daily_pct) * 0.05 + max(0.0, vol_z - 1.5) * 0.12 + max(0.0, h_delta) * 0.25, 3))
            rationale = (
                f"Unpriced anomaly on {norm}: narrative is {direction} (hedging_delta={h_delta:+.2f}), "
                f"yet price moved {daily_pct:+.2f}% on elevated volume (z={vol_z:.2f})."
            )
        elif (narrative_negative and daily_pct >= -0.6 and vol_z < 1.8) or (
            narrative_positive and daily_pct <= 0.6 and vol_z < 1.8
        ):
            classification = "priced_in_absorption"
            severity = min(1.0, round(0.32 + abs(h_delta) * 0.28 + max(0.0, vol_z - 0.5) * 0.08, 3))
            rationale = (
                f"Priced-in absorption on {norm}: {direction} narrative (hedging_delta={h_delta:+.2f}) "
                f"met muted price response ({daily_pct:+.2f}%) and contained volume (z={vol_z:.2f})."
            )
        else:
            classification = "confirmed"
            severity = min(1.0, round(0.20 + abs(daily_pct) * 0.04, 3))
            rationale = (
                f"Confirmed move on {norm}: price ({daily_pct:+.2f}%, vol_z={vol_z:.2f}) aligns with "
                f"{direction} narrative (hedging_delta={h_delta:+.2f})."
            )

        auto_approval_id: str | None = None
        if (
            classification == "unpriced_anomaly"
            and severity >= self.settings.divergence_auto_approve_severity
        ):
            condition_key = f"unpriced_anomaly|severity>={severity:.2f}|vol_z={vol_z:.2f}"
            existing = self.approval_store.find_pending(
                action_type="divergence_risk_alert",
                ticker=norm,
                condition=condition_key,
            )
            if existing is not None:
                auto_approval_id = existing.approval_id
            else:
                pending = self.approval_store.create_pending(
                    action_type="divergence_risk_alert",
                    ticker=norm,
                    condition=condition_key,
                    rationale=rationale,
                    severity=severity,
                    payload={
                        "classification": classification,
                        "daily_change_pct": daily_pct,
                        "volume_zscore": vol_z,
                        "hedging_delta": h_delta,
                        "narrative_direction": direction,
                    },
                )
                auto_approval_id = pending.approval_id

        return DivergenceResult(
            ticker=norm,
            classification=classification,
            severity=severity,
            narrative_direction=direction,
            hedging_delta=h_delta,
            daily_change_pct=daily_pct,
            volume_zscore=vol_z,
            rationale=rationale,
            auto_queued_approval_id=auto_approval_id,
            as_of_date=as_of_date.strftime("%Y-%m-%d") if as_of_date else None,
        )

    def get_trending_analysis(
        self,
        topic: str = "markets",
        limit: int = 10,
        region: str | None = None,
        trace_id: str | None = None,
    ) -> TrendingAnalysisResponse:
        """Fetch trending RSS headlines (or offline fixtures), ingest idempotently, and run 3-gate ranking."""
        tid = trace_id or get_telemetry().trace_id or new_trace_id()
        articles, src_tag = self.rss_connector.fetch_headlines(
            topic_or_ticker=topic,
            limit=limit,
            region=region,
        )
        live_used = src_tag in ("google_news_rss", "cache:google_news_rss")
        if live_used and articles:
            # Persist fresh live items idempotently into bi-temporal ledger & hybrid index
            self.news_pipeline.ingest(articles, trace_id=tid)

        ranked = self.reality_analyzer.analyze_articles(
            articles=articles,
            # RSS items already carry live publisher & link; keep /trending fast (1-3s)
            # and reserve deep Web RAG for POST /research and GET /analyze/{ticker}.
            use_web_search=False,
            reference_now=self.settings.get_now(),
        )
        return TrendingAnalysisResponse(
            topic=topic,
            count=len(ranked),
            live_data_used=live_used,
            items=ranked,
            fetched_at=datetime.now(timezone.utc),
            trace_id=tid,
        )

    def analyze_ticker_live(
        self,
        ticker: str,
        trace_id: str | None = None,
    ) -> TickerAnalysisResponse:
        """Run unified quote + technicals + recent news verification + drift + divergence check."""
        tid = trace_id or get_telemetry().trace_id or new_trace_id()
        norm = ticker.upper().strip()
        quote_data = self.market_data.get_quote_and_technicals(norm)
        source_used = str(quote_data.get("source", "offline_fixture"))

        # Route RSS region automatically based on exchange suffix when analyzing global stocks
        auto_region = None
        if norm.endswith((".NS", ".BO")):
            auto_region = "IN"
        elif norm.endswith(".L"):
            auto_region = "GB"
        elif norm.endswith((".DE", ".F", ".PA", ".AS", ".MI", ".MC")):
            auto_region = "EU"

        rss_query = str(quote_data.get("company_name") or norm) if quote_data.get("resolved_from") else norm
        articles, rss_src = self.rss_connector.fetch_headlines(
            topic_or_ticker=rss_query,
            limit=8,
            region=auto_region,
        )
        if rss_src in ("google_news_rss", "cache:google_news_rss") and articles:
            # Always anchor fetched RSS headlines to the exact canonical ticker being analyzed
            # so /tone-history, /intel, and /chart find them reliably for ANY global stock.
            tagged_articles = []
            for a in articles:
                existing = [t.upper() for t in a.tickers]
                if norm not in existing:
                    a = a.model_copy(update={"tickers": [norm] + [t for t in existing if t != "MKT"][:4]})
                tagged_articles.append(a)
            self.news_pipeline.ingest(tagged_articles, trace_id=tid)

        drift = self.drift_detector.analyze_ticker(norm)
        divergence = (
            self.build_divergence_report(norm, quote_data)
            if "error" not in quote_data
            else None
        )

        lead = articles[0] if articles else None
        reality = self.reality_analyzer.analyze_headline(
            headline=lead.headline if lead else f"{norm} recent market activity and narrative posture",
            body=lead.body if lead else "",
            ticker=norm,
            publisher=lead.publisher if lead else ("unavailable" if "error" in quote_data else source_used),
            url=lead.url if lead else None,
            doc_type=lead.doc_type if lead else "news",
            event_time=lead.event_time if lead else self.settings.get_now(),
            use_web_search=self.settings.live_data_enabled,
            reference_now=self.settings.get_now(),
        )

        technicals = {
            "rsi_14": quote_data.get("rsi_14"),
            "ma20": quote_data.get("ma20"),
            "ma50": quote_data.get("ma50"),
            "ma200": quote_data.get("ma200"),
            "volume_ratio": quote_data.get("volume_ratio"),
            "volume_zscore": quote_data.get("volume_zscore"),
        }
        recent_serialized = [
            {
                "headline": a.headline,
                "publisher": a.publisher,
                "event_time": a.event_time.isoformat(),
                "url": a.url,
            }
            for a in articles[:5]
        ]

        return TickerAnalysisResponse(
            ticker=norm,
            quote=quote_data,
            technicals=technicals,
            drift_summary=drift,
            divergence=divergence,
            reality_check=reality,
            recent_news=recent_serialized,
            data_source=source_used,
            trace_id=tid,
        )

    async def research_claim(
        self,
        req: ResearchRequest,
        trace_id: str | None = None,
    ) -> ResearchResponse:
        """Fact-check any user-submitted market claim via free Web RAG + Hybrid RAG + 3-gate check."""
        tid = trace_id or get_telemetry().trace_id or new_trace_id()
        inferred = extract_tickers(req.claim, explicit_ticker=req.ticker)
        ticker = inferred[0] if inferred else (req.ticker.upper() if req.ticker else "MKT")

        # 0. Block prompt injections / empty / oversized claims before outbound web calls
        guard = validate_query_input(req.claim, max_length=self.settings.max_query_length)
        if not guard.allowed:
            return ResearchResponse(
                claim=req.claim,
                ticker=ticker,
                impact_verdict="NOISE_OR_HYPE",
                signal_vs_noise_score=0,
                primary_source_verified=False,
                supporting_urls=[],
                web_evidence=[],
                rag_answer=f"Request blocked by financial compliance guardrail: {guard.reason}",
                plain_english_explanation=f"Blocked before retrieval: {guard.reason}",
                citations=[],
                confidence=0.0,
                data_sources_used=[],
                trace_id=tid,
            )

        # 1. Free web fact-checking (ddgs -> Google News RSS fallback when live enabled)
        web_items, web_src = self.web_fact_checker.search_claim(
            req.claim,
            max_results=req.max_web_results,
        )

        # 2. Internal bi-temporal Hybrid RAG
        rag_resp = await self.execute_rag_query(
            QueryRequest(
                query=req.claim,
                ticker=ticker if ticker != "MKT" else None,
                lookback_hours=req.lookback_hours,
            ),
            trace_id=tid,
        )

        # 3. 3-Gate Reality Analyzer
        reality = self.reality_analyzer.analyze_headline(
            headline=req.claim,
            body=" ".join(f"{w.title}. {w.snippet}" for w in web_items[:4]),
            ticker=ticker if ticker != "MKT" else None,
            publisher="User Claim",
            use_web_search=False,  # already fetched above
            reference_now=self.settings.get_now(),
        )

        # Synthesize grounded live-web answer when local ChromaDB lacks context for the new query
        date_str = self.settings.get_now().strftime("%Y-%m-%d")
        rag_answer = rag_resp.answer
        confidence = rag_resp.confidence
        if rag_resp.guardrail_status == "low_confidence_refusal" and web_items:
            lines = [f"Based on {len(web_items)} live web/news source(s) matching your query:"]
            for w in web_items[:5]:
                tag = f"[{w.publisher} | {ticker} | {date_str}]"
                lines.append(f"- {w.title} {tag}")
            rag_answer = "\n".join(lines)
            confidence = round(0.82 if any(w.is_primary_source for w in web_items) else 0.68, 3)

        # Merge web verification into reality result
        supporting = list(dict.fromkeys([w.url for w in web_items] + reality.supporting_urls))
        verified = reality.primary_source_verified or any(w.is_primary_source for w in web_items)
        citations = list(
            dict.fromkeys(
                [c.formatted for c in rag_resp.citations]
                + [f"[{w.publisher} | {ticker} | {date_str}]" for w in web_items]
                + reality.citations
            )
        )
        sources = list(dict.fromkeys(reality.data_sources_used + ([web_src] if web_src != "offline_disabled" else [])))

        # Recompute verdict cleanly if live web sources verified the claim
        impact_verdict = reality.impact_verdict
        signal_score = reality.signal_vs_noise_score
        explanation = reality.plain_english_explanation
        if verified and impact_verdict == "NOISE_OR_HYPE":
            impact_verdict = "SHORT_TERM_SWING"
            signal_score = max(signal_score, 58)
            explanation = (
                f"What happened: Found {len(web_items)} live source(s) referencing '{req.claim}' "
                f"(including tier-1/primary reporting). {reality.price_reaction_summary} "
                "What would break the thesis: Lack of official filing confirmation or faded volume."
            )
        elif web_items and not verified and signal_score < 40:
            signal_score = max(signal_score, 42)
            explanation = (
                f"What happened: Found {len(web_items)} live news/web mention(s) for '{req.claim}', "
                f"but none from a verified regulator or tier-1 primary filing. "
                f"{reality.price_reaction_summary} "
                "What would break the thesis: Official company press release or exchange filing."
            )

        return ResearchResponse(
            claim=req.claim,
            ticker=ticker,
            impact_verdict=impact_verdict,
            signal_vs_noise_score=signal_score,
            primary_source_verified=verified,
            supporting_urls=supporting[:8],
            web_evidence=web_items,
            rag_answer=rag_answer,
            plain_english_explanation=explanation,
            citations=citations[:8],
            confidence=confidence,
            data_sources_used=sources,
            trace_id=tid,
        )

    def ensure_live_news_for_ticker(
        self,
        ticker: str,
        min_claims: int = 2,
        as_of_date: datetime | None = None,
        trace_id: str = "",
    ) -> list[Any]:
        """Return bi-temporal claims for ANY stock, auto-bootstrapping live RSS when online & unrestricted.

        Strictly skips live fetches when as_of_date is specified or LIVE_DATA_ENABLED=false
        so CI tests and point-in-time historical audits retain 0.0% leakage.
        """
        norm = ticker.upper().strip()
        claims = self.ledger.get_claims(entity=norm, as_of_date=as_of_date)

        # Fallback: also include legacy claims saved under bare stem (e.g. ADANIPOWER vs ADANIPOWER.NS)
        if not claims and "." in norm:
            stem = norm.split(".", 1)[0]
            if len(stem) >= 3:
                claims = self.ledger.get_claims(entity=stem, as_of_date=as_of_date)

        if len(claims) >= min_claims or as_of_date is not None or not self.settings.live_data_enabled:
            return claims

        # Auto-region for global stocks
        auto_region = None
        if norm.endswith((".NS", ".BO")):
            auto_region = "IN"
        elif norm.endswith(".L"):
            auto_region = "GB"
        elif norm.endswith((".DE", ".F", ".PA", ".AS", ".MI", ".MC")):
            auto_region = "EU"

        # Prefer human-friendly company name from quote cache/lookup for better RSS hits
        query_hint = norm
        try:
            q = self.market_data.get_quote_and_technicals(norm)
            cname = str(q.get("company_name") or "").strip()
            if cname and cname.upper() != norm:
                query_hint = cname
        except Exception:
            pass

        articles, src_tag = self.rss_connector.fetch_headlines(
            topic_or_ticker=query_hint,
            limit=8,
            region=auto_region,
        )
        if src_tag in ("google_news_rss", "cache:google_news_rss") and articles:
            tagged = []
            for a in articles:
                existing = [t.upper() for t in a.tickers]
                if norm not in existing:
                    a = a.model_copy(update={"tickers": [norm] + [t for t in existing if t != "MKT"][:4]})
                tagged.append(a)
            self.news_pipeline.ingest(tagged, trace_id=trace_id or "auto_rss")
            claims = self.ledger.get_claims(entity=norm, as_of_date=as_of_date)

        return claims


@lru_cache(maxsize=1)
def get_services() -> PlatformServices:
    """Return process-wide PlatformServices singleton."""
    return PlatformServices(settings=get_settings(), auto_bootstrap=True)
