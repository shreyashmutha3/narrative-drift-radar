"""Structured JSON logging and per-request trace context management."""

from __future__ import annotations

import contextvars
import json
import logging
import sys
import uuid
from datetime import datetime, timezone
from typing import Any

from app.core.schemas import TelemetrySnapshot

_telemetry_var: contextvars.ContextVar[TelemetrySnapshot | None] = contextvars.ContextVar(
    "request_telemetry", default=None
)


def new_trace_id() -> str:
    """Generate a compact trace identifier."""
    return f"trc_{uuid.uuid4().hex[:16]}"


def init_telemetry(trace_id: str | None = None, endpoint: str = "") -> TelemetrySnapshot:
    """Initialize and bind a fresh TelemetrySnapshot to the current async context."""
    snap = TelemetrySnapshot(trace_id=trace_id or new_trace_id(), endpoint=endpoint)
    _telemetry_var.set(snap)
    return snap


def get_telemetry() -> TelemetrySnapshot:
    """Get active TelemetrySnapshot, lazily initializing one if outside middleware."""
    snap = _telemetry_var.get()
    if snap is None:
        snap = TelemetrySnapshot(trace_id=new_trace_id())
        _telemetry_var.set(snap)
    return snap


class JsonLogFormatter(logging.Formatter):
    """Format log records as single-line structured JSON."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        snap = _telemetry_var.get()
        if snap is not None:
            payload["trace_id"] = snap.trace_id
        extra_fields = getattr(record, "structured", None)
        if isinstance(extra_fields, dict):
            payload.update(extra_fields)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    """Configure root logger with structured JSON output."""
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    if not any(isinstance(h.formatter, JsonLogFormatter) for h in root.handlers):
        root.handlers.clear()
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonLogFormatter())
        root.addHandler(handler)


def get_logger(name: str) -> logging.Logger:
    """Return a named logger."""
    return logging.getLogger(name)


def log_event(logger: logging.Logger, message: str, level: int = logging.INFO, **fields: Any) -> None:
    """Emit a structured log line with arbitrary JSON fields."""
    logger.log(level, message, extra={"structured": fields})
