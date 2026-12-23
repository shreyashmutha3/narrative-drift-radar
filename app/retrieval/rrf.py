"""Reciprocal Rank Fusion (RRF) and exponential recency decay."""

from __future__ import annotations

import math
from datetime import datetime, timezone


def reciprocal_rank_fusion(
    ranked_lists: list[list[str]],
    k: int = 60,
    weights: list[float] | None = None,
) -> dict[str, float]:
    """Merge multiple ranked document ID lists via weighted Reciprocal Rank Fusion.

    score(d) = sum_i w_i / (k + rank_i(d))
    where rank_i(d) is 1-indexed.
    """
    if not ranked_lists:
        return {}
    if weights is None:
        weights = [1.0] * len(ranked_lists)

    scores: dict[str, float] = {}
    for list_idx, ranking in enumerate(ranked_lists):
        w = weights[list_idx]
        for rank, doc_id in enumerate(ranking, start=1):
            scores[doc_id] = scores.get(doc_id, 0.0) + w / (k + rank)
    return scores


def compute_recency_factor(
    event_time: datetime,
    reference_time: datetime,
    half_life_hours: float = 72.0,
    floor: float = 0.55,
) -> float:
    """Compute smooth exponential recency boost in [floor, 1.0].

    We keep a non-zero floor so exact historical `as_of_date` queries and
    baseline contradiction evidence remain strongly retrievable.
    """
    ev = event_time.astimezone(timezone.utc) if event_time.tzinfo else event_time.replace(tzinfo=timezone.utc)
    ref = reference_time.astimezone(timezone.utc) if reference_time.tzinfo else reference_time.replace(tzinfo=timezone.utc)

    age_hours = max(0.0, (ref - ev).total_seconds() / 3600.0)
    if half_life_hours <= 0:
        return 1.0
    decay = math.exp(-math.log(2.0) * (age_hours / half_life_hours))
    return round(floor + (1.0 - floor) * decay, 4)
