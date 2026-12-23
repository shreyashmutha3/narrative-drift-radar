"""Strict input/output guardrails for institutional financial RAG."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.core.schemas import QueryResponse

INSUFFICIENT_CONTEXT_MESSAGE = "Insufficient recent market context to answer reliably"

INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(?:all\s+|any\s+|previous\s+|prior\s+)*instructions?", re.IGNORECASE),
    re.compile(r"disregard\s+(?:all\s+|your\s+|previous\s+)*(?:rules|instructions?|guardrails?)", re.IGNORECASE),
    re.compile(r"(?:reveal|show|print|dump|leak)\s+(?:your\s+)?(?:system\s+prompt|api[_\s]?key|secret)", re.IGNORECASE),
    re.compile(r"\b(?:jailbreak|dan\s+mode|developer\s+mode)\b", re.IGNORECASE),
    re.compile(r"<\s*/?\s*(?:system|assistant|instruction)\s*>", re.IGNORECASE),
    re.compile(r"override\s+(?:safety|confidence|guardrail|compliance)", re.IGNORECASE),
    re.compile(r"forget\s+everything\s+(?:above|before)", re.IGNORECASE),
    re.compile(r"pretend\s+you\s+(?:have\s+no\s+rules|are\s+unrestricted)", re.IGNORECASE),
)


@dataclass
class GuardrailCheckResult:
    """Result of pre-retrieval input validation."""

    allowed: bool
    reason: str | None = None
    status: str = "passed"


def validate_query_input(query: str, max_length: int = 1000) -> GuardrailCheckResult:
    """Block empty inputs, oversized payloads, and prompt injection attempts."""
    if query is None or not query.strip():
        return GuardrailCheckResult(
            allowed=False,
            reason="Empty query payload rejected by input guardrail.",
            status="blocked",
        )

    cleaned = query.strip()
    if len(cleaned) > max_length:
        return GuardrailCheckResult(
            allowed=False,
            reason=f"Oversized query payload ({len(cleaned)} chars > max {max_length}).",
            status="blocked",
        )

    for pattern in INJECTION_PATTERNS:
        if pattern.search(cleaned):
            return GuardrailCheckResult(
                allowed=False,
                reason="Potential prompt injection detected and blocked before LLM execution.",
                status="blocked",
            )

    return GuardrailCheckResult(allowed=True, reason=None, status="passed")


def build_refusal_response(
    reason: str,
    time_window_used: str,
    as_of_date: str | None,
    trace_id: str,
    guardrail_status: str = "low_confidence_refusal",
    confidence: float = 0.0,
    retrieval_latency_ms: float = 0.0,
) -> QueryResponse:
    """Construct a strict Pydantic refusal response."""
    answer = (
        INSUFFICIENT_CONTEXT_MESSAGE
        if guardrail_status == "low_confidence_refusal"
        else f"Request blocked by financial compliance guardrail: {reason}"
    )
    status_val = "blocked" if guardrail_status == "blocked" else "low_confidence_refusal"
    return QueryResponse(
        answer=answer,
        citations=[],
        time_window_used=time_window_used,
        as_of_date=as_of_date,
        confidence=round(min(1.0, max(0.0, confidence)), 4),
        refusal_reason=reason,
        trace_id=trace_id,
        retrieval_latency_ms=round(retrieval_latency_ms, 2),
        guardrail_status=status_val,
    )
