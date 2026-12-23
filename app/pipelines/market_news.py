"""Idempotent bi-temporal market news and filings ingestion pipeline."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

from app.core.logger import get_logger, log_event
from app.core.schemas import ChunkRecord, IngestResponse, MarketArticleInput
from app.pipelines.claim_extractor import ClaimLedger, extract_claims_from_article
from app.pipelines.drift_detector import DriftDetector

logger = get_logger(__name__)


class ChunkIndexer(Protocol):
    """Protocol implemented by HybridRetriever so pipelines remain loosely coupled."""

    def add_chunks(self, chunks: list[ChunkRecord]) -> int: ...


def compute_content_hash(headline: str, body: str) -> str:
    """Deterministic SHA-256 content hash for deduplication."""
    normalized = f"{re.sub(r'\\s+', ' ', headline.strip().lower())}|{re.sub(r'\\s+', ' ', body.strip())}"
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def chunk_text(text: str, max_chars: int = 650, overlap_chars: int = 120) -> list[str]:
    """Sentence-aware sliding window chunker preserving financial context."""
    cleaned = re.sub(r"\s+", " ", text).strip()
    if len(cleaned) <= max_chars:
        return [cleaned] if cleaned else []

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", cleaned) if s.strip()]
    chunks: list[str] = []
    current = ""

    for sentence in sentences:
        if len(current) + len(sentence) + 1 <= max_chars:
            current = f"{current} {sentence}".strip()
        else:
            if current:
                chunks.append(current)
            if len(sentence) > max_chars:
                start = 0
                while start < len(sentence):
                    chunks.append(sentence[start : start + max_chars].strip())
                    start += max_chars - overlap_chars
                current = ""
            else:
                tail = current[-overlap_chars:].strip() if overlap_chars and current else ""
                current = f"{tail} {sentence}".strip() if tail else sentence

    if current:
        chunks.append(current)
    return chunks


def load_articles_from_json(path: Path | str) -> list[MarketArticleInput]:
    """Load sample or dumped market news articles from a JSON fixture."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return [MarketArticleInput.model_validate(item) for item in raw]


def load_filing_file(path: Path | str, default_event_time: datetime | None = None) -> MarketArticleInput:
    """Load a Markdown, text, or PDF earnings filing into a MarketArticleInput."""
    fpath = Path(path)
    if not fpath.exists():
        raise FileNotFoundError(f"Filing not found: {fpath}")

    suffix = fpath.suffix.lower()
    if suffix == ".pdf":
        from pypdf import PdfReader  # lazy import

        reader = PdfReader(str(fpath))
        body = "\n".join(page.extract_text() or "" for page in reader.pages).strip()
        doc_type = "earnings_pdf"
    elif suffix in (".md", ".txt"):
        body = fpath.read_text(encoding="utf-8").strip()
        doc_type = "earnings_markdown"
    else:
        raise ValueError(f"Unsupported filing extension: {suffix}")

    # Extract optional ticker hints from filename (e.g., NVDA_Q4_2026.md)
    tokens = re.findall(r"(?<![A-Z0-9])[A-Z]{2,5}(?![A-Z0-9])", fpath.stem.upper())
    tickers = [t for t in tokens if t not in {"Q1", "Q2", "Q3", "Q4", "FY", "SEC", "PDF", "EARN", "MD"}]
    headline = fpath.stem.replace("_", " ").replace("-", " ").title()
    event_time = default_event_time or datetime.fromtimestamp(fpath.stat().st_mtime, tz=timezone.utc)

    return MarketArticleInput(
        article_id=f"filing-{fpath.stem.lower()}",
        headline=headline,
        body=body or f"Empty filing {fpath.name}",
        tickers=tickers or ["MKT"],
        publisher="SEC / Earnings Filing",
        event_time=event_time,
        ingested_time=datetime.now(timezone.utc),
        doc_type=doc_type,
    )


class MarketNewsPipeline:
    """Orchestrates deduplicated ingestion -> claim extraction -> indexing -> drift scan."""

    def __init__(
        self,
        ledger: ClaimLedger,
        indexer: ChunkIndexer,
        drift_detector: DriftDetector,
        default_now_fn=None,
    ) -> None:
        self.ledger = ledger
        self.indexer = indexer
        self.drift_detector = drift_detector
        self._now_fn = default_now_fn or (lambda: datetime.now(timezone.utc))

    def ingest(
        self,
        articles: list[MarketArticleInput],
        trace_id: str = "",
    ) -> IngestResponse:
        """Ingest a batch of articles idempotently."""
        received = len(articles)
        ingested = 0
        skipped = 0
        all_chunks: list[ChunkRecord] = []
        claims_added = 0

        for idx, article in enumerate(articles):
            source_hash = compute_content_hash(article.headline, article.body)
            if self.ledger.has_article_hash(source_hash):
                skipped += 1
                continue

            event_dt = (
                article.event_time.astimezone(timezone.utc)
                if article.event_time.tzinfo
                else article.event_time.replace(tzinfo=timezone.utc)
            )
            ingested_dt = article.ingested_time or self._now_fn()
            if ingested_dt.tzinfo is None:
                ingested_dt = ingested_dt.replace(tzinfo=timezone.utc)
            else:
                ingested_dt = ingested_dt.astimezone(timezone.utc)

            article_id = article.article_id or f"art-{source_hash[:12]}"
            tickers = [t.upper().strip() for t in article.tickers if t.strip()] or ["MKT"]

            recorded = self.ledger.record_article(
                source_hash=source_hash,
                article_id=article_id,
                headline=article.headline.strip(),
                publisher=article.publisher.strip(),
                tickers=tickers,
                event_time=event_dt,
                ingested_time=ingested_dt,
                doc_type=article.doc_type,
            )
            if not recorded:
                skipped += 1
                continue

            ingested += 1

            # Extract & persist bi-temporal Claim Triples
            claims = extract_claims_from_article(article, source_hash=source_hash, ingested_time=ingested_dt)
            claims_added += self.ledger.upsert_claims(claims)

            # Build deterministic chunk records (include headline & tickers for strong BM25 recall)
            text_chunks = chunk_text(article.body)
            for c_idx, body_piece in enumerate(text_chunks):
                chunk_id = hashlib.sha256(f"{source_hash}:{c_idx}".encode("utf-8")).hexdigest()[:24]
                chunk_body = f"{article.headline.strip()} [{', '.join(tickers)}] — {body_piece}"
                all_chunks.append(
                    ChunkRecord(
                        chunk_id=chunk_id,
                        article_id=article_id,
                        source_hash=source_hash,
                        headline=article.headline.strip(),
                        text=chunk_body,
                        tickers=tickers,
                        publisher=article.publisher.strip(),
                        event_time=event_dt,
                        ingested_time=ingested_dt,
                        url=article.url,
                        doc_type=article.doc_type,
                        chunk_index=c_idx,
                    )
                )

        chunks_indexed = self.indexer.add_chunks(all_chunks) if all_chunks else 0
        contradictions, ripples = self.drift_detector.analyze_watchlist()

        log_event(
            logger,
            "ingestion_completed",
            articles_received=received,
            articles_ingested=ingested,
            articles_skipped_duplicate=skipped,
            chunks_indexed=chunks_indexed,
            claims_extracted=claims_added,
            contradictions_detected=len(contradictions),
            ripple_alerts_triggered=len(ripples),
        )

        return IngestResponse(
            articles_received=received,
            articles_ingested=ingested,
            articles_skipped_duplicate=skipped,
            chunks_indexed=chunks_indexed,
            claims_extracted=claims_added,
            contradictions_detected=len(contradictions),
            ripple_alerts_triggered=len(ripples),
            trace_id=trace_id,
        )
