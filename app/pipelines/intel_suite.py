"""Deeper Financial Intelligence Suite: Tone Drift Timeline, Event Backtester & Peer Comparison."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any

from app.connectors.market_data import UnifiedMarketDataConnector, infer_currency_for_ticker
from app.core.logger import get_logger
from app.core.schemas import (
    EventBacktestResponse,
    PeerComparisonResponse,
    PeerRow,
    QuantIntelResponse,
    ShockEvent,
    ToneHistoryResponse,
    TonePoint,
)
from app.pipelines.claim_extractor import ClaimLedger
from app.pipelines.drift_detector import DriftDetector

logger = get_logger(__name__)

# Curated global sector peer groups (US, India NSE, Asia, Europe)
PEER_GROUPS: dict[str, tuple[str, list[str]]] = {
    "NVDA": ("AI Semiconductors", ["NVDA", "AMD", "TSM", "MU", "INTC"]),
    "AMD": ("AI Semiconductors", ["AMD", "NVDA", "INTC", "TSM", "MU"]),
    "INTC": ("Semiconductors / Foundry", ["INTC", "AMD", "NVDA", "TSM", "ASML"]),
    "TSM": ("Semiconductor Foundry", ["TSM", "ASML", "NVDA", "AMD", "INTC"]),
    "ASML": ("WFE Lithography", ["ASML", "TSM", "INTC", "NVDA"]),
    "MU": ("Memory / HBM", ["MU", "NVDA", "AMD", "TSM"]),
    "AAPL": ("Consumer Tech / Big Tech", ["AAPL", "MSFT", "GOOGL", "META"]),
    "MSFT": ("Cloud / AI Hyperscalers", ["MSFT", "GOOGL", "AMZN", "META"]),
    "GOOGL": ("Cloud / AI Hyperscalers", ["GOOGL", "MSFT", "AMZN", "META"]),
    "AMZN": ("Cloud / E-Commerce", ["AMZN", "MSFT", "GOOGL", "META"]),
    "META": ("Digital Ads / AI", ["META", "GOOGL", "MSFT", "AAPL"]),
    "TSLA": ("EV & Autonomy", ["TSLA", "TM", "F", "GM"]),
    "NFLX": ("Streaming & Media", ["NFLX", "DIS", "WBD", "META"]),
    "RELIANCE.NS": ("India Conglomerate / Energy", ["RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "ADANIENT.NS"]),
    "TCS.NS": ("India IT Services", ["TCS.NS", "INFY.NS", "WIPRO.NS", "RELIANCE.NS"]),
    "INFY.NS": ("India IT Services", ["INFY.NS", "TCS.NS", "WIPRO.NS", "HDFCBANK.NS"]),
    "WIPRO.NS": ("India IT Services", ["WIPRO.NS", "TCS.NS", "INFY.NS", "RELIANCE.NS"]),
    "ADANIENT.NS": ("India Infrastructure / Energy", ["ADANIENT.NS", "ADANIPOWER.NS", "ADANIGREEN.NS", "ADANIPORTS.NS", "RELIANCE.NS"]),
    "ADANIPOWER.NS": ("India Power / Utilities", ["ADANIPOWER.NS", "ADANIENT.NS", "TATAPOWER.NS", "NTPC.NS", "ADANIGREEN.NS"]),
    "ADANIGREEN.NS": ("India Renewables / Power", ["ADANIGREEN.NS", "ADANIPOWER.NS", "TATAPOWER.NS", "ADANIENT.NS"]),
    "ADANIPORTS.NS": ("India Ports / Logistics", ["ADANIPORTS.NS", "ADANIENT.NS", "RELIANCE.NS", "LT.NS"]),
    "TATAPOWER.NS": ("India Power / Utilities", ["TATAPOWER.NS", "ADANIPOWER.NS", "NTPC.NS", "ADANIGREEN.NS"]),
    "NTPC.NS": ("India Power / Utilities", ["NTPC.NS", "ADANIPOWER.NS", "TATAPOWER.NS", "POWERGRID.NS"]),
    "TATAMOTORS.NS": ("India Automobiles", ["TATAMOTORS.NS", "M&M.NS", "MARUTI.NS", "TM"]),
    "TMPV.NS": ("India Automobiles", ["TMPV.NS", "TMCV.NS", "MARUTI.NS", "M&M.NS"]),
    "TMCV.NS": ("India Automobiles", ["TMCV.NS", "TMPV.NS", "MARUTI.NS", "M&M.NS"]),
    "TATASTEEL.NS": ("India Metals & Mining", ["TATASTEEL.NS", "JSWSTEEL.NS", "HINDALCO.NS", "BHP"]),
    "TATACONSUM.NS": ("India Consumer Staples", ["TATACONSUM.NS", "HINDUNILVR.NS", "ITC.NS", "NESTLEIND.NS"]),
    "ITC.NS": ("India Consumer Staples", ["ITC.NS", "HINDUNILVR.NS", "TATACONSUM.NS", "RELIANCE.NS"]),
    "SBIN.NS": ("India Banking", ["SBIN.NS", "HDFCBANK.NS", "ICICIBANK.NS", "AXISBANK.NS"]),
    "HDFCBANK.NS": ("India Private Banking", ["HDFCBANK.NS", "ICICIBANK.NS", "SBIN.NS", "AXISBANK.NS"]),
    "ICICIBANK.NS": ("India Private Banking", ["ICICIBANK.NS", "HDFCBANK.NS", "SBIN.NS", "AXISBANK.NS"]),
    "0700.HK": ("China Internet", ["0700.HK", "BABA", "META", "GOOGL"]),
    "SAP": ("Enterprise Software", ["SAP", "MSFT", "ORCL", "CRM"]),
    "SAP.DE": ("Enterprise Software", ["SAP.DE", "MSFT", "ORCL", "CRM"]),
    "HSBC": ("Global Banking", ["HSBC", "JPM", "BAC", "C"]),
    "HSBA.L": ("Global Banking", ["HSBA.L", "BARC.L", "JPM", "HSBC"]),
    "TM": ("Global Autos", ["TM", "TSLA", "F", "GM"]),
    "7203.T": ("Global Autos", ["7203.T", "TSLA", "TM", "F"]),
}


def resolve_peer_group(ticker: str) -> tuple[str, list[str]]:
    """Return curated sector peers or region-appropriate benchmark peers for ANY global stock."""
    norm = ticker.upper().strip()
    if norm in PEER_GROUPS:
        return PEER_GROUPS[norm]
    if norm.endswith((".NS", ".BO")):
        return ("India Market Leaders", [norm, "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "INFY.NS"])
    if norm.endswith(".HK"):
        return ("Hong Kong / Asia Leaders", [norm, "0700.HK", "9988.HK", "BABA"])
    if norm.endswith(".L"):
        return ("UK / FTSE Leaders", [norm, "HSBA.L", "AZN.L", "SHEL.L", "BP.L"])
    if norm.endswith((".DE", ".F", ".PA", ".AS", ".MI", ".MC")):
        return ("European Leaders", [norm, "SAP.DE", "ASML.AS", "SIE.DE"])
    if norm.endswith(".T"):
        return ("Japan / Nikkei Leaders", [norm, "7203.T", "6758.T", "9984.T"])
    if norm.endswith(".TO"):
        return ("Canada / TSX Leaders", [norm, "SHOP.TO", "RY.TO", "TD.TO"])
    if norm.endswith(".AX"):
        return ("Australia / ASX Leaders", [norm, "BHP.AX", "CBA.AX", "CSL.AX"])
    return ("Global Watchlist", [norm, "NVDA", "MSFT", "AAPL"])


def compute_tone_timeline(
    ledger: ClaimLedger,
    ticker: str,
    as_of_date: datetime | None = None,
    trace_id: str = "",
    claims_override: list[Any] | None = None,
) -> ToneHistoryResponse:
    """Build chronological management certainty vs. hedging series strictly as_of_date."""
    norm = ticker.upper().strip()
    claims = claims_override if claims_override is not None else ledger.get_claims(entity=norm, as_of_date=as_of_date)

    # Deduplicate per source_hash keeping earliest/cleanest claim per article
    seen_hashes: set[str] = set()
    points: list[TonePoint] = []
    for c in claims:
        if c.source_hash in seen_hashes:
            continue
        seen_hashes.add(c.source_hash)
        certainty = int(round((1.0 - c.hedging_score) * 100))
        points.append(
            TonePoint(
                event_date=c.event_time.strftime("%Y-%m-%d"),
                claim_type=c.claim_type,
                direction=c.direction,
                hedging_score=c.hedging_score,
                certainty_pct=max(0, min(100, certainty)),
                summary=c.summary,
                publisher=c.publisher,
            )
        )

    if len(points) >= 2:
        delta = points[-1].certainty_pct - points[0].certainty_pct
        if delta <= -15:
            trend = "deteriorating"
        elif delta >= 15:
            trend = "improving"
        else:
            trend = "stable"
    elif len(points) == 1:
        delta = 0
        trend = "stable"
    else:
        delta = 0
        trend = "insufficient_data"

    return ToneHistoryResponse(
        ticker=norm,
        as_of_date=as_of_date.strftime("%Y-%m-%d") if as_of_date else None,
        points=points,
        certainty_delta_pct=delta,
        trend_label=trend,
        trace_id=trace_id,
    )


def _mean_or_none(values: list[float]) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), 2)


def compute_events_from_ohlcv(
    dates: list[str],
    closes: list[float],
    volumes: list[float],
    vol_threshold: float = 1.45,
    move_threshold_pct: float = 2.0,
) -> list[ShockEvent]:
    """Identify historical high-volume shock days and compute +1d/+5d/+20d forward returns."""
    n = len(closes)
    if n < 25:
        return []

    events: list[ShockEvent] = []
    for i in range(20, n - 1):
        prev_close = closes[i - 1]
        cur_close = closes[i]
        if prev_close <= 0 or cur_close <= 0:
            continue
        day_ret = (cur_close - prev_close) / prev_close * 100.0
        avg_vol_20 = sum(volumes[i - 20 : i]) / 20.0
        vol_ratio = (volumes[i] / avg_vol_20) if avg_vol_20 > 0 else 1.0

        if vol_ratio >= vol_threshold and abs(day_ret) >= move_threshold_pct:
            f1 = round((closes[i + 1] - cur_close) / cur_close * 100.0, 2) if i + 1 < n else None
            f5 = round((closes[i + 5] - cur_close) / cur_close * 100.0, 2) if i + 5 < n else None
            f20 = round((closes[i + 20] - cur_close) / cur_close * 100.0, 2) if i + 20 < n else None
            events.append(
                ShockEvent(
                    date=dates[i],
                    event_return_pct=round(day_ret, 2),
                    volume_ratio=round(vol_ratio, 2),
                    direction="up" if day_ret >= 0 else "down",
                    fwd_1d_pct=f1,
                    fwd_5d_pct=f5,
                    fwd_20d_pct=f20,
                )
            )
    # Return newest first
    events.reverse()
    return events


def compute_event_backtest(
    market_data: UnifiedMarketDataConnector,
    ticker: str,
    trace_id: str = "",
) -> EventBacktestResponse:
    """Run live 1-year yfinance shock backtest (+1d/+5d/+20d) with SQLite cache & offline fallback."""
    norm = ticker.upper().strip()
    cache_key = f"backtest:{norm}"

    if market_data.live_enabled:
        cached = market_data.cache.get(cache_key)
        if isinstance(cached, dict):
            cached["trace_id"] = trace_id
            return EventBacktestResponse.model_validate(cached)

        try:
            import yfinance as yf

            tkr = yf.Ticker(norm)
            hist = tkr.history(period="1y", interval="1d", auto_adjust=True)
            if hist is not None and not hist.empty:
                hist = hist.dropna(subset=["Close"])
                dates = [idx.strftime("%Y-%m-%d") for idx in hist.index]
                closes = [float(x) for x in hist["Close"].tolist() if math.isfinite(float(x))]
                vols = [float(x) if math.isfinite(float(x)) else 0.0 for x in hist["Volume"].tolist()]
                dates = dates[-len(closes):]
                vols = vols[-len(closes):]

                events = compute_events_from_ohlcv(dates, closes, vols)
                # Slightly relax threshold if stock is low-beta and had < 3 shocks
                if len(events) < 3:
                    events = compute_events_from_ohlcv(dates, closes, vols, vol_threshold=1.25, move_threshold_pct=1.4)

                # Upcoming earnings date (best effort, never fails request)
                next_earnings: str | None = None
                try:
                    cal = tkr.calendar
                    if isinstance(cal, dict) and cal.get("Earnings Date"):
                        ed = cal["Earnings Date"]
                        first = ed[0] if isinstance(ed, list) and ed else ed
                        next_earnings = str(first)[:10]
                except Exception:
                    next_earnings = None

                f1_vals = [e.fwd_1d_pct for e in events if e.fwd_1d_pct is not None]
                f5_vals = [e.fwd_5d_pct for e in events if e.fwd_5d_pct is not None]
                f20_vals = [e.fwd_20d_pct for e in events if e.fwd_20d_pct is not None]
                avg1, avg5, avg20 = _mean_or_none(f1_vals), _mean_or_none(f5_vals), _mean_or_none(f20_vals)
                win5 = (
                    round(sum(1 for v in f5_vals if v > 0) / len(f5_vals) * 100.0, 1)
                    if f5_vals
                    else None
                )

                summary = (
                    f"Across {len(events)} high-volume shock day(s) in the last 1Y, {norm} averaged "
                    f"{avg1:+.2f}% (+1d), {avg5:+.2f}% (+5d), and {avg20:+.2f}% (+20d)"
                    if events and avg1 is not None and avg5 is not None and avg20 is not None
                    else f"Limited historical high-volume shock events ({len(events)}) found for {norm} in the past 1Y."
                )
                result = EventBacktestResponse(
                    ticker=norm,
                    events_found=len(events),
                    data_source="yfinance_1y",
                    lookback_period="1y",
                    avg_fwd_1d_pct=avg1,
                    avg_fwd_5d_pct=avg5,
                    avg_fwd_20d_pct=avg20,
                    win_rate_5d_pct=win5,
                    next_earnings_date=next_earnings,
                    recent_events=events[:8],
                    summary=summary,
                    trace_id=trace_id,
                )
                market_data.cache.set(cache_key, result.model_dump(mode="json"), ttl_seconds=1800, namespace="backtest")
                return result
        except Exception as exc:
            logger.warning("Event backtest failed for %s: %s", norm, exc)

    # Graceful offline summary (never crashes CI / offline mode)
    return EventBacktestResponse(
        ticker=norm,
        events_found=0,
        data_source="offline_unavailable",
        lookback_period="1y",
        recent_events=[],
        summary=f"Historical 1Y shock backtest requires LIVE_DATA_ENABLED=true to fetch daily OHLCV for {norm}.",
        trace_id=trace_id,
    )


def build_peer_comparison(
    market_data: UnifiedMarketDataConnector,
    drift_detector: DriftDetector,
    ticker: str,
    as_of_date: datetime | None = None,
    trace_id: str = "",
) -> PeerComparisonResponse:
    """Compare selected ticker side-by-side against its sector peers."""
    norm = ticker.upper().strip()
    sector, peer_symbols = resolve_peer_group(norm)
    if norm not in peer_symbols:
        peer_symbols = [norm] + peer_symbols[:4]

    rows: list[PeerRow] = []
    target_move: float | None = None
    peer_moves: list[float] = []

    for sym in peer_symbols[:5]:
        q = market_data.get_quote_and_technicals(sym)
        drift = drift_detector.analyze_ticker(sym, as_of_date=as_of_date)
        has_quote = "error" not in q
        chg = float(q["daily_change_pct"]) if has_quote and q.get("daily_change_pct") is not None else None
        if sym == norm:
            target_move = chg
        elif chg is not None:
            peer_moves.append(chg)

        rows.append(
            PeerRow(
                ticker=sym,
                company_name=str(q.get("company_name") or sym),
                currency=str(q.get("currency") or infer_currency_for_ticker(sym)),
                price=float(q["price"]) if has_quote and q.get("price") is not None else None,
                daily_change_pct=chg,
                volume_ratio=float(q["volume_ratio"]) if has_quote and q.get("volume_ratio") is not None else None,
                rsi_14=float(q["rsi_14"]) if has_quote and q.get("rsi_14") is not None else None,
                pe_ratio=float(q["pe_ratio"]) if has_quote and q.get("pe_ratio") not in (None, 0, 0.0) else None,
                hedging_delta=drift.hedging_delta,
                dominant_direction=drift.dominant_direction,
                is_target=(sym == norm),
                source=str(q.get("source") or "unavailable"),
            )
        )

    rel_move: float | None = None
    if target_move is not None and peer_moves:
        peer_avg = sum(peer_moves) / len(peer_moves)
        rel_move = round(target_move - peer_avg, 2)
        direction_word = "outperforming" if rel_move >= 0 else "lagging"
        summary = f"{norm} is {direction_word} its {sector} peer average by {rel_move:+.2f}% today."
    else:
        summary = f"Loaded {len(rows)} {sector} peer snapshot(s) for {norm}."

    return PeerComparisonResponse(
        ticker=norm,
        sector=sector,
        peers=rows,
        relative_move_pct=rel_move,
        summary=summary,
        trace_id=trace_id,
    )


def build_quant_intel_bundle(
    ledger: ClaimLedger,
    drift_detector: DriftDetector,
    market_data: UnifiedMarketDataConnector,
    ticker: str,
    as_of_date: datetime | None = None,
    trace_id: str = "",
    claims_override: list[Any] | None = None,
) -> QuantIntelResponse:
    """Return unified Tone Timeline + Event Backtester + Peer Comparison for a ticker."""
    norm = ticker.upper().strip()
    tone = compute_tone_timeline(
        ledger,
        norm,
        as_of_date=as_of_date,
        trace_id=trace_id,
        claims_override=claims_override,
    )
    backtest = compute_event_backtest(market_data, norm, trace_id=trace_id)
    peers = build_peer_comparison(market_data, drift_detector, norm, as_of_date=as_of_date, trace_id=trace_id)
    return QuantIntelResponse(
        ticker=norm,
        tone_history=tone,
        backtest=backtest,
        peers=peers,
        trace_id=trace_id,
    )
