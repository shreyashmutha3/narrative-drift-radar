"""Lightweight SQLite TTL cache to protect free-tier market & news API rate limits."""

from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator


class SQLiteTTLCache:
    """Persistent key-value JSON cache with per-entry TTL expiration."""

    def __init__(self, db_path: Path | str = "data/cache.db", default_ttl_seconds: int = 300) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.default_ttl_seconds = max(1, int(default_ttl_seconds))
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS ttl_cache (
                    cache_key TEXT PRIMARY KEY,
                    namespace TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_ttl_cache_expires ON ttl_cache (expires_at)"
            )

    def get(self, key: str, now_ts: float | None = None) -> Any | None:
        """Return deserialized cached value if present and unexpired, else None."""
        now = time.time() if now_ts is None else now_ts
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json, expires_at FROM ttl_cache WHERE cache_key = ?",
                (key,),
            ).fetchone()
            if row is None:
                return None
            if float(row["expires_at"]) <= now:
                conn.execute("DELETE FROM ttl_cache WHERE cache_key = ?", (key,))
                return None
            try:
                return json.loads(row["payload_json"])
            except Exception:
                return None

    def set(
        self,
        key: str,
        value: Any,
        ttl_seconds: int | None = None,
        namespace: str = "default",
        now_ts: float | None = None,
    ) -> None:
        """Store JSON-serializable value with explicit or default TTL."""
        now = time.time() if now_ts is None else now_ts
        ttl = self.default_ttl_seconds if ttl_seconds is None else max(1, int(ttl_seconds))
        expires_at = now + ttl
        payload = json.dumps(value, default=str)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO ttl_cache (cache_key, namespace, payload_json, created_at, expires_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    namespace = excluded.namespace,
                    payload_json = excluded.payload_json,
                    created_at = excluded.created_at,
                    expires_at = excluded.expires_at
                """,
                (key, namespace, payload, now, expires_at),
            )

    def delete(self, key: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM ttl_cache WHERE cache_key = ?", (key,))

    def purge_expired(self, now_ts: float | None = None) -> int:
        now = time.time() if now_ts is None else now_ts
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM ttl_cache WHERE expires_at <= ?", (now,))
            return cur.rowcount

    def count(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM ttl_cache").fetchone()
            return int(row["cnt"]) if row else 0
