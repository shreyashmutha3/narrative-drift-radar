"""Deterministic parser extracting temporal cues, tickers, and financial acronyms as hard filters."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from app.core.schemas import ParsedQuery

# Known watchlist / common institutional tickers plus company aliases
KNOWN_TICKERS: dict[str, str] = {
    "NVDA": "NVDA",
    "NVIDIA": "NVDA",
    "TSM": "TSM",
    "TSMC": "TSM",
    "TAIWAN SEMICONDUCTOR": "TSM",
    "MSFT": "MSFT",
    "MICROSOFT": "MSFT",
    "AAPL": "AAPL",
    "APPLE": "AAPL",
    "AMD": "AMD",
    "MU": "MU",
    "MICRON": "MU",
    "ASML": "ASML",
    "INTC": "INTC",
    "INTEL": "INTC",
    "QCOM": "QCOM",
    "QUALCOMM": "QCOM",
    "AVGO": "AVGO",
    "BROADCOM": "AVGO",
    "GOOGL": "GOOGL",
    "GOOG": "GOOGL",
    "GOOGLE": "GOOGL",
    "ALPHABET": "GOOGL",
    "META": "META",
    "AMZN": "AMZN",
    "AMAZON": "AMZN",
    "TSLA": "TSLA",
    "TESLA": "TSLA",
    "RELIANCE": "RELIANCE.NS",
    "INFOSYS": "INFY.NS",
    "TCS": "TCS.NS",
    "HDFC": "HDFCBANK.NS",
    "WIPRO": "WIPRO.NS",
    "ICICI": "ICICIBANK.NS",
    "SBI": "SBIN.NS",
    "ITC": "ITC.NS",
    "TATASTEEL": "TATASTEEL.NS",
    "TATACONSUM": "TATACONSUM.NS",
    "TATAPOWER": "TATAPOWER.NS",
    "NETFLIX": "NFLX",
    "BITCOIN": "BTC-USD",
    "BTC": "BTC-USD",
    "GOLD": "GC=F",
}

FINANCIAL_METRICS = ("P/E", "RSI", "EBITDA", "EPS", "MA20", "MA50", "MA200", "HBM3E", "COWOS", "EUV")

AS_OF_PATTERN = re.compile(
    r"\bas\s+of\s+(\d{4}-\d{2}-\d{2})\b",
    re.IGNORECASE,
)
ISO_DATE_PATTERN = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
LOOKBACK_PATTERN = re.compile(
    r"\b(?:last|past|within)\s+(\d+)\s*(hour|hours|hr|hrs|day|days|week|weeks)\b",
    re.IGNORECASE,
)


def parse_as_of_datetime(raw: str | None) -> datetime | None:
    """Parse an ISO date or datetime string into end-of-day UTC when date-only."""
    if not raw:
        return None
    cleaned = raw.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", cleaned):
        return datetime.fromisoformat(f"{cleaned}T23:59:59+00:00")
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def extract_tickers(query: str, explicit_ticker: str | None = None) -> list[str]:
    """Extract canonical ticker symbols using word boundaries + company aliases."""
    found: list[str] = []
    if explicit_ticker:
        norm = explicit_ticker.upper().strip()
        norm = KNOWN_TICKERS.get(norm, norm)
        if norm and norm not in found:
            found.append(norm)

    upper = query.upper()
    # Multi-word company names first
    for alias, ticker in KNOWN_TICKERS.items():
        if " " in alias and alias in upper and ticker not in found:
            found.append(ticker)
        elif " " not in alias:
            # Handle $NVDA and NVDA forms cleanly; guard against short word "MU" false matches
            if re.search(rf"(?<![A-Z0-9])\$?{re.escape(alias)}(?![A-Z0-9])", upper):
                if ticker not in found:
                    found.append(ticker)

    # Also match explicit cashtags like $PLTR
    for match in re.findall(r"\$([A-Z]{2,5})\b", upper):
        if match not in found:
            found.append(match)

    return found


def parse_query_filters(
    query: str,
    now: datetime,
    explicit_ticker: str | None = None,
    explicit_lookback_hours: int | None = None,
    explicit_as_of_date: str | None = None,
) -> ParsedQuery:
    """Convert natural language temporal cues and entities into hard metadata filters."""
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    else:
        now = now.astimezone(timezone.utc)

    tickers = extract_tickers(query, explicit_ticker=explicit_ticker)
    lower = query.lower()

    # 1. Determine as_of_date (explicit overrides inline)
    as_of_dt = parse_as_of_datetime(explicit_as_of_date)
    if as_of_dt is None:
        m = AS_OF_PATTERN.search(query)
        if m:
            as_of_dt = parse_as_of_datetime(m.group(1))
        elif "prior to" in lower or "before" in lower:
            d_match = ISO_DATE_PATTERN.search(query)
            if d_match:
                dt = parse_as_of_datetime(d_match.group(1))
                if dt is not None:
                    as_of_dt = dt - timedelta(days=1)

    # 2. Determine lookback_hours
    lookback = explicit_lookback_hours
    time_label = "all_available"
    if lookback is None:
        if any(phrase in lower for phrase in ("today", "last 24 hours", "past 24 hours", "24-hour", "24h")):
            lookback = 24
        elif "yesterday" in lower:
            lookback = 48
        elif "this week" in lower or "past week" in lower or "last week" in lower:
            lookback = 168
        elif "latest" in lower or "breaking" in lower or "recent" in lower:
            lookback = 72
        else:
            m_lb = LOOKBACK_PATTERN.search(query)
            if m_lb:
                qty = int(m_lb.group(1))
                unit = m_lb.group(2).lower()
                if unit.startswith("hour") or unit.startswith("hr"):
                    lookback = qty
                elif unit.startswith("day"):
                    lookback = qty * 24
                elif unit.startswith("week"):
                    lookback = qty * 168

    window_end = as_of_dt if as_of_dt is not None else now
    window_start: datetime | None = None

    if lookback is not None:
        window_start = window_end - timedelta(hours=lookback)
        if as_of_dt is not None:
            time_label = f"last_{lookback}h_as_of_{as_of_dt.strftime('%Y-%m-%d')}"
        else:
            time_label = f"last_{lookback}h"
    elif as_of_dt is not None:
        time_label = f"as_of_{as_of_dt.strftime('%Y-%m-%d')}"

    upper = query.upper()
    detected_metrics = [m for m in FINANCIAL_METRICS if m in upper]

    return ParsedQuery(
        raw_query=query,
        tickers=tickers,
        lookback_hours=lookback,
        as_of_date=as_of_dt,
        window_start=window_start,
        window_end=window_end if (as_of_dt is not None or lookback is not None) else None,
        time_window_label=time_label,
        detected_metrics=detected_metrics,
    )
