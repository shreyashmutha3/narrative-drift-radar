"""Adversarial Bull / Bear daily market brief generator with strict citation verifier."""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from app.core.logger import get_logger, log_event
from app.core.schemas import (
    BriefThesisPoint,
    ChunkRecord,
    Citation,
    DailyMarketBrief,
)
from app.generation.llm_client import LLMClient
from app.generation.prompts import BEAR_ANALYST_PROMPT, BULL_ANALYST_PROMPT
from app.pipelines.drift_detector import DriftDetector
from app.retrieval.hybrid import HybridRetriever

logger = get_logger(__name__)

CITATION_REGEX = re.compile(r"\[([^\[\]|]+?)\s*\|\s*([^\[\]|]+?)\s*\|\s*(\d{4}-\d{2}-\d{2})\]")


def _format_evidence_block(chunks: list[ChunkRecord]) -> tuple[str, dict[str, Citation]]:
    lines: list[str] = []
    allowed: dict[str, Citation] = {}
    for c in chunks:
        cit = Citation.from_chunk(c)
        # Normalize spaces around pipes for exact verification
        allowed[cit.formatted] = cit
        snippet = re.sub(r"\s+", " ", c.text).strip()
        lines.append(f"{cit.formatted} :: {snippet}")
    return "\n".join(lines), allowed


def _verify_pass_output(
    raw_output: str,
    allowed_citations: dict[str, Citation],
    base_confidence: float = 0.78,
) -> tuple[list[BriefThesisPoint], int]:
    """Verifier: drop every claim missing an exact verified [source | ticker | YYYY-MM-DD] tag."""
    verified: list[BriefThesisPoint] = []
    dropped = 0

    for line in raw_output.splitlines():
        cleaned = line.strip().lstrip("-*•").strip()
        if not cleaned or len(cleaned) < 12:
            continue
        matches = list(CITATION_REGEX.finditer(cleaned))
        if not matches:
            dropped += 1
            continue

        # Normalize tag whitespace and validate against retrieved evidence whitelist
        matched_cit: Citation | None = None
        for m in matches:
            norm_tag = f"[{m.group(1).strip()} | {m.group(2).strip().upper()} | {m.group(3).strip()}]"
            if norm_tag in allowed_citations:
                matched_cit = allowed_citations[norm_tag]
                break

        if matched_cit is None:
            dropped += 1
            continue

        claim_text = CITATION_REGEX.sub("", cleaned).strip(" :-—")
        if not claim_text:
            dropped += 1
            continue

        verified.append(
            BriefThesisPoint(
                claim=claim_text,
                citation=matched_cit.formatted,
                ticker=matched_cit.ticker,
                event_date=matched_cit.date,
                source=matched_cit.source,
                confidence=round(base_confidence, 3),
            )
        )

    return verified, dropped


class AdversarialBriefGenerator:
    """Runs parallel Bull and Bear read-only passes and strictly verifies citations."""

    def __init__(
        self,
        retriever: HybridRetriever,
        drift_detector: DriftDetector,
        llm_client: LLMClient,
        cache_path: Path | str,
    ) -> None:
        self.retriever = retriever
        self.drift_detector = drift_detector
        self.llm_client = llm_client
        self.cache_path = Path(cache_path)

    async def generate_brief(
        self,
        tickers: list[str] | None = None,
        as_of_date: datetime | None = None,
        trace_id: str = "",
        persist: bool = True,
    ) -> DailyMarketBrief:
        """Generate and optionally cache a verified Adversarial Daily Market Brief."""
        target_tickers = [t.upper() for t in tickers] if tickers else self.drift_detector.get_watchlist_tickers()
        chunks = self.retriever.get_recent_chunks(tickers=target_tickers, as_of_date=as_of_date, limit=24)

        evidence_block, allowed_citations = _format_evidence_block(chunks)
        contradictions, ripples = self.drift_detector.analyze_watchlist(as_of_date=as_of_date)
        if tickers:
            tset = set(target_tickers)
            contradictions = [c for c in contradictions if c.entity in tset]
            ripples = [r for r in ripples if r.downstream_ticker in tset or r.supplier in tset]

        if not chunks:
            brief = DailyMarketBrief(
                brief_id=f"brf_{uuid.uuid4().hex[:12]}",
                generated_at=datetime.now(timezone.utc),
                as_of_date=as_of_date.strftime("%Y-%m-%d") if as_of_date else None,
                tickers_covered=target_tickers,
                executive_summary="Insufficient recent market context to generate an adversarial brief.",
                bull_case=[],
                bear_case=[],
                dropped_unverified_claims=0,
                contradictions_found=contradictions,
                ripple_alerts=ripples,
                conviction_score=0.0,
                invalidation_trigger="Ingest recent market news or earnings filings before evaluating conviction.",
                trace_id=trace_id,
            )
            if persist:
                self._save_cache(brief)
            return brief

        user_prompt = (
            f"TICKERS: {', '.join(target_tickers)}\n"
            f"CONTRADICTIONS_COUNT: {len(contradictions)}\n"
            f"RIPPLE_ALERTS_COUNT: {len(ripples)}\n"
            f"EVIDENCE:\n{evidence_block}\n"
        )

        # Two parallel read-only passes
        (bull_raw, _), (bear_raw, _) = await asyncio.gather(
            self.llm_client.generate(BULL_ANALYST_PROMPT, user_prompt),
            self.llm_client.generate(BEAR_ANALYST_PROMPT, user_prompt),
        )

        bull_points, bull_dropped = _verify_pass_output(bull_raw, allowed_citations, base_confidence=0.80)
        bear_points, bear_dropped = _verify_pass_output(bear_raw, allowed_citations, base_confidence=0.82)
        total_dropped = bull_dropped + bear_dropped

        # Conviction score penalizes contradictions and upstream critical ripples
        base_conv = 0.55 + 0.08 * min(3, len(bull_points)) - 0.06 * min(3, len(bear_points))
        contradiction_penalty = min(0.32, sum(c.severity for c in contradictions) * 0.12)
        ripple_penalty = min(0.20, sum(r.severity for r in ripples) * 0.05)
        conviction = round(min(0.95, max(0.10, base_conv - contradiction_penalty - ripple_penalty)), 3)

        if contradictions:
            top_c = contradictions[0]
            invalidation = (
                f"Thesis invalidated if {top_c.entity} {top_c.claim_type} hedging remains elevated "
                f"(delta={top_c.hedging_delta:+.2f}) or management confirms guidance shortfall."
            )
        elif ripples:
            top_r = ripples[0]
            invalidation = (
                f"Watchlist thesis invalidated if upstream supplier {top_r.supplier} disruption "
                f"({top_r.relationship}) spills into {top_r.downstream_ticker} Q1 shipment guidance."
            )
        else:
            invalidation = "Thesis invalidated on >0.35 hedging score jump or high-volume price divergence."

        summary = (
            f"Covered {len(target_tickers)} watchlist tickers across {len(chunks)} verified evidence chunks. "
            f"Detected {len(contradictions)} thesis contradiction(s) and {len(ripples)} supply-chain ripple alert(s). "
            f"Bull pass verified {len(bull_points)} point(s); Bear/Red-Team pass verified {len(bear_points)} point(s) "
            f"(dropped {total_dropped} unverified claim(s))."
        )

        brief = DailyMarketBrief(
            brief_id=f"brf_{uuid.uuid4().hex[:12]}",
            generated_at=datetime.now(timezone.utc),
            as_of_date=as_of_date.strftime("%Y-%m-%d") if as_of_date else None,
            tickers_covered=target_tickers,
            executive_summary=summary,
            bull_case=bull_points,
            bear_case=bear_points,
            dropped_unverified_claims=total_dropped,
            contradictions_found=contradictions,
            ripple_alerts=ripples,
            conviction_score=conviction,
            invalidation_trigger=invalidation,
            trace_id=trace_id,
        )

        if persist:
            self._save_cache(brief)

        log_event(
            logger,
            "adversarial_brief_generated",
            brief_id=brief.brief_id,
            bull_verified=len(bull_points),
            bear_verified=len(bear_points),
            dropped_unverified=total_dropped,
            contradictions=len(contradictions),
            ripples=len(ripples),
            conviction_score=conviction,
        )
        return brief

    def _save_cache(self, brief: DailyMarketBrief) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(brief.model_dump_json(indent=2), encoding="utf-8")

    def load_cached(self) -> DailyMarketBrief | None:
        if not self.cache_path.exists():
            return None
        try:
            return DailyMarketBrief.model_validate_json(self.cache_path.read_text(encoding="utf-8"))
        except Exception:
            return None
