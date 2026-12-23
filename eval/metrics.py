"""Quantitative IR, citation, faithfulness, contradiction, and bi-temporal leakage metrics."""

from __future__ import annotations

import math
import re
from typing import Iterable

CITATION_TAG_RE = re.compile(r"\[([^\[\]|]+?)\s*\|\s*([^\[\]|]+?)\s*\|\s*(\d{4}-\d{2}-\d{2})\]")


def hit_rate_at_k(retrieved_article_ids: list[str], expected_article_ids: list[str], k: int = 5) -> float:
    """1.0 if any expected article appears in top-k retrieved articles, else 0.0."""
    if not expected_article_ids:
        return 1.0
    top_k = set(retrieved_article_ids[:k])
    return 1.0 if (top_k & set(expected_article_ids)) else 0.0


def mean_reciprocal_rank(retrieved_article_ids: list[str], expected_article_ids: list[str]) -> float:
    """Reciprocal rank (1-indexed) of the first relevant retrieved article."""
    if not expected_article_ids:
        return 1.0
    exp = set(expected_article_ids)
    for rank, aid in enumerate(retrieved_article_ids, start=1):
        if aid in exp:
            return 1.0 / rank
    return 0.0


def citation_precision(answer: str, valid_citation_tags: set[str]) -> float:
    """Fraction of inline citations in answer that match verified retrieved source tags."""
    matches = list(CITATION_TAG_RE.finditer(answer))
    if not matches:
        return 0.0 if valid_citation_tags else 1.0
    valid = 0
    for m in matches:
        norm = f"[{m.group(1).strip()} | {m.group(2).strip().upper()} | {m.group(3).strip()}]"
        if norm in valid_citation_tags:
            valid += 1
    return valid / len(matches)


def faithfulness_score(answer: str, evidence_texts: Iterable[str], expected_terms: list[str]) -> float:
    """Groundedness proxy measuring factual claim overlap against evidence text.

    Strips inline citation tags, the intro boilerplate, and structured drift footers
    (validated separately by citation_precision and contradiction_recall).
    """
    joined_evidence = " ".join(evidence_texts).lower()
    if not joined_evidence.strip():
        return 0.0

    # Keep only factual claim body (drop boilerplate header and structured drift footer)
    body = re.split(r"\n\s*Narrative Drift Signal:", answer, maxsplit=1)[0]
    body = body.replace("Based on verified point-in-time market sources:", " ")
    body = CITATION_TAG_RE.sub(" ", body)
    body_lower = body.lower()

    ans_tokens = re.findall(r"[a-z0-9]+(?:\.[0-9]+)?%?", body_lower)
    ans_tokens = [t for t in ans_tokens if len(t) > 2]
    if not ans_tokens:
        return 0.0
    grounded = sum(1 for t in ans_tokens if t in joined_evidence)
    overlap_ratio = grounded / len(ans_tokens)

    if expected_terms:
        term_hits = sum(1 for term in expected_terms if term.lower() in body_lower)
        term_ratio = term_hits / len(expected_terms)
        return round(0.55 * overlap_ratio + 0.45 * term_ratio, 4)
    return round(overlap_ratio, 4)


def percentile(values: list[float], p: float) -> float:
    """Nearest-rank percentile for latency reporting."""
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, math.ceil((p / 100.0) * len(ordered)) - 1))
    return round(ordered[idx], 2)
