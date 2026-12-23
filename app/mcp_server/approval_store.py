"""SQLite-backed human-in-the-loop approval store for write actions and divergence alerts."""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from app.core.schemas import ApprovalRecord


def _to_iso(dt: datetime) -> str:
    return (dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )


def _parse_iso(raw: str | None) -> datetime | None:
    if not raw:
        return None
    cleaned = raw.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class ApprovalStore:
    """Queues write actions for explicit human approval before execution."""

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
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS approvals (
                    approval_id TEXT PRIMARY KEY,
                    action_type TEXT NOT NULL,
                    ticker TEXT NOT NULL,
                    condition TEXT NOT NULL,
                    rationale TEXT NOT NULL,
                    severity REAL NOT NULL,
                    status TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    resolved_at TEXT,
                    reviewer_note TEXT
                )
                """
            )

    def create_pending(
        self,
        action_type: str,
        ticker: str,
        condition: str,
        rationale: str,
        severity: float = 0.5,
        payload: dict[str, Any] | None = None,
    ) -> ApprovalRecord:
        approval_id = f"apr_{uuid.uuid4().hex[:12]}"
        now = datetime.now(timezone.utc)
        data = payload or {}
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO approvals (
                    approval_id, action_type, ticker, condition, rationale,
                    severity, status, payload_json, created_at, resolved_at, reviewer_note
                ) VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?, NULL, NULL)
                """,
                (
                    approval_id,
                    action_type,
                    ticker.upper(),
                    condition,
                    rationale,
                    round(min(1.0, max(0.0, severity)), 3),
                    json.dumps(data),
                    _to_iso(now),
                ),
            )
        return ApprovalRecord(
            approval_id=approval_id,
            action_type=action_type,
            ticker=ticker.upper(),
            condition=condition,
            rationale=rationale,
            severity=round(min(1.0, max(0.0, severity)), 3),
            status="pending",
            payload=data,
            created_at=now,
        )

    def find_pending(
        self,
        action_type: str,
        ticker: str,
        condition: str,
    ) -> ApprovalRecord | None:
        """Return an existing pending record matching (action_type, ticker, condition) to avoid duplicates."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM approvals
                WHERE status = 'pending' AND action_type = ? AND ticker = ? AND condition = ?
                ORDER BY created_at DESC LIMIT 1
                """,
                (action_type, ticker.upper(), condition),
            ).fetchone()
        return self._row_to_model(row) if row else None

    def get(self, approval_id: str) -> ApprovalRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM approvals WHERE approval_id = ?",
                (approval_id,),
            ).fetchone()
        return self._row_to_model(row) if row else None

    def resolve(
        self,
        approval_id: str,
        decision: str,
        reviewer_note: str = "",
    ) -> ApprovalRecord | None:
        if decision not in ("approved", "rejected"):
            raise ValueError(f"Invalid decision: {decision}")
        now = datetime.now(timezone.utc)
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE approvals
                SET status = ?, resolved_at = ?, reviewer_note = ?
                WHERE approval_id = ?
                """,
                (decision, _to_iso(now), reviewer_note, approval_id),
            )
            if cur.rowcount == 0:
                return None
            row = conn.execute(
                "SELECT * FROM approvals WHERE approval_id = ?",
                (approval_id,),
            ).fetchone()
        return self._row_to_model(row) if row else None

    def list_by_status(self, status: str | None = None) -> list[ApprovalRecord]:
        with self._connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM approvals WHERE status = ? ORDER BY created_at DESC",
                    (status,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM approvals ORDER BY created_at DESC").fetchall()
        return [self._row_to_model(r) for r in rows]

    def count_pending(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM approvals WHERE status = 'pending'").fetchone()
            return int(row["cnt"]) if row else 0

    def _row_to_model(self, row: sqlite3.Row) -> ApprovalRecord:
        return ApprovalRecord(
            approval_id=row["approval_id"],
            action_type=row["action_type"],
            ticker=row["ticker"],
            condition=row["condition"],
            rationale=row["rationale"],
            severity=float(row["severity"]),
            status=row["status"],
            payload=json.loads(row["payload_json"]),
            created_at=_parse_iso(row["created_at"]) or datetime.now(timezone.utc),
            resolved_at=_parse_iso(row["resolved_at"]),
            reviewer_note=row["reviewer_note"],
        )
