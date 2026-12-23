"""Time-aware Hybrid Search (ChromaDB Dense + BM25 Sparse + RRF + Recency Decay + Reranker)."""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from rank_bm25 import BM25Okapi

from app.core.logger import get_logger
from app.core.schemas import ChunkRecord, ParsedQuery, RetrievedChunk
from app.retrieval.reranker import CrossEncoderReranker, finance_tokenize
from app.retrieval.rrf import compute_recency_factor, reciprocal_rank_fusion

logger = get_logger(__name__)


def _to_utc(dt: datetime) -> datetime:
    return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _to_iso(dt: datetime) -> str:
    return _to_utc(dt).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(raw: str) -> datetime:
    cleaned = raw.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    return _to_utc(datetime.fromisoformat(cleaned))


def hash_embed_text(text: str, dim: int = 384) -> list[float]:
    """Deterministic offline L2-normalized signed hashing embedding.

    Supports both unigrams and character 4-grams so financial acronyms, tickers,
    and morphological variants share dense vector similarity with zero model downloads.
    """
    vec = np.zeros(dim, dtype=np.float32)
    tokens = finance_tokenize(text)
    if not tokens:
        return vec.tolist()

    for tok in tokens:
        features = [(tok, 1.0)]
        if len(tok) >= 4:
            for i in range(len(tok) - 3):
                features.append((f"#{tok[i:i+4]}", 0.35))
        for feat, weight in features:
            digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
            val = int.from_bytes(digest, "little")
            idx = val % dim
            sign = 1.0 if ((val >> 63) & 1) == 0 else -1.0
            vec[idx] += sign * weight

    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec /= norm
    return vec.tolist()


class _LocalVectorBackend:
    """Lightweight persistent numpy/JSON fallback vector store."""

    def __init__(self, persist_dir: Path) -> None:
        self.persist_dir = persist_dir
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self.store_path = self.persist_dir / "chunks.json"
        self.chunks: dict[str, ChunkRecord] = {}
        self.embeddings: dict[str, list[float]] = {}
        self._load()

    def _load(self) -> None:
        if not self.store_path.exists():
            return
        try:
            raw = json.loads(self.store_path.read_text(encoding="utf-8"))
            for item in raw:
                chunk = ChunkRecord.model_validate(item["chunk"])
                self.chunks[chunk.chunk_id] = chunk
                self.embeddings[chunk.chunk_id] = item["embedding"]
        except Exception as exc:
            logger.warning("Failed to load local vector store: %s", exc)

    def _save(self) -> None:
        payload = [
            {"chunk": c.model_dump(mode="json"), "embedding": self.embeddings[cid]}
            for cid, c in self.chunks.items()
        ]
        self.store_path.write_text(json.dumps(payload), encoding="utf-8")

    def upsert(self, chunks: list[ChunkRecord]) -> int:
        added = 0
        for c in chunks:
            if c.chunk_id not in self.chunks:
                added += 1
            self.chunks[c.chunk_id] = c
            self.embeddings[c.chunk_id] = hash_embed_text(c.text)
        self._save()
        return added

    def all_chunks(self) -> list[ChunkRecord]:
        return list(self.chunks.values())

    def query(self, query_text: str, allowed_ids: set[str], top_k: int) -> list[tuple[str, float]]:
        if not allowed_ids:
            return []
        q_vec = np.array(hash_embed_text(query_text), dtype=np.float32)
        scored: list[tuple[str, float]] = []
        for cid in allowed_ids:
            emb = self.embeddings.get(cid)
            if emb is None:
                continue
            sim = float(np.dot(q_vec, np.array(emb, dtype=np.float32)))
            scored.append((cid, max(0.0, sim)))
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:top_k]

    def count(self) -> int:
        return len(self.chunks)


class _ChromaVectorBackend:
    """ChromaDB persistent local vector store with deterministic offline embeddings."""

    def __init__(self, persist_dir: Path, collection_name: str) -> None:
        import chromadb

        persist_dir.mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(path=str(persist_dir))
        self.collection = self.client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def upsert(self, chunks: list[ChunkRecord]) -> int:
        if not chunks:
            return 0
        ids: list[str] = []
        docs: list[str] = []
        embeddings: list[list[float]] = []
        metadatas: list[dict[str, Any]] = []

        for c in chunks:
            ids.append(c.chunk_id)
            docs.append(c.text)
            embeddings.append(hash_embed_text(c.text))
            metadatas.append(
                {
                    "article_id": c.article_id,
                    "source_hash": c.source_hash,
                    "headline": c.headline,
                    "tickers": ",".join(t.upper() for t in c.tickers),
                    "publisher": c.publisher,
                    "event_time": _to_iso(c.event_time),
                    "event_ts": _to_utc(c.event_time).timestamp(),
                    "ingested_time": _to_iso(c.ingested_time),
                    "ingested_ts": _to_utc(c.ingested_time).timestamp(),
                    "url": c.url or "",
                    "doc_type": c.doc_type,
                    "chunk_index": c.chunk_index,
                }
            )

        self.collection.upsert(
            ids=ids,
            documents=docs,
            embeddings=embeddings,
            metadatas=metadatas,
        )
        return len(chunks)

    def all_chunks(self) -> list[ChunkRecord]:
        data = self.collection.get(include=["documents", "metadatas"])
        out: list[ChunkRecord] = []
        for cid, doc, meta in zip(data["ids"], data["documents"], data["metadatas"]):
            tickers = [t for t in str(meta.get("tickers", "")).split(",") if t]
            out.append(
                ChunkRecord(
                    chunk_id=cid,
                    article_id=str(meta.get("article_id", "")),
                    source_hash=str(meta.get("source_hash", "")),
                    headline=str(meta.get("headline", "")),
                    text=doc or "",
                    tickers=tickers,
                    publisher=str(meta.get("publisher", "Unknown")),
                    event_time=_parse_iso(str(meta.get("event_time"))),
                    ingested_time=_parse_iso(str(meta.get("ingested_time"))),
                    url=str(meta.get("url") or "") or None,
                    doc_type=meta.get("doc_type", "news"),
                    chunk_index=int(meta.get("chunk_index", 0)),
                )
            )
        return out

    def query(self, query_text: str, allowed_ids: set[str], top_k: int) -> list[tuple[str, float]]:
        if not allowed_ids:
            return []
        total = self.collection.count()
        if total == 0:
            return []
        n_results = min(total, max(top_k * 3, len(allowed_ids)))
        q_emb = hash_embed_text(query_text)
        res = self.collection.query(
            query_embeddings=[q_emb],
            n_results=n_results,
            ids=list(allowed_ids),
            include=["distances"],
        )
        ids = res["ids"][0] if res["ids"] else []
        dists = res["distances"][0] if res["distances"] else []
        scored: list[tuple[str, float]] = []
        for cid, dist in zip(ids, dists):
            sim = max(0.0, 1.0 - float(dist))
            scored.append((cid, round(sim, 4)))
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:top_k]

    def count(self) -> int:
        return int(self.collection.count())


class HybridRetriever:
    """Orchestrates hard bi-temporal filtering -> Dense + BM25 -> RRF -> Recency -> Rerank."""

    def __init__(
        self,
        persist_dir: Path | str,
        collection_name: str = "market_intelligence",
        vector_backend: str = "auto",
        use_mock_reranker: bool = True,
        reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2",
        rrf_k: int = 60,
        recency_half_life_hours: float = 72.0,
    ) -> None:
        self.persist_dir = Path(persist_dir)
        self.rrf_k = rrf_k
        self.recency_half_life_hours = recency_half_life_hours
        self.reranker = CrossEncoderReranker(use_mock=use_mock_reranker, model_name=reranker_model)

        self.backend_name = "local"
        if vector_backend in ("auto", "chroma"):
            try:
                self._backend = _ChromaVectorBackend(self.persist_dir, collection_name)
                self.backend_name = "chroma"
            except Exception as exc:
                if vector_backend == "chroma":
                    raise
                logger.warning("ChromaDB init failed (%s); falling back to local vector store", exc)
                self._backend = _LocalVectorBackend(self.persist_dir)
        else:
            self._backend = _LocalVectorBackend(self.persist_dir)

        self._chunks_by_id: dict[str, ChunkRecord] = {}
        self._bm25_ids: list[str] = []
        self._bm25_corpus: list[list[str]] = []
        self._bm25: BM25Okapi | None = None
        self._rebuild_bm25()

    def _rebuild_bm25(self) -> None:
        chunks = self._backend.all_chunks()
        self._chunks_by_id = {c.chunk_id: c for c in chunks}
        self._bm25_ids = [c.chunk_id for c in chunks]
        self._bm25_corpus = [finance_tokenize(c.text) for c in chunks]
        if self._bm25_corpus:
            self._bm25 = BM25Okapi(self._bm25_corpus)
        else:
            self._bm25 = None

    def add_chunks(self, chunks: list[ChunkRecord]) -> int:
        if not chunks:
            return 0
        count = self._backend.upsert(chunks)
        self._rebuild_bm25()
        return count

    def count_chunks(self) -> int:
        return self._backend.count()

    def _matches_hard_filters(self, chunk: ChunkRecord, parsed: ParsedQuery) -> bool:
        """Strictly enforce ticker & bi-temporal point-in-time boundaries."""
        if parsed.tickers:
            chunk_tickers = {t.upper() for t in chunk.tickers}
            if not (chunk_tickers & set(parsed.tickers)):
                return False

        ev_time = _to_utc(chunk.event_time)
        ing_time = _to_utc(chunk.ingested_time)

        if parsed.as_of_date is not None:
            as_of = _to_utc(parsed.as_of_date)
            # Bi-temporal guarantee: market could NOT know it if ingested_time > as_of_date
            if ing_time > as_of or ev_time > as_of:
                return False

        if parsed.window_start is not None and ev_time < _to_utc(parsed.window_start):
            return False

        if parsed.window_end is not None and ev_time > _to_utc(parsed.window_end):
            return False

        return True

    def retrieve(
        self,
        parsed: ParsedQuery,
        reference_now: datetime,
        top_k_candidates: int = 15,
        top_k_final: int = 6,
    ) -> list[RetrievedChunk]:
        """Run filtered parallel Dense + BM25 search, RRF fusion, recency decay, and reranking."""
        allowed_chunks = [c for c in self._chunks_by_id.values() if self._matches_hard_filters(c, parsed)]
        if not allowed_chunks:
            return []

        allowed_ids = {c.chunk_id for c in allowed_chunks}

        # 1. Dense vector retrieval
        dense_hits = self._backend.query(parsed.raw_query, allowed_ids, top_k=top_k_candidates)
        dense_scores = {cid: score for cid, score in dense_hits}
        dense_rank = [cid for cid, _ in dense_hits]

        # 2. Sparse BM25 retrieval (filtered strictly to allowed_ids)
        bm25_scores: dict[str, float] = {}
        bm25_rank: list[str] = []
        if self._bm25 is not None:
            q_tokens = finance_tokenize(parsed.raw_query)
            if q_tokens:
                raw_scores = self._bm25.get_scores(q_tokens)
                scored_pairs: list[tuple[str, float]] = []
                for cid, sc in zip(self._bm25_ids, raw_scores):
                    if cid in allowed_ids:
                        scored_pairs.append((cid, float(sc)))
                scored_pairs.sort(key=lambda x: x[1], reverse=True)
                for cid, sc in scored_pairs[:top_k_candidates]:
                    bm25_scores[cid] = round(sc, 4)
                    bm25_rank.append(cid)

        # 3. Weighted Reciprocal Rank Fusion (BM25 weighted slightly higher for exact metrics/tickers)
        rrf_scores = reciprocal_rank_fusion(
            [dense_rank, bm25_rank],
            k=self.rrf_k,
            weights=[0.9, 1.1],
        )

        # Fallback: include allowed IDs if somehow neither list contained them
        candidate_ids = list(dict.fromkeys(list(rrf_scores.keys()) + list(allowed_ids)))[:top_k_candidates]
        ref_time = parsed.as_of_date if parsed.as_of_date is not None else reference_now

        candidates: list[RetrievedChunk] = []
        for cid in candidate_ids:
            chunk = self._chunks_by_id[cid]
            recency = compute_recency_factor(
                chunk.event_time,
                ref_time,
                half_life_hours=self.recency_half_life_hours,
            )
            candidates.append(
                RetrievedChunk(
                    chunk=chunk,
                    dense_score=round(dense_scores.get(cid, 0.0), 4),
                    bm25_score=round(bm25_scores.get(cid, 0.0), 4),
                    rrf_score=round(rrf_scores.get(cid, 0.0), 5),
                    recency_factor=recency,
                )
            )

        # 4. Cross-encoder rerank
        return self.reranker.rerank(parsed.raw_query, candidates, top_k=top_k_final)

    def get_recent_chunks(
        self,
        tickers: list[str] | None = None,
        as_of_date: datetime | None = None,
        limit: int = 24,
    ) -> list[ChunkRecord]:
        """Return newest chunks respecting optional ticker and bi-temporal as_of_date filters."""
        out: list[ChunkRecord] = []
        ticker_set = {t.upper() for t in tickers} if tickers else None
        as_of_utc = _to_utc(as_of_date) if as_of_date else None

        for c in self._chunks_by_id.values():
            if ticker_set and not ({t.upper() for t in c.tickers} & ticker_set):
                continue
            if as_of_utc and (_to_utc(c.ingested_time) > as_of_utc or _to_utc(c.event_time) > as_of_utc):
                continue
            out.append(c)

        out.sort(key=lambda c: _to_utc(c.event_time), reverse=True)
        return out[:limit]
