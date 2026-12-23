"""Token estimation and USD cost accounting across LLM providers."""

from __future__ import annotations

import math
from dataclasses import dataclass

# Approximate USD per 1,000 tokens (prompt, completion)
MODEL_PRICING_PER_1K: dict[str, tuple[float, float]] = {
    "mock": (0.0, 0.0),
    "gpt-4o-mini": (0.00015, 0.00060),
    "gpt-4o": (0.00250, 0.01000),
    "gpt-4.1-mini": (0.00040, 0.00160),
    "gemini-2.0-flash": (0.00010, 0.00040),
    "gemini-1.5-pro": (0.00125, 0.00500),
    "gemini-2.5-flash": (0.00015, 0.00060),
    "claude-3-5-sonnet-latest": (0.00300, 0.01500),
    "claude-3-5-haiku-latest": (0.00080, 0.00400),
    "claude-sonnet-4-20250514": (0.00300, 0.01500),
}


def estimate_tokens(text: str) -> int:
    """Deterministic ~4 chars/token heuristic for offline/mock usage tracking."""
    if not text:
        return 0
    return max(1, math.ceil(len(text) / 4))


def estimate_cost_usd(
    provider: str,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
) -> float:
    """Calculate estimated USD cost for a single LLM call."""
    if provider == "mock":
        return 0.0
    in_rate, out_rate = MODEL_PRICING_PER_1K.get(model, (0.0005, 0.0015))
    cost = (prompt_tokens / 1000.0) * in_rate + (completion_tokens / 1000.0) * out_rate
    return round(cost, 6)


@dataclass
class UsageRecord:
    """Returned by LLMClient calls for telemetry middleware aggregation."""

    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_usd: float
    latency_ms: float
