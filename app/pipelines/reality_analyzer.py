"""3-Gate 'Hype vs. Reality' Impact Analyzer combining primary-source verification, market reaction, and fundamentals."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from app.connectors.market_data import UnifiedMarketDataConnector
from app.connectors.web_rag import WebFactCheckConnector, is_primary_source_url
from app.core.logger import get_telemetry
from app.core.schemas import (
    Citation,
    ImpactVerdict,
    MarketArticleInput,
    RealityAnalysisResult,
    WebEvidenceItem,
)
from app.pipelines.claim_extractor import (
    classify_claim_type,
    classify_direction,
    compute_hedging_score,
)
from app.retrieval.hybrid import HybridRetriever
from app.retrieval.time_parser import extract_tickers, parse_query_filters

PRIMARY_PUBLISHERS = (
    "reuters",
    "bloomberg",
    "wsj",
    "wall street journal",
    "financial times",
    "sec",
    "edgar",
    "cnbc",
    "associated press",
    "business wire",
    "pr newswire",
    "nikkei",
    "regulatory",
)

STRUCTURAL_TERMS = (
    "guidance", "cut", "cuts", "raised", "subpoena", "antitrust", "lawsuit",
    "litigation", "class-action", "earnings", "eps", "output", "yield",
    "defect", "acquisition", "merger", "dividend", "buyback", "bankruptcy",
    "restructuring", "capex", "backlog", "sell-out", "fda", "tariff",
    "export-license", "margin", "filing", "10-k", "10-q", "8-k",
)

HYPE_TERMS = (
    "rumor", "rumour", "speculation", "reportedly", "sources say", "unconfirmed",
    "viral", "meme", "buzz", "hype", "chatter", "social media", "reddit",
    "could soar", "to the moon", "skyrocket", "whisper", "anonymous post",
)

VERDICT_PRIORITY: dict[ImpactVerdict, int] = {
    "STRUCTURAL_CATALYST": 4,
    "UNPRICED_ANOMALY": 3,
    "SHORT_TERM_SWING": 2,
    "NOISE_OR_HYPE": 1,
}


def _is_primary_publisher(publisher: str, doc_type: str, url: str | None) -> bool:
    if doc_type in ("filing", "earnings_markdown", "earnings_pdf"):
        return True
    if url and is_primary_source_url(url):
        return True
    pub_lower = (publisher or "").lower()
    return any(p in pub_lower for p in PRIMARY_PUBLISHERS)


class RealityAnalyzer:
    """Evaluates any headline, ticker, or user claim across three institutional verification gates."""

    def __init__(
        self,
        retriever: HybridRetriever,
        market_data: UnifiedMarketDataConnector,
        web_fact_checker: WebFactCheckConnector,
    ) -> None:
        self.retriever = retriever
        self.market_data = market_data
        self.web_fact_checker = web_fact_checker

    def analyze_headline(
        self,
        headline: str,
        body: str = "",
        ticker: str | None = None,
        publisher: str = "Wire",
        url: str | None = None,
        doc_type: str = "news",
        event_time: datetime | None = None,
        use_web_search: bool = True,
        as_of_date: datetime | None = None,
        reference_now: datetime | None = None,
        max_web_results: int = 4,
    ) -> RealityAnalysisResult:
        """Run Gate 1 (Primary Source), Gate 2 (Price/Volume), and Gate 3 (Classification)."""
        snap = get_telemetry()
        now = reference_now or datetime.now(timezone.utc)
        ev_time = event_time or now
        ev_date_str = ev_time.astimezone(timezone.utc).strftime("%Y-%m-%d")

        combined_text = f"{headline}. {body}".strip()
        inferred_tickers = extract_tickers(combined_text, explicit_ticker=ticker)
        primary_ticker = inferred_tickers[0] if inferred_tickers else (ticker.upper() if ticker else "MKT")

        sources_used: list[str] = []
        supporting_urls: list[str] = []
        citations: list[str] = []
        seen_cites: set[str] = set()

        def add_cite(src: str, tkr: str, dt_str: str) -> None:
            tag = f"[{src} | {tkr} | {dt_str}]"
            if tag not in seen_cites:
                citations.append(tag)
                seen_cites.add(tag)

        # Cite input headline only when it comes from a real publisher (not raw user claims)
        if publisher and publisher.strip().lower() not in ("user claim", "unknown", "unavailable"):
            add_cite(publisher, primary_ticker, ev_date_str)
        if url:
            supporting_urls.append(url)

        # ------------------------------------------------------------------
        # Gate 1: Primary Source Verification (Hybrid RAG + Free Web RAG)
        # ------------------------------------------------------------------
        primary_verified = _is_primary_publisher(publisher, doc_type, url)

        parsed = parse_query_filters(
            query=headline,
            now=now,
            explicit_ticker=primary_ticker if primary_ticker != "MKT" else None,
            explicit_as_of_date=as_of_date.strftime("%Y-%m-%d") if as_of_date else None,
        )
        rag_hits = self.retriever.retrieve(parsed=parsed, reference_now=now, top_k_final=3)
        if rag_hits:
            sources_used.append("hybrid_rag")
            for hit in rag_hits:
                if hit.final_score >= 0.25:
                    cit = Citation.from_chunk(hit.chunk)
                    add_cite(cit.source, cit.ticker, cit.date)
                    if hit.chunk.url and hit.chunk.url not in supporting_urls:
                        supporting_urls.append(hit.chunk.url)
                    if _is_primary_publisher(hit.chunk.publisher, hit.chunk.doc_type, hit.chunk.url):
                        primary_verified = True

        web_items: list[WebEvidenceItem] = []
        if use_web_search:
            web_items, web_src = self.web_fact_checker.search_claim(
                f"{primary_ticker} {headline}" if primary_ticker != "MKT" else headline,
                max_results=max_web_results,
            )
            if web_src not in ("offline_disabled", "empty_query"):
                sources_used.append(web_src)
            for item in web_items:
                if item.url not in supporting_urls:
                    supporting_urls.append(item.url)
                if item.is_primary_source:
                    primary_verified = True
                    add_cite(item.publisher, primary_ticker, ev_date_str)

        # ------------------------------------------------------------------
        # Gate 2: Price & Volume Reality Check
        # ------------------------------------------------------------------
        quote_data: dict[str, Any] = {}
        daily_pct: float | None = None
        vol_ratio: float | None = None
        vol_z: float = 0.0

        if primary_ticker != "MKT":
            quote_data = self.market_data.get_quote_and_technicals(primary_ticker)
            if quote_data.get("source"):
                sources_used.append(str(quote_data["source"]))
            if "error" not in quote_data:
                daily_pct = float(quote_data.get("daily_change_pct", 0.0))
                vol_ratio = float(quote_data.get("volume_ratio", 1.0))
                vol_z = float(quote_data.get("volume_zscore", 0.0))

        if daily_pct is not None and vol_ratio is not None:
            price_summary = (
                f"{primary_ticker} moved {daily_pct:+.2f}% on {vol_ratio:.2f}x 20-day avg volume "
                f"(vol z-score={vol_z:.2f}, source={quote_data.get('source', 'unknown')})."
            )
        else:
            price_summary = f"No live or fixture price tape available for {primary_ticker}."

        # ------------------------------------------------------------------
        # Gate 3: Fundamental Classification & Signal-vs-Noise Score
        # ------------------------------------------------------------------
        lower = combined_text.lower()
        hedging_score = compute_hedging_score(combined_text)
        direction = classify_direction(combined_text, hedging_score)
        claim_type = classify_claim_type(combined_text)

        structural_hits = sum(1 for term in STRUCTURAL_TERMS if term in lower)
        hype_hits = sum(1 for term in HYPE_TERMS if term in lower)
        is_official_filing = doc_type in ("filing", "earnings_markdown", "earnings_pdf")

        # Score Gate 1 (0..40)
        g1_score = 32 if primary_verified else 10
        if is_official_filing:
            g1_score = 40
        elif primary_verified and len(supporting_urls) >= 2:
            g1_score = 38

        # Score Gate 2 (0..35)
        g2_score = 12
        if daily_pct is not None and vol_ratio is not None:
            move_pts = min(18.0, abs(daily_pct) * 4.0)
            vol_pts = min(17.0, max(0.0, (vol_ratio - 0.7) * 12.0))
            g2_score = int(round(move_pts + vol_pts))

        # Score Gate 3 (0..25)
        g3_score = min(25, structural_hits * 6 + (6 if claim_type in ("litigation", "guidance", "supply_chain") else 0))
        g3_score = max(0, g3_score - hype_hits * 10)

        signal_score = max(0, min(100, int(g1_score + g2_score + g3_score)))

        # Determine ImpactVerdict
        abs_move = abs(daily_pct) if daily_pct is not None else 0.0
        eff_vol = vol_ratio if vol_ratio is not None else 1.0
        narrative_negative = direction == "bearish" or any(
            w in lower for w in ("cut", "subpoena", "lawsuit", "bottleneck", "defect", "delay", "warn")
        )
        narrative_positive = direction == "bullish" and not narrative_negative

        if daily_pct is None and vol_ratio is None and not primary_verified and len(rag_hits) == 0:
            verdict: ImpactVerdict = "NOISE_OR_HYPE"
            signal_score = min(signal_score, 20)
        elif hype_hits >= 1 and not primary_verified:
            verdict = "NOISE_OR_HYPE"
            signal_score = min(signal_score, 32)
        elif primary_verified and (
            (narrative_negative and (daily_pct or 0.0) >= 1.5 and (eff_vol >= 1.4 or vol_z >= 1.8))
            or (narrative_positive and (daily_pct or 0.0) <= -1.5 and (eff_vol >= 1.4 or vol_z >= 1.8))
        ):
            verdict = "UNPRICED_ANOMALY"
        elif primary_verified and (
            (structural_hits >= 2 and (abs_move >= 1.5 or eff_vol >= 1.4 or is_official_filing))
            or (structural_hits >= 1 and is_official_filing and abs_move >= 1.0)
        ):
            verdict = "STRUCTURAL_CATALYST"
        elif not primary_verified and abs_move < 1.0 and eff_vol < 1.3:
            verdict = "NOISE_OR_HYPE"
            signal_score = min(signal_score, 39)
        elif primary_verified or abs_move >= 1.5 or eff_vol >= 1.4:
            verdict = "SHORT_TERM_SWING"
        else:
            verdict = "NOISE_OR_HYPE"
            signal_score = min(signal_score, 42)

        # Plain-English 3-part institutional explanation
        what_happened = f"What happened: {headline.strip()} ({claim_type.replace('_', ' ')}, tone={direction}, hedging={hedging_score:.2f})."
        if verdict == "STRUCTURAL_CATALYST":
            why_cares = (
                f"Why the market cares: Primary sources verify a material fundamental catalyst; "
                f"{price_summary} Signal-vs-noise is {signal_score}/100."
            )
            breaks = (
                f"What would break the thesis: A subsequent primary filing or management update reversing "
                f"this {claim_type.replace('_', ' ')} outlook or fading volume below 1.0x 20-day average."
            )
        elif verdict == "UNPRICED_ANOMALY":
            why_cares = (
                f"Why the market cares: Verified {direction} news contradicts the tape — {price_summary} "
                f"This signals potential mispricing, short covering, or unannounced counter-flow."
            )
            breaks = (
                f"What would break the thesis: Price repricing in alignment with the verified {direction} "
                f"catalyst or an official clarification resolving the contradiction."
            )
        elif verdict == "SHORT_TERM_SWING":
            why_cares = (
                f"Why the market cares: Headline drives near-term positioning without full structural confirmation. "
                f"{price_summary}"
            )
            breaks = (
                "What would break the thesis: An SEC/regulatory filing confirming lasting margin or demand impact "
                "(upgrading to structural) or rapid mean reversion within 3 trading sessions."
            )
        else:
            why_cares = (
                f"Why the market doesn't care yet: Unverified secondary chatter lacking primary filing backing. "
                f"{price_summary}"
            )
            breaks = (
                "What would break the thesis: Official company press release, exchange filing, or tier-1 wire "
                "corroboration accompanied by >1.5x average volume."
            )

        explanation = f"{what_happened} {why_cares} {breaks}"

        return RealityAnalysisResult(
            headline=headline.strip(),
            ticker=primary_ticker,
            impact_verdict=verdict,
            signal_vs_noise_score=signal_score,
            primary_source_verified=primary_verified,
            supporting_urls=supporting_urls[:6],
            price_reaction_summary=price_summary,
            daily_change_pct=daily_pct,
            volume_ratio=vol_ratio,
            plain_english_explanation=explanation,
            citations=citations[:6],
            data_sources_used=list(dict.fromkeys(sources_used)),
            as_of_date=as_of_date.strftime("%Y-%m-%d") if as_of_date else None,
            trace_id=snap.trace_id,
        )

    def analyze_articles(
        self,
        articles: list[MarketArticleInput],
        use_web_search: bool = False,
        reference_now: datetime | None = None,
    ) -> list[RealityAnalysisResult]:
        """Score and rank multiple headlines with real catalysts ahead of noise/hype."""
        results = [
            self.analyze_headline(
                headline=a.headline,
                body=a.body,
                ticker=a.tickers[0] if a.tickers else None,
                publisher=a.publisher,
                url=a.url,
                doc_type=a.doc_type,
                event_time=a.event_time,
                use_web_search=use_web_search,
                reference_now=reference_now,
            )
            for a in articles
        ]
        results.sort(
            key=lambda r: (VERDICT_PRIORITY.get(r.impact_verdict, 0), r.signal_vs_noise_score),
            reverse=True,
        )
        return results
