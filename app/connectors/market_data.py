"""Unified free live market data connector: Finnhub -> Twelve Data -> yfinance -> offline fixture."""

from __future__ import annotations

import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from app.core.cache import SQLiteTTLCache
from app.core.logger import get_logger

logger = get_logger(__name__)


SUFFIX_CURRENCY: dict[str, str] = {
    ".NS": "INR",
    ".BO": "INR",
    ".L": "GBP",
    ".DE": "EUR",
    ".F": "EUR",
    ".PA": "EUR",
    ".AS": "EUR",
    ".MI": "EUR",
    ".MC": "EUR",
    ".BR": "EUR",
    ".HE": "EUR",
    ".T": "JPY",
    ".HK": "HKD",
    ".SS": "CNY",
    ".SZ": "CNY",
    ".TW": "TWD",
    ".TWO": "TWD",
    ".KS": "KRW",
    ".KQ": "KRW",
    ".TO": "CAD",
    ".V": "CAD",
    ".AX": "AUD",
    ".NZ": "NZD",
    ".SW": "CHF",
    ".SI": "SGD",
    ".SA": "BRL",
    ".MX": "MXN",
    ".JO": "ZAR",
    ".JK": "IDR",
    ".KL": "MYR",
    ".BK": "THB",
}


def infer_currency_for_ticker(ticker: str) -> str:
    """Infer ISO currency code from Yahoo Finance exchange suffix."""
    upper = ticker.upper().strip()
    for suffix, currency in SUFFIX_CURRENCY.items():
        if upper.endswith(suffix):
            return currency
    return "USD"


def _compute_rsi_14(closes: list[float]) -> float:
    if len(closes) < 15:
        return 50.0
    deltas = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    gains = [max(0.0, d) for d in deltas[-14:]]
    losses = [max(0.0, -d) for d in deltas[-14:]]
    avg_gain = sum(gains) / 14.0
    avg_loss = sum(losses) / 14.0
    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0
    rs = avg_gain / avg_loss
    return round(100.0 - (100.0 / (1.0 + rs)), 2)


def _compute_volume_zscore(volumes: list[float]) -> float:
    if len(volumes) < 5:
        return 0.0
    hist = volumes[:-1][-20:] if len(volumes) > 20 else volumes[:-1]
    if not hist:
        return 0.0
    mean_v = sum(hist) / len(hist)
    variance = sum((v - mean_v) ** 2 for v in hist) / len(hist)
    std_v = math.sqrt(variance)
    if std_v <= 0:
        return 0.0
    return round((volumes[-1] - mean_v) / std_v, 2)


class UnifiedMarketDataConnector:
    """Fetches real-time quotes & technicals across free providers with automatic TTL cache & fallback.

    Fallback order when LIVE_DATA_ENABLED=true:
    1. SQLite TTL Cache (5 min default)
    2. Finnhub (US quotes when FINNHUB_API_KEY is set and ticker is non-.NS/.BO)
    3. Twelve Data (OHLCV/quote when TWELVEDATA_API_KEY is set)
    4. yfinance (global & Indian .NS/.BO tickers + 20-day volume/OHLCV history)
    5. Existing offline fixture (data/sample_quotes.json)
    """

    def __init__(
        self,
        cache: SQLiteTTLCache,
        live_enabled: bool = False,
        finnhub_api_key: str = "",
        twelvedata_api_key: str = "",
        sample_quotes_path: Path | str = "data/sample_quotes.json",
        cache_ttl_seconds: int = 300,
        timeout_seconds: float = 8.0,
    ) -> None:
        self.cache = cache
        self.live_enabled = live_enabled
        self.finnhub_api_key = finnhub_api_key.strip()
        self.twelvedata_api_key = twelvedata_api_key.strip()
        self.sample_quotes_path = Path(sample_quotes_path)
        self.cache_ttl_seconds = cache_ttl_seconds
        self.timeout_seconds = timeout_seconds
        self._fixture_quotes = self._load_fixture()
        # Track cooldown on 429 rate limits per provider
        self._rate_limit_until: dict[str, float] = {}

    def _load_fixture(self) -> dict[str, dict[str, Any]]:
        if not self.sample_quotes_path.exists():
            return {}
        data = json.loads(self.sample_quotes_path.read_text(encoding="utf-8"))
        return {k.upper(): v for k, v in data.get("quotes", {}).items()}

    def _is_rate_limited(self, provider: str) -> bool:
        return time.time() < self._rate_limit_until.get(provider, 0.0)

    def _mark_rate_limited(self, provider: str, cooldown_seconds: float = 60.0) -> None:
        self._rate_limit_until[provider] = time.time() + cooldown_seconds
        logger.warning("Provider '%s' hit HTTP 429; cooling down for %.0fs", provider, cooldown_seconds)

    def _fetch_finnhub(self, ticker: str) -> dict[str, Any] | None:
        if not self.finnhub_api_key or "." in ticker or self._is_rate_limited("finnhub"):
            return None
        url = "https://finnhub.io/api/v1/quote"
        params = {"symbol": ticker, "token": self.finnhub_api_key}
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                resp = client.get(url, params=params)
                if resp.status_code == 429:
                    self._mark_rate_limited("finnhub")
                    return None
                resp.raise_for_status()
                d = resp.json()
            price = float(d.get("c") or 0.0)
            if price <= 0:
                return None
            prev_close = float(d.get("pc") or price)
            pct = float(d.get("dp") if d.get("dp") is not None else ((price - prev_close) / prev_close * 100 if prev_close else 0.0))
            return {
                "ticker": ticker,
                "company_name": ticker,
                "price": round(price, 2),
                "prev_close": round(prev_close, 2),
                "daily_change_pct": round(pct, 2),
                "volume": 0,
                "avg_volume_20d": 0,
                "volume_ratio": 1.0,
                "volume_zscore": 0.0,
                "rsi_14": 50.0,
                "ma20": 0.0,
                "ma50": 0.0,
                "ma200": 0.0,
                "pe_ratio": 0.0,
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "source": "finnhub",
            }
        except Exception as exc:
            logger.warning("Finnhub quote failed for %s: %s", ticker, exc)
            return None

    def _fetch_twelvedata(self, ticker: str) -> dict[str, Any] | None:
        if not self.twelvedata_api_key or self._is_rate_limited("twelvedata"):
            return None
        url = "https://api.twelvedata.com/time_series"
        params = {
            "symbol": ticker,
            "interval": "1day",
            "outputsize": 60,
            "apikey": self.twelvedata_api_key,
        }
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                resp = client.get(url, params=params)
                if resp.status_code == 429:
                    self._mark_rate_limited("twelvedata")
                    return None
                resp.raise_for_status()
                d = resp.json()
            if str(d.get("code")) == "429":
                self._mark_rate_limited("twelvedata")
                return None
            values = d.get("values") or []
            if len(values) < 2:
                return None
            # Twelve Data returns newest first
            values_asc = list(reversed(values))
            closes = [float(v["close"]) for v in values_asc]
            volumes = [float(v.get("volume") or 0.0) for v in values_asc]
            price = closes[-1]
            prev_close = closes[-2]
            pct = ((price - prev_close) / prev_close * 100.0) if prev_close else 0.0
            avg_vol_20 = (sum(volumes[-21:-1]) / len(volumes[-21:-1])) if len(volumes) > 1 else volumes[-1]
            vol_ratio = (volumes[-1] / avg_vol_20) if avg_vol_20 > 0 else 1.0
            return {
                "ticker": ticker,
                "company_name": d.get("meta", {}).get("name", ticker),
                "price": round(price, 2),
                "prev_close": round(prev_close, 2),
                "daily_change_pct": round(pct, 2),
                "volume": int(volumes[-1]),
                "avg_volume_20d": int(avg_vol_20),
                "volume_ratio": round(vol_ratio, 2),
                "volume_zscore": _compute_volume_zscore(volumes),
                "rsi_14": _compute_rsi_14(closes),
                "ma20": round(sum(closes[-20:]) / min(20, len(closes)), 2),
                "ma50": round(sum(closes[-50:]) / min(50, len(closes)), 2),
                "ma200": round(sum(closes) / len(closes), 2),
                "pe_ratio": 0.0,
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "source": "twelvedata",
            }
        except Exception as exc:
            logger.warning("Twelve Data failed for %s: %s", ticker, exc)
            return None

    def search_symbols(self, query: str, limit: int = 8) -> list[dict[str, str]]:
        """Search stocks, ETFs, indices, crypto, and futures globally across all exchanges."""
        cleaned = (query or "").strip()
        if not cleaned or not self.live_enabled:
            return []
        cache_key = f"symsearch:{cleaned.lower()}:{limit}"
        cached = self.cache.get(cache_key)
        if isinstance(cached, list):
            return cached
        _, suggestions = self._resolve_symbol_via_yfinance(cleaned, limit=limit)
        if suggestions:
            self.cache.set(cache_key, suggestions, ttl_seconds=1800, namespace="symsearch")
        return suggestions

    def _resolve_symbol_via_yfinance(
        self, query: str, limit: int = 5
    ) -> tuple[str | None, list[dict[str, str]]]:
        """Resolve company names or ambiguous prefixes across all global exchanges via yfinance Search."""
        if self._is_rate_limited("yfinance"):
            return None, []
        try:
            import yfinance as yf

            search = yf.Search(query)
            quotes = getattr(search, "quotes", None) or []
            equities = [
                q for q in quotes
                if q.get("symbol")
                and str(q.get("quoteType", "")).upper()
                in ("EQUITY", "ETF", "CRYPTOCURRENCY", "FUTURE", "INDEX", "")
            ]
            suggestions = [
                {
                    "symbol": str(q["symbol"]),
                    "name": str(q.get("shortname") or q.get("longname") or q["symbol"]),
                    "exchange": str(q.get("exchange") or ""),
                    "type": str(q.get("quoteType") or "EQUITY"),
                }
                for q in equities[:limit]
            ]
            if not suggestions:
                return None, []
            return suggestions[0]["symbol"], suggestions
        except Exception as exc:
            logger.warning("yfinance Search failed for '%s': %s", query, exc)
            return None, []

    def _fetch_yfinance(self, ticker: str, display_name: str | None = None) -> dict[str, Any] | None:
        if self._is_rate_limited("yfinance"):
            return None
        try:
            import yfinance as yf

            yf_ticker = yf.Ticker(ticker)
            hist = yf_ticker.history(period="6mo", interval="1d", auto_adjust=True)
            if hist is None or hist.empty:
                return None
            # Drop NaN closing rows (common on NSE/BSE partial intraday bars)
            hist = hist.dropna(subset=["Close"])
            if len(hist) < 2:
                return None
            closes = [float(x) for x in hist["Close"].tolist() if math.isfinite(float(x))]
            raw_vols = [float(x) if math.isfinite(float(x)) else 0.0 for x in hist["Volume"].tolist()]
            if len(closes) < 2:
                return None
            volumes = raw_vols[-len(closes):]
            price = closes[-1]
            prev_close = closes[-2]
            if price <= 0 or prev_close <= 0:
                return None
            pct = ((price - prev_close) / prev_close * 100.0) if prev_close else 0.0
            avg_vol_20 = (sum(volumes[-21:-1]) / len(volumes[-21:-1])) if len(volumes) > 1 else volumes[-1]
            vol_ratio = (volumes[-1] / avg_vol_20) if avg_vol_20 > 0 else 1.0
            if not math.isfinite(vol_ratio):
                vol_ratio = 1.0
            currency = infer_currency_for_ticker(ticker)
            return {
                "ticker": ticker,
                "company_name": display_name or ticker,
                "currency": currency,
                "price": round(price, 2),
                "prev_close": round(prev_close, 2),
                "daily_change_pct": round(pct, 2),
                "volume": int(volumes[-1]),
                "avg_volume_20d": int(avg_vol_20),
                "volume_ratio": round(vol_ratio, 2),
                "volume_zscore": _compute_volume_zscore(volumes),
                "rsi_14": _compute_rsi_14(closes),
                "ma20": round(sum(closes[-20:]) / min(20, len(closes)), 2),
                "ma50": round(sum(closes[-50:]) / min(50, len(closes)), 2),
                "ma200": round(sum(closes[-200:]) / min(200, len(closes)), 2),
                "pe_ratio": 0.0,
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "source": "yfinance",
            }
        except Exception as exc:
            if "429" in str(exc) or "Too Many Requests" in str(exc):
                self._mark_rate_limited("yfinance")
            else:
                logger.warning("yfinance failed for %s: %s", ticker, exc)
            return None

    def _get_offline(self, ticker: str) -> dict[str, Any] | None:
        raw = self._fixture_quotes.get(ticker)
        if not raw:
            return None
        out = dict(raw)
        vol = float(out.get("volume") or 0)
        avg = float(out.get("avg_volume_20d") or 0)
        out["volume_ratio"] = round(vol / avg, 2) if avg > 0 else 1.0
        out["source"] = "offline_fixture"
        return out

    def get_quote_and_technicals(self, ticker: str, force_live: bool = False) -> dict[str, Any]:
        """Return unified quote + OHLCV technicals via cache -> Finnhub/TwelveData/yfinance -> fixture."""
        norm = ticker.upper().strip()
        cache_key = f"quote:{norm}"

        if self.live_enabled or force_live:
            cached = self.cache.get(cache_key)
            if isinstance(cached, dict) and cached.get("price"):
                copy = dict(cached)
                copy["cache_hit"] = True
                return copy

            # For global exchange suffixes (.NS/.BO/.DE/.L/.T/.HK/etc.), prefer TwelveData / yfinance directly
            is_global_suffix = "." in norm or "=" in norm or "-" in norm
            data: dict[str, Any] | None = None
            if not is_global_suffix:
                data = self._fetch_finnhub(norm)
                # Enrich missing volume/technicals via Twelve Data or yfinance when available
                if data is not None and data.get("avg_volume_20d", 0) == 0:
                    enriched = self._fetch_twelvedata(norm) or self._fetch_yfinance(norm)
                    if enriched is not None:
                        enriched["price"] = data["price"]
                        enriched["daily_change_pct"] = data["daily_change_pct"]
                        enriched["source"] = f"finnhub+{enriched['source']}"
                        data = enriched
            if data is None:
                data = self._fetch_twelvedata(norm)
            if data is None:
                data = self._fetch_yfinance(norm)
            # Dynamic global symbol resolution for ANY country/exchange name (e.g., ADANI, TOYOTA, SAMSUNG, SAP)
            if data is None:
                resolved_symbol, suggestions = self._resolve_symbol_via_yfinance(norm)
                if resolved_symbol and resolved_symbol.upper() != norm:
                    top_name = suggestions[0]["name"] if suggestions else resolved_symbol
                    resolved_data = self._fetch_yfinance(resolved_symbol, display_name=top_name)
                    if resolved_data is not None:
                        resolved_data["resolved_from"] = norm
                        resolved_data["suggested_tickers"] = suggestions
                        resolved_data["source"] = "yfinance_resolved"
                        data = resolved_data

            if data is not None:
                self.cache.set(cache_key, data, ttl_seconds=self.cache_ttl_seconds, namespace="quotes")
                return data

        offline = self._get_offline(norm)
        if offline is not None:
            return offline

        return {
            "ticker": norm,
            "error": (
                f"No exact quote found for '{norm}'. "
                "Try an exchange symbol (e.g., TATACONSUM.NS, TATASTEEL.NS, TCS.NS, RELIANCE.NS, NVDA)."
            ),
            "available_tickers": sorted(self._fixture_quotes.keys()),
            "source": "unavailable",
        }
