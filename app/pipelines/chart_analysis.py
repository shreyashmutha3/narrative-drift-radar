"""Live Chart Analysis engine: OHLCV + MA20/MA50 + Volume Spike Detection + Bi-Temporal News Overlay."""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Literal

from app.connectors.market_data import UnifiedMarketDataConnector, infer_currency_for_ticker
from app.core.logger import get_logger
from app.core.schemas import (
    ChartAnalysisResponse,
    ChartCandle,
    ChartEventSignal,
    ClaimDirection,
    ClaimTriple,
)
from app.pipelines.claim_extractor import ClaimLedger

logger = get_logger(__name__)

ChartRange = Literal["1mo", "3mo", "6mo", "1y"]

RANGE_BARS: dict[str, int] = {
    "1mo": 22,
    "3mo": 66,
    "6mo": 130,
    "1y": 252,
}

# Fetch extra historical lookback so MA20/MA50 and 20-day avg volume are warm from bar 1
RANGE_FETCH_PERIOD: dict[str, str] = {
    "1mo": "6mo",
    "3mo": "6mo",
    "6mo": "1y",
    "1y": "2y",
}


def _match_claims_to_trading_dates(
    claims: list[ClaimTriple],
    trading_dates: list[str],
) -> dict[str, list[ClaimTriple]]:
    """Map each claim event_date onto its exact trading day (or next trading day within +3 days)."""
    if not trading_dates or not claims:
        return {}
    date_set = set(trading_dates)
    sorted_dates = sorted(trading_dates)
    by_date: dict[str, list[ClaimTriple]] = {}
    seen_hashes_per_day: dict[str, set[str]] = {}

    for c in claims:
        raw_date = c.event_time.astimezone(timezone.utc).strftime("%Y-%m-%d")
        matched: str | None = None
        if raw_date in date_set:
            matched = raw_date
        else:
            # Handle weekend/after-hours releases by mapping to next trading day within 3 calendar days
            try:
                ev_dt = datetime.fromisoformat(raw_date)
                for offset in (1, 2, 3):
                    cand = (ev_dt + timedelta(days=offset)).strftime("%Y-%m-%d")
                    if cand in date_set:
                        matched = cand
                        break
            except ValueError:
                matched = None

        if matched is None and sorted_dates and raw_date > sorted_dates[-1]:
            continue
        if matched is None:
            continue

        seen = seen_hashes_per_day.setdefault(matched, set())
        if c.source_hash in seen:
            continue
        seen.add(c.source_hash)
        by_date.setdefault(matched, []).append(c)

    return by_date


def _diagnose_bar(
    day_ret: float,
    volume_level: Literal["normal", "elevated", "spike"],
    news_dir: ClaimDirection | None,
) -> Literal["news_confirmed", "divergence_anomaly", "silent_volume_spike", "news_only"] | None:
    is_high_vol = volume_level in ("elevated", "spike")
    if news_dir is None:
        return "silent_volume_spike" if is_high_vol else None

    if not is_high_vol:
        return "news_only"

    if (news_dir == "bullish" and day_ret >= 0.4) or (news_dir == "bearish" and day_ret <= -0.4):
        return "news_confirmed"
    if (news_dir == "bearish" and day_ret >= 0.8) or (news_dir == "bullish" and day_ret <= -0.8):
        return "divergence_anomaly"
    return "news_confirmed" if abs(day_ret) >= 1.0 else "news_only"


def build_chart_analysis_from_ohlcv(
    ticker: str,
    dates: list[str],
    closes: list[float],
    volumes: list[float],
    claims: list[ClaimTriple],
    chart_range: ChartRange = "3mo",
    currency: str = "USD",
    data_source: str = "yfinance",
    as_of_date: datetime | None = None,
    trace_id: str = "",
) -> ChartAnalysisResponse:
    """Enrich raw daily bars with MA20/MA50, volume spikes, bi-temporal news pins, and verdict."""
    norm = ticker.upper().strip()
    if as_of_date is not None:
        cutoff_str = as_of_date.astimezone(timezone.utc).strftime("%Y-%m-%d")
        filtered = [
            (d, c, v)
            for d, c, v in zip(dates, closes, volumes)
            if d <= cutoff_str
        ]
        dates = [x[0] for x in filtered]
        closes = [x[1] for x in filtered]
        volumes = [x[2] for x in filtered]

    n = len(closes)
    if n < 2:
        return ChartAnalysisResponse(
            ticker=norm,
            range=chart_range,
            currency=currency,
            data_source=data_source,
            as_of_date=as_of_date.strftime("%Y-%m-%d") if as_of_date else None,
            verdict_summary=f"Not enough price history available for {norm} in the selected window.",
            trace_id=trace_id,
        )

    keep = RANGE_BARS.get(chart_range, 66)
    start_idx = max(0, n - keep)
    visible_dates = dates[start_idx:]
    claims_by_day = _match_claims_to_trading_dates(claims, visible_dates)

    candles: list[ChartCandle] = []
    key_events: list[ChartEventSignal] = []
    spike_count = 0
    elevated_count = 0
    news_events_count = 0

    for i in range(start_idx, n):
        d_str = dates[i]
        close = round(closes[i], 2)
        prev = closes[i - 1] if i > 0 else close
        day_ret = round(((close - prev) / prev * 100.0) if prev > 0 else 0.0, 2)

        ma20 = round(sum(closes[i - 19 : i + 1]) / 20.0, 2) if i >= 19 else None
        ma50 = round(sum(closes[i - 49 : i + 1]) / 50.0, 2) if i >= 49 else None

        vol_cur = max(0.0, volumes[i])
        if i >= 20:
            hist_vols = [max(0.0, v) for v in volumes[i - 20 : i]]
            avg_vol = sum(hist_vols) / 20.0
            variance = sum((v - avg_vol) ** 2 for v in hist_vols) / 20.0
            std_vol = math.sqrt(variance)
            vol_ratio = round(vol_cur / avg_vol, 2) if avg_vol > 0 else 1.0
            vol_z = round((vol_cur - avg_vol) / std_vol, 2) if std_vol > 0 else 0.0
        elif i >= 5:
            hist_vols = [max(0.0, v) for v in volumes[:i]]
            avg_vol = sum(hist_vols) / len(hist_vols)
            vol_ratio = round(vol_cur / avg_vol, 2) if avg_vol > 0 else 1.0
            vol_z = 0.0
        else:
            avg_vol = vol_cur
            vol_ratio = 1.0
            vol_z = 0.0

        if not math.isfinite(vol_ratio):
            vol_ratio = 1.0

        if vol_ratio >= 2.0 or vol_z >= 2.2:
            vol_level: Literal["normal", "elevated", "spike"] = "spike"
            spike_count += 1
        elif vol_ratio >= 1.4 or vol_z >= 1.4:
            vol_level = "elevated"
            elevated_count += 1
        else:
            vol_level = "normal"

        day_claims = claims_by_day.get(d_str, [])
        news_dir: ClaimDirection | None = None
        news_headline: str | None = None
        news_pub: str | None = None
        if day_claims:
            # Prefer bearish/bullish decisive claim over hedged if multiple arrive same day
            sorted_claims = sorted(day_claims, key=lambda c: 0 if c.direction != "hedged" else 1)
            top = sorted_claims[0]
            news_dir = top.direction
            news_headline = top.summary
            news_pub = top.publisher
            news_events_count += 1

        diagnosis = _diagnose_bar(day_ret, vol_level, news_dir)

        candles.append(
            ChartCandle(
                date=d_str,
                close=close,
                volume=int(round(vol_cur)),
                daily_return_pct=day_ret,
                ma20=ma20,
                ma50=ma50,
                avg_volume_20d=int(round(avg_vol)) if avg_vol else None,
                volume_ratio=vol_ratio,
                volume_zscore=vol_z,
                volume_level=vol_level,
                news_count=len(day_claims),
                news_direction=news_dir,
                news_headline=news_headline,
                news_publisher=news_pub,
                diagnosis=diagnosis,
            )
        )

        if diagnosis in ("news_confirmed", "divergence_anomaly", "silent_volume_spike") or (
            diagnosis == "news_only" and news_dir is not None
        ):
            if diagnosis == "news_confirmed":
                note = f"Price ({day_ret:+.2f}%) aligned with {news_dir} news on {vol_ratio:.2f}x normal volume."
            elif diagnosis == "divergence_anomaly":
                note = f"Divergence: {news_dir} news clashed with {day_ret:+.2f}% move on {vol_ratio:.2f}x volume."
            elif diagnosis == "silent_volume_spike":
                note = f"Abnormal {vol_ratio:.2f}x volume ({day_ret:+.2f}%) with no saved matching news — possible hidden flow."
            else:
                note = f"News published ({news_dir}) with contained volume ({vol_ratio:.2f}x avg)."
            key_events.append(
                ChartEventSignal(
                    date=d_str,
                    diagnosis=diagnosis,
                    day_return_pct=day_ret,
                    volume_ratio=vol_ratio,
                    volume_level=vol_level,
                    news_direction=news_dir,
                    news_headline=news_headline,
                    news_publisher=news_pub,
                    note=note,
                )
            )

    key_events.reverse()  # newest first

    latest = candles[-1]
    first = candles[0]
    period_ret = round(((latest.close - first.close) / first.close * 100.0) if first.close > 0 else 0.0, 2)

    # Trend classification vs MA20 / MA50
    if latest.ma20 is not None and latest.ma50 is not None:
        if latest.close > latest.ma20 and latest.ma20 >= latest.ma50:
            trend: Literal["uptrend", "downtrend", "sideways", "insufficient_data"] = "uptrend"
        elif latest.close < latest.ma20 and latest.ma20 <= latest.ma50:
            trend = "downtrend"
        else:
            trend = "sideways"
    elif latest.ma20 is not None:
        trend = "uptrend" if latest.close > latest.ma20 else "downtrend"
    else:
        trend = "insufficient_data"

    # Build plain-English verdict
    trend_phrase = (
        f"{norm} is in an uptrend (above 20d/50d average)"
        if trend == "uptrend"
        else f"{norm} is in a downtrend (below 20d/50d average)"
        if trend == "downtrend"
        else f"{norm} is moving sideways between trend averages"
    )
    period_phrase = f"{period_ret:+.2f}% over the last {chart_range}"
    if key_events:
        top_ev = key_events[0]
        if top_ev.diagnosis == "news_confirmed":
            ev_phrase = f"Latest key signal ({top_ev.date}): {top_ev.news_direction} news confirmed by {top_ev.volume_ratio:.2f}x volume."
        elif top_ev.diagnosis == "divergence_anomaly":
            ev_phrase = f"Watch out — latest signal ({top_ev.date}) shows divergence: {top_ev.news_direction} news vs. {top_ev.day_return_pct:+.2f}% price move."
        elif top_ev.diagnosis == "silent_volume_spike":
            ev_phrase = f"Unusual activity on {top_ev.date}: {top_ev.volume_ratio:.2f}x normal volume with no matching headline."
        else:
            ev_phrase = f"Most recent news pin ({top_ev.date}) saw calm {top_ev.volume_ratio:.2f}x volume."
    else:
        ev_phrase = "Trading activity looks steady with no major volume spikes detected."

    verdict = f"{trend_phrase} ({period_phrase}), with {spike_count} major volume spike(s) and {elevated_count} elevated day(s). {ev_phrase}"

    return ChartAnalysisResponse(
        ticker=norm,
        range=chart_range,
        currency=currency,
        data_source=data_source,
        as_of_date=as_of_date.strftime("%Y-%m-%d") if as_of_date else None,
        latest_close=latest.close,
        period_return_pct=period_ret,
        trend_status=trend,
        spike_days_count=spike_count,
        elevated_days_count=elevated_count,
        news_events_count=news_events_count,
        verdict_summary=verdict,
        candles=candles,
        key_events=key_events[:6],
        trace_id=trace_id,
    )


def get_live_chart_analysis(
    ledger: ClaimLedger,
    market_data: UnifiedMarketDataConnector,
    ticker: str,
    chart_range: ChartRange = "3mo",
    as_of_date: datetime | None = None,
    trace_id: str = "",
) -> ChartAnalysisResponse:
    """Fetch cached/live OHLCV from yfinance and overlay bi-temporal Claim Ledger events."""
    norm = ticker.upper().strip()
    as_of_key = as_of_date.strftime("%Y-%m-%d") if as_of_date else "latest"
    cache_key = f"chart:{norm}:{chart_range}:{as_of_key}"

    if market_data.live_enabled:
        cached = market_data.cache.get(cache_key)
        if isinstance(cached, dict):
            cached["trace_id"] = trace_id
            return ChartAnalysisResponse.model_validate(cached)

        try:
            import yfinance as yf

            period = RANGE_FETCH_PERIOD.get(chart_range, "6mo")
            hist = yf.Ticker(norm).history(period=period, interval="1d", auto_adjust=True)
            if hist is not None and not hist.empty:
                hist = hist.dropna(subset=["Close"])
                dates = [idx.strftime("%Y-%m-%d") for idx in hist.index]
                closes = [float(x) for x in hist["Close"].tolist() if math.isfinite(float(x))]
                vols = [float(x) if math.isfinite(float(x)) else 0.0 for x in hist["Volume"].tolist()]
                dates = dates[-len(closes):]
                vols = vols[-len(closes):]

                claims = ledger.get_claims(entity=norm, as_of_date=as_of_date)
                if not claims and "." in norm:
                    stem = norm.split(".", 1)[0]
                    if len(stem) >= 3:
                        claims = ledger.get_claims(entity=stem, as_of_date=as_of_date)
                result = build_chart_analysis_from_ohlcv(
                    ticker=norm,
                    dates=dates,
                    closes=closes,
                    volumes=vols,
                    claims=claims,
                    chart_range=chart_range,
                    currency=infer_currency_for_ticker(norm),
                    data_source="yfinance",
                    as_of_date=as_of_date,
                    trace_id=trace_id,
                )
                market_data.cache.set(
                    cache_key,
                    result.model_dump(mode="json"),
                    ttl_seconds=600,
                    namespace="chart",
                )
                return result
        except Exception as exc:
            logger.warning("Live chart analysis failed for %s: %s", norm, exc)

    return ChartAnalysisResponse(
        ticker=norm,
        range=chart_range,
        currency=infer_currency_for_ticker(norm),
        data_source="offline_unavailable",
        as_of_date=as_of_date.strftime("%Y-%m-%d") if as_of_date else None,
        verdict_summary=f"Live price & volume chart analysis requires LIVE_DATA_ENABLED=true for {norm}.",
        trace_id=trace_id,
    )
