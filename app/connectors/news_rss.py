"""Free Google News RSS connector using feedparser with SQLite TTL caching and offline fallback."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

import httpx

from app.core.cache import SQLiteTTLCache
from app.core.logger import get_logger
from app.core.schemas import MarketArticleInput
from app.pipelines.market_news import load_articles_from_json
from app.retrieval.time_parser import KNOWN_TICKERS, extract_tickers

logger = get_logger(__name__)

# Region -> Google News RSS localization parameters (hl, gl, ceid)
REGION_PARAMS: dict[str, tuple[str, str, str]] = {
    "US": ("en-US", "US", "US:en"),
    "IN": ("en-IN", "IN", "IN:en"),
    "GB": ("en-GB", "GB", "GB:en"),
    "EU": ("en-US", "DE", "DE:en"),
    "GLOBAL": ("en-US", "US", "US:en"),
}


def build_google_news_rss_url(query: str, region: str = "US") -> str:
    """Build a zero-key Google News RSS search URL."""
    hl, gl, ceid = REGION_PARAMS.get(region.upper(), REGION_PARAMS["US"])
    encoded = quote_plus(query.strip())
    return f"https://news.google.com/rss/search?q={encoded}&hl={hl}&gl={gl}&ceid={ceid}"


def _strip_html(raw: str) -> str:
    text = re.sub(r"<[^>]+>", " ", raw or "")
    return re.sub(r"\s+", " ", text).strip()


def _parse_entry_datetime(entry: Any, fallback: datetime) -> datetime:
    published = getattr(entry, "published", None) or (entry.get("published") if isinstance(entry, dict) else None)
    if published:
        try:
            dt = parsedate_to_datetime(str(published))
            return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except Exception:
            pass
    parsed = getattr(entry, "published_parsed", None) or (entry.get("published_parsed") if isinstance(entry, dict) else None)
    if parsed:
        try:
            return datetime(*parsed[:6], tzinfo=timezone.utc)
        except Exception:
            pass
    return fallback


def parse_rss_xml(
    xml_text: str,
    hint_ticker: str | None = None,
    limit: int = 10,
    ingested_time: datetime | None = None,
) -> list[MarketArticleInput]:
    """Parse RSS XML string into deterministic MarketArticleInput records with SHA-256 IDs."""
    import feedparser

    now = ingested_time or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)

    feed = feedparser.parse(xml_text)
    articles: list[MarketArticleInput] = []

    for entry in (feed.entries or [])[: max(1, limit)]:
        raw_title = str(entry.get("title", "")).strip()
        if not raw_title or len(raw_title) < 3:
            continue

        # Google News titles often end with " - Publisher"
        publisher = "Google News RSS"
        source_obj = entry.get("source")
        if isinstance(source_obj, dict) and source_obj.get("title"):
            publisher = str(source_obj["title"]).strip()
        elif " - " in raw_title:
            parts = raw_title.rsplit(" - ", 1)
            if 2 <= len(parts[1].strip()) <= 60:
                raw_title, publisher = parts[0].strip(), parts[1].strip()

        summary_html = str(entry.get("summary") or entry.get("description") or "")
        body = _strip_html(summary_html)
        if len(body) < 12:
            body = f"{raw_title} (Reported via {publisher})."

        link = str(entry.get("link") or "").strip() or None
        event_dt = _parse_entry_datetime(entry, fallback=now)

        # Deterministic SHA-256 article hash ID
        digest = hashlib.sha256(f"{raw_title.lower()}|{body}".encode("utf-8")).hexdigest()[:12]
        tickers = extract_tickers(f"{raw_title} {body}", explicit_ticker=hint_ticker)
        # Check uppercase ticker aliases directly
        if not tickers:
            upper = f"{raw_title} {body}".upper()
            tickers = [sym for alias, sym in KNOWN_TICKERS.items() if alias in upper]
        # Canonicalize any alias that slipped in via hint or explicit extraction
        tickers = [KNOWN_TICKERS.get(t.upper(), t.upper()) for t in tickers]
        tickers = list(dict.fromkeys(tickers)) or ["MKT"]

        articles.append(
            MarketArticleInput(
                article_id=f"rss-{digest}",
                headline=raw_title[:500],
                body=body[:10_000],
                tickers=tickers[:5],
                publisher=publisher[:200],
                event_time=event_dt,
                ingested_time=now,
                url=link,
                doc_type="news",
            )
        )

    return articles


class GoogleNewsRSSConnector:
    """Fetches trending financial headlines via Google News RSS with TTL caching & offline fallback."""

    def __init__(
        self,
        cache: SQLiteTTLCache,
        live_enabled: bool = False,
        cache_ttl_seconds: int = 900,
        default_region: str = "US",
        sample_news_path: Path | str = "data/sample_news.json",
        timeout_seconds: float = 10.0,
    ) -> None:
        self.cache = cache
        self.live_enabled = live_enabled
        self.cache_ttl_seconds = cache_ttl_seconds
        self.default_region = default_region
        self.sample_news_path = Path(sample_news_path)
        self.timeout_seconds = timeout_seconds

    def _offline_fallback(self, query: str | None, limit: int) -> tuple[list[MarketArticleInput], str]:
        if not self.sample_news_path.exists():
            return [], "offline_empty"
        articles = load_articles_from_json(self.sample_news_path)
        if query and query.lower() not in ("markets", "market", "finance", "stocks", "trending"):
            q_upper = query.upper().strip()
            q_lower = query.lower().strip()
            is_specific_ticker = bool(re.fullmatch(r"[A-Za-z0-9.\-^]{1,15}", query.strip())) and (
                q_upper == query.strip() or "." in query.strip()
            )
            filtered = [
                a
                for a in articles
                if q_upper in {t.upper() for t in a.tickers}
                or q_lower in a.headline.lower()
                or q_lower in a.body.lower()
            ]
            if filtered:
                articles = filtered
            elif is_specific_ticker:
                # Never masquerade unrelated company headlines as a missing ticker's news
                return [], "offline_fixture"
        articles.sort(key=lambda a: a.event_time, reverse=True)
        return articles[:limit], "offline_fixture"

    def fetch_rss_xml(self, url: str) -> str:
        """Fetch raw RSS XML synchronously using httpx with explicit user-agent."""
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (compatible; NarrativeDriftRadar/1.0; +https://github.com/example/ndr)"
            )
        }
        with httpx.Client(timeout=self.timeout_seconds, follow_redirects=True) as client:
            resp = client.get(url, headers=headers)
            if resp.status_code == 429:
                raise httpx.HTTPStatusError("Rate limited (429)", request=resp.request, response=resp)
            resp.raise_for_status()
            return resp.text

    def fetch_headlines(
        self,
        topic_or_ticker: str = "markets",
        limit: int = 10,
        region: str | None = None,
        force_live: bool = False,
    ) -> tuple[list[MarketArticleInput], str]:
        """Fetch articles from cache -> Google News RSS -> offline fixture fallback.

        Returns (articles, source_tag) where source_tag is one of:
        'google_news_rss', 'cache:google_news_rss', 'offline_fixture', 'offline_empty'.
        """
        eff_region = (region or self.default_region).upper()
        norm_topic = (topic_or_ticker or "markets").strip()
        cache_key = f"rss:{eff_region}:{norm_topic.lower()}:{limit}"

        if not (self.live_enabled or force_live):
            return self._offline_fallback(norm_topic, limit=limit)

        cached = self.cache.get(cache_key)
        if isinstance(cached, list) and cached:
            return [MarketArticleInput.model_validate(item) for item in cached], "cache:google_news_rss"

        # Detect if input looks like an exchange ticker symbol (US or global suffix like .NS/.DE/.T/.HK)
        is_ticker = (
            bool(re.fullmatch(r"[A-Za-z0-9]{1,8}(?:\.[A-Za-z]{1,3})?", norm_topic))
            and norm_topic.lower() not in (
                "markets", "market", "stocks", "news", "finance", "india", "tech", "crypto", "macro",
            )
        )
        canonical_hint = KNOWN_TICKERS.get(norm_topic.upper(), norm_topic.upper()) if is_ticker else None
        if is_ticker:
            # Strip exchange suffix for cleaner RSS news search (e.g. "7203.T" -> "7203", "RELIANCE.NS" -> "RELIANCE")
            clean_query = norm_topic.split(".")[0].upper()
            rss_query = f"{clean_query} stock earnings"
        elif len(norm_topic.split()) >= 3:
            rss_query = norm_topic
        else:
            rss_query = f"{norm_topic} stock market"
        url = build_google_news_rss_url(rss_query, region=eff_region)

        try:
            xml_text = self.fetch_rss_xml(url)
            articles = parse_rss_xml(
                xml_text,
                hint_ticker=canonical_hint,
                limit=limit,
            )
            if not articles:
                logger.warning("Google News RSS returned 0 items for '%s'; falling back to fixtures", norm_topic)
                return self._offline_fallback(norm_topic, limit=limit)

            self.cache.set(
                cache_key,
                [a.model_dump(mode="json") for a in articles],
                ttl_seconds=self.cache_ttl_seconds,
                namespace="rss",
            )
            return articles, "google_news_rss"
        except Exception as exc:
            logger.warning("Google News RSS fetch failed (%s); falling back to offline fixture", exc)
            return self._offline_fallback(norm_topic, limit=limit)
