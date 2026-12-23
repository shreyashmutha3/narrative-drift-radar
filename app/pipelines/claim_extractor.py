"""Bi-temporal Claim Extractor and SQLite Claim Ledger."""

from __future__ import annotations

import hashlib
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Iterator

from app.core.logger import get_logger
from app.core.schemas import ClaimDirection, ClaimTriple, ClaimType, MarketArticleInput

logger = get_logger(__name__)

# Lexical cues for deterministic, zero-cost claim classification & hedging scoring
CLAIM_TYPE_KEYWORDS: dict[ClaimType, tuple[str, ...]] = {
    "litigation": (
        "lawsuit", "litigation", "class-action", "subpoena", "antitrust",
        "regulatory filing", "misleading disclosure", "sued", "investigation", "sec",
    ),
    "supply_chain": (
        "cowos", "packaging", "wafer", "yield", "bottleneck", "foundry",
        "lithography", "euv", "hbm", "hbm3e", "supplier", "shipment", "thermal",
        "defect", "capacity", "lead time", "data-center lease",
    ),
    "macro_sensitivity": (
        "tariff", "export-license", "export control", "macro", "interest rate",
        "fx", "budget pacing", "china", "geopolit", "regulatory review",
    ),
    "guidance": (
        "guidance", "guided", "outlook", "margin", "revenue", "eps", "beat",
        "capex", "backlog", "forecast", "target", "run-rate", "profit", "raise",
        "cut", "lowered", "trimmed", "reaffirmed",
    ),
}

DEFINITIVE_WORDS: tuple[str, ...] = (
    "confirmed", "confirms", "definitively", "reaffirmed", "reaffirms", "firmly",
    "decisive", "sold out", "exceed", "exceeded", "zero material", "ahead of schedule",
    "on track", "raised", "locked in", "full visibility", "beats", "beat",
    "accelerates", "solid", "intact",
)

HEDGED_WORDS: tuple[str, ...] = (
    "may", "might", "could", "potentially", "subject to", "cautioned", "cautious",
    "hedged", "depending on", "uncertainty", "uncertain", "suggesting", "soften",
    "slip", "modest", "volatility", "warned", "warns", "partially", "pending",
    "paused", "deferred", "defers", "possibly", "risk",
)

BULLISH_WORDS: tuple[str, ...] = (
    "exceed", "exceeded", "reaffirmed", "above", "accelerates", "beat", "beats",
    "sold out", "expansion", "raised", "strong", "robust", "ahead of schedule",
    "stabilize", "stabilized", "resilient", "upside", "share gains", "leverage",
    "momentum", "compelling", "progress", "steady",
)

BEARISH_WORDS: tuple[str, ...] = (
    "cut", "cuts", "defect", "defects", "delay", "delays", "delayed", "bottleneck",
    "bottlenecks", "throttling", "lawsuit", "litigation", "subpoena", "antitrust",
    "softness", "soften", "lowered", "trimmed", "pressure", "pressuring", "miss",
    "shortfall", "restructuring", "setback", "warning", "warns", "warned",
    "paused", "deferred", "defers", "redesign", "slip", "cautioned",
)


def to_utc_iso(dt: datetime) -> str:
    """Serialize any datetime to strict UTC ISO-8601 string."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc_iso(raw: str) -> datetime:
    """Parse UTC ISO-8601 string back to timezone-aware datetime."""
    cleaned = raw.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def compute_hedging_score(text: str) -> float:
    """Compute hedging score in [0.0, 1.0] from definitive vs. hedged phrasing."""
    lower = text.lower()
    def_hits = sum(1 for w in DEFINITIVE_WORDS if re.search(rf"\b{re.escape(w)}\b", lower))
    hedge_hits = sum(1 for w in HEDGED_WORDS if re.search(rf"\b{re.escape(w)}\b", lower))

    if def_hits == 0 and hedge_hits == 0:
        return 0.45

    raw = (hedge_hits + 0.35) / (hedge_hits + def_hits + 0.70)
    # Apply slight boost when explicit hedging vocabulary is dense
    if hedge_hits >= 3 and def_hits <= 1:
        raw = max(raw, 0.78)
    if def_hits >= 3 and hedge_hits == 0:
        raw = min(raw, 0.14)
    return round(min(1.0, max(0.0, raw)), 3)


def classify_claim_type(text: str) -> ClaimType:
    """Assign primary claim_type using weighted keyword matches."""
    lower = text.lower()
    scores: dict[ClaimType, int] = {k: 0 for k in CLAIM_TYPE_KEYWORDS}
    for ctype, keywords in CLAIM_TYPE_KEYWORDS.items():
        for kw in keywords:
            if kw in lower:
                scores[ctype] += 2 if ctype in ("litigation", "macro_sensitivity") else 1
    best_type = max(scores.items(), key=lambda item: item[1])
    return best_type[0] if best_type[1] > 0 else "guidance"


def classify_direction(text: str, hedging_score: float) -> ClaimDirection:
    """Classify claim direction as bullish, bearish, or hedged."""
    lower = text.lower()
    bull = sum(1 for w in BULLISH_WORDS if re.search(rf"\b{re.escape(w)}\b", lower))
    bear = sum(1 for w in BEARISH_WORDS if re.search(rf"\b{re.escape(w)}\b", lower))

    if bear > bull + 0:
        if hedging_score >= 0.65 and bear <= 2 and "cut" not in lower and "lawsuit" not in lower and "subpoena" not in lower:
            return "hedged"
        return "bearish"
    if bull > bear:
        if hedging_score >= 0.68:
            return "hedged"
        return "bullish"
    return "hedged"


def extract_claims_from_article(
    article: MarketArticleInput,
    source_hash: str,
    ingested_time: datetime,
) -> list[ClaimTriple]:
    """Extract structured bi-temporal ClaimTriple records from an article."""
    full_text = f"{article.headline}. {article.body}"
    tickers = [t.upper().strip() for t in article.tickers if t.strip()] or ["MKT"]

    # Primary claim captures the article's core headline + body stance
    hedging_score = compute_hedging_score(full_text)
    primary_type = classify_claim_type(full_text)
    direction = classify_direction(full_text, hedging_score)

    # Pick first 1-2 sentences as concise evidence snippet
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", article.body.strip()) if s.strip()]
    snippet = " ".join(sentences[:2])[:420]

    claims: list[ClaimTriple] = []
    for ticker in tickers:
        claim_types_to_emit = [primary_type]
        # Emit secondary claim when both supply_chain/litigation AND guidance signals appear
        lower = full_text.lower()
        if primary_type != "guidance" and any(k in lower for k in ("guidance", "guided", "outlook", "margin", "revenue")):
            claim_types_to_emit.append("guidance")
        elif primary_type != "supply_chain" and any(k in lower for k in ("packaging", "bottleneck", "cowos", "wafer", "yield", "hbm3e")):
            claim_types_to_emit.append("supply_chain")

        for ctype in claim_types_to_emit:
            claim_id = "clm_" + hashlib.sha256(
                f"{source_hash}|{ticker}|{ctype}".encode("utf-8")
            ).hexdigest()[:16]
            claims.append(
                ClaimTriple(
                    claim_id=claim_id,
                    entity=ticker,
                    claim_type=ctype,
                    direction=direction,
                    hedging_score=hedging_score,
                    summary=article.headline.strip(),
                    evidence_snippet=snippet,
                    event_time=article.event_time.astimezone(timezone.utc)
                    if article.event_time.tzinfo
                    else article.event_time.replace(tzinfo=timezone.utc),
                    ingested_time=ingested_time.astimezone(timezone.utc)
                    if ingested_time.tzinfo
                    else ingested_time.replace(tzinfo=timezone.utc),
                    source_hash=source_hash,
                    publisher=article.publisher,
                )
            )
    return claims


class ClaimLedger:
    """SQLite-backed bi-temporal Claim Ledger enforcing strict point-in-time queries."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS ingested_articles (
                    source_hash TEXT PRIMARY KEY,
                    article_id TEXT NOT NULL,
                    headline TEXT NOT NULL,
                    publisher TEXT NOT NULL,
                    tickers TEXT NOT NULL,
                    event_time TEXT NOT NULL,
                    ingested_time TEXT NOT NULL,
                    doc_type TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS claims (
                    claim_id TEXT PRIMARY KEY,
                    entity TEXT NOT NULL,
                    claim_type TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    hedging_score REAL NOT NULL,
                    summary TEXT NOT NULL,
                    evidence_snippet TEXT NOT NULL,
                    event_time TEXT NOT NULL,
                    ingested_time TEXT NOT NULL,
                    source_hash TEXT NOT NULL,
                    publisher TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_claims_entity_time
                    ON claims (entity, event_time, ingested_time);
                CREATE INDEX IF NOT EXISTS idx_claims_ingested
                    ON claims (ingested_time);
                """
            )

    def has_article_hash(self, source_hash: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM ingested_articles WHERE source_hash = ?",
                (source_hash,),
            ).fetchone()
            return row is not None

    def record_article(
        self,
        source_hash: str,
        article_id: str,
        headline: str,
        publisher: str,
        tickers: list[str],
        event_time: datetime,
        ingested_time: datetime,
        doc_type: str,
    ) -> bool:
        """Persist article hash atomically; returns False if duplicate."""
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT OR IGNORE INTO ingested_articles (
                    source_hash, article_id, headline, publisher,
                    tickers, event_time, ingested_time, doc_type
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source_hash,
                    article_id,
                    headline,
                    publisher,
                    ",".join(tickers),
                    to_utc_iso(event_time),
                    to_utc_iso(ingested_time),
                    doc_type,
                ),
            )
            return cursor.rowcount > 0

    def upsert_claims(self, claims: Iterable[ClaimTriple]) -> int:
        """Insert claims idempotently; returns count of newly inserted claims."""
        inserted = 0
        with self._connect() as conn:
            for c in claims:
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO claims (
                        claim_id, entity, claim_type, direction, hedging_score,
                        summary, evidence_snippet, event_time, ingested_time,
                        source_hash, publisher
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        c.claim_id,
                        c.entity.upper(),
                        c.claim_type,
                        c.direction,
                        c.hedging_score,
                        c.summary,
                        c.evidence_snippet,
                        to_utc_iso(c.event_time),
                        to_utc_iso(c.ingested_time),
                        c.source_hash,
                        c.publisher,
                    ),
                )
                inserted += cur.rowcount
        return inserted

    def get_claims(
        self,
        entity: str | None = None,
        as_of_date: datetime | None = None,
        claim_type: ClaimType | None = None,
        since: datetime | None = None,
    ) -> list[ClaimTriple]:
        """Query claims with strict bi-temporal point-in-time enforcement.

        When as_of_date is supplied, BOTH event_time <= as_of_date AND
        ingested_time <= as_of_date are enforced to eliminate look-ahead bias
        from late-disclosed filings.
        """
        clauses: list[str] = []
        params: list[str] = []

        if entity:
            clauses.append("entity = ?")
            params.append(entity.upper())
        if claim_type:
            clauses.append("claim_type = ?")
            params.append(claim_type)
        if as_of_date is not None:
            as_of_iso = to_utc_iso(as_of_date)
            clauses.append("ingested_time <= ?")
            params.append(as_of_iso)
            clauses.append("event_time <= ?")
            params.append(as_of_iso)
        if since is not None:
            clauses.append("event_time >= ?")
            params.append(to_utc_iso(since))

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM claims {where_sql} ORDER BY event_time ASC, ingested_time ASC"

        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()

        return [
            ClaimTriple(
                claim_id=r["claim_id"],
                entity=r["entity"],
                claim_type=r["claim_type"],
                direction=r["direction"],
                hedging_score=float(r["hedging_score"]),
                summary=r["summary"],
                evidence_snippet=r["evidence_snippet"],
                event_time=parse_utc_iso(r["event_time"]),
                ingested_time=parse_utc_iso(r["ingested_time"]),
                source_hash=r["source_hash"],
                publisher=r["publisher"],
            )
            for r in rows
        ]

    def count_claims(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM claims").fetchone()
            return int(row["cnt"]) if row else 0

    def list_entities(self) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT DISTINCT entity FROM claims ORDER BY entity ASC").fetchall()
            return [r["entity"] for r in rows]

    def count_articles(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM ingested_articles").fetchone()
            return int(row["cnt"]) if row else 0
