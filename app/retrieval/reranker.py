"""Cross-encoder reranker with fast deterministic mock fallback for CI/offline mode."""

from __future__ import annotations

import math
import re
from typing import Iterable

from app.core.logger import get_logger
from app.core.schemas import RetrievedChunk

logger = get_logger(__name__)

STOPWORDS = frozenset(
    {
        "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for", "of",
        "with", "by", "from", "as", "is", "are", "was", "were", "be", "been",
        "what", "which", "who", "how", "why", "when", "where", "did", "does", "do",
        "about", "into", "over", "after", "before", "between", "this", "that",
        "these", "those", "any", "latest", "recent", "today", "news", "report",
        "there", "their", "its", "have", "has", "had", "will", "would", "can",
    }
)


def finance_tokenize(text: str) -> list[str]:
    """Tokenize financial text while preserving acronyms like P/E, HBM3e, CoWoS-L, 18A."""
    raw = re.findall(r"[A-Za-z0-9]+(?:/[A-Za-z0-9]+|-[A-Za-z0-9]+)*", text.lower())
    return [tok for tok in raw if len(tok) > 1 or tok in {"q", "p"}]


def _content_tokens(text: str) -> list[str]:
    return [t for t in finance_tokenize(text) if t not in STOPWORDS]


class CrossEncoderReranker:
    """Reranks top-K retrieved chunks using sentence-transformers or deterministic lexical mock."""

    def __init__(self, use_mock: bool = True, model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2") -> None:
        self.use_mock = use_mock
        self.model_name = model_name
        self._model = None

    def _ensure_model(self):
        if self._model is not None or self.use_mock:
            return self._model
        try:
            from sentence_transformers import CrossEncoder

            self._model = CrossEncoder(self.model_name)
            return self._model
        except Exception as exc:
            logger.warning("CrossEncoder unavailable (%s); falling back to mock reranker", exc)
            self.use_mock = True
            return None

    def _mock_score(self, query: str, doc_text: str, tickers: Iterable[str], headline: str) -> float:
        q_tokens = _content_tokens(query)
        if not q_tokens:
            return 0.0

        d_tokens = _content_tokens(doc_text)
        h_tokens = set(_content_tokens(headline))
        d_set = set(d_tokens)
        ticker_set = {t.lower() for t in tickers}

        q_unique = set(q_tokens)
        # Strip pure ticker tokens when computing non-entity topical overlap
        non_ticker_q = {t for t in q_unique if t not in ticker_set}

        # Exact token match + substring stem match (e.g., "packaging" vs "packaged")
        exact_hits = len(q_unique & d_set)
        stem_hits = 0.0
        for qt in q_unique:
            if qt in d_set:
                continue
            if len(qt) >= 5 and any(dt.startswith(qt[:5]) or qt.startswith(dt[:5]) for dt in d_set if len(dt) >= 5):
                stem_hits += 0.65

        coverage = (exact_hits + stem_hits) / max(1, len(q_unique))

        # Check topical overlap beyond ticker name so off-topic questions for a known ticker still score low
        if non_ticker_q:
            topic_exact = len(non_ticker_q & d_set)
            topic_stem = 0.0
            for qt in non_ticker_q:
                if qt in d_set:
                    continue
                if len(qt) >= 5 and any(dt.startswith(qt[:5]) or qt.startswith(dt[:5]) for dt in d_set if len(dt) >= 5):
                    topic_stem += 0.65
            topic_coverage = (topic_exact + topic_stem) / len(non_ticker_q)
        else:
            topic_coverage = coverage

        if topic_coverage == 0.0:
            # Ticker matched (maybe), or nothing matched at all -> low confidence
            return round(0.08 * coverage, 4)

        headline_hits = len(q_unique & h_tokens) / max(1, len(q_unique))

        # Financial acronym bonus (P/E, EBITDA, RSI, HBM3e, CoWoS-L, EUV)
        q_upper = query.upper()
        d_upper = doc_text.upper()
        metric_terms = ("P/E", "EBITDA", "RSI", "EPS", "HBM3E", "COWOS", "EUV", "18A", "MI350", "GB200")
        metric_bonus = 0.0
        for m in metric_terms:
            if m in q_upper and m in d_upper:
                metric_bonus += 0.14

        # Bigram phrase bonus
        q_bigrams = {f"{q_tokens[i]} {q_tokens[i+1]}" for i in range(len(q_tokens) - 1)}
        d_lower = doc_text.lower()
        bigram_hits = sum(1 for bg in q_bigrams if bg in d_lower)
        bigram_bonus = min(0.18, bigram_hits * 0.09)

        if topic_coverage < 0.34 and len(non_ticker_q) >= 3:
            # Weak incidental overlap (e.g., matching only 1 of 4 topic terms) -> keep below confidence cutoff
            return round(0.14 * topic_coverage + 0.06 * coverage, 4)

        raw = 0.48 * coverage + 0.30 * topic_coverage + 0.18 * headline_hits + metric_bonus + bigram_bonus
        return round(min(0.99, max(0.0, raw)), 4)

    def rerank(
        self,
        query: str,
        candidates: list[RetrievedChunk],
        top_k: int = 6,
    ) -> list[RetrievedChunk]:
        """Score candidates and return sorted top_k results."""
        if not candidates:
            return []

        model = self._ensure_model()
        if model is not None and not self.use_mock:
            pairs = [(query, c.chunk.text) for c in candidates]
            logits = model.predict(pairs)
            for item, logit in zip(candidates, logits):
                # Map raw cross-encoder logit smoothly to [0, 1]
                prob = 1.0 / (1.0 + math.exp(-float(logit)))
                item.rerank_score = round(prob, 4)
                item.final_score = round(0.75 * item.rerank_score + 0.25 * item.recency_factor, 4)
        else:
            for item in candidates:
                rs = self._mock_score(query, item.chunk.text, item.chunk.tickers, item.chunk.headline)
                item.rerank_score = rs
                # Weight relevance heavily so low-relevance items stay below refusal threshold
                item.final_score = round(rs * (0.78 + 0.22 * item.recency_factor), 4)

        candidates.sort(key=lambda c: (c.final_score, c.rerank_score, c.rrf_score), reverse=True)
        return candidates[:top_k]
