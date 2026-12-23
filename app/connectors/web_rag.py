"""Free live web fact-checking connector via duckduckgo-search with SQLite TTL caching."""

from __future__ import annotations

from urllib.parse import urlparse

from app.core.cache import SQLiteTTLCache
from app.core.logger import get_logger
from app.core.schemas import WebEvidenceItem

logger = get_logger(__name__)

# Authoritative primary-source domains (regulators, filings, IR wires, top institutional wires)
PRIMARY_SOURCE_DOMAINS: tuple[str, ...] = (
    "sec.gov",
    "edgar",
    "investor.",
    "ir.",
    "newsroom.",
    "press.",
    "bseindia.com",
    "nseindia.com",
    "sebi.gov.in",
    "federalreserve.gov",
    "ecb.europa.eu",
    "reuters.com",
    "bloomberg.com",
    "wsj.com",
    "ft.com",
    "prnewswire.com",
    "businesswire.com",
    "globenewswire.com",
    "cnbc.com",
)


def is_primary_source_url(url: str) -> bool:
    """Classify whether a URL originates from a regulator, filing host, IR room, or tier-1 wire."""
    if not url:
        return False
    lower = url.lower()
    host = urlparse(lower).netloc
    return any(dom in host or dom in lower for dom in PRIMARY_SOURCE_DOMAINS)


def _extract_publisher(url: str) -> str:
    try:
        host = urlparse(url).netloc.lower()
        if host.startswith("www."):
            host = host[4:]
        return host or "Web"
    except Exception:
        return "Web"


class WebFactCheckConnector:
    """Searches DuckDuckGo to cross-verify trending claims against primary sources."""

    def __init__(
        self,
        cache: SQLiteTTLCache,
        live_enabled: bool = False,
        cache_ttl_seconds: int = 900,
    ) -> None:
        self.cache = cache
        self.live_enabled = live_enabled
        self.cache_ttl_seconds = cache_ttl_seconds

    def _run_ddg_raw(self, query: str, max_results: int) -> list[dict]:
        """Execute DuckDuckGo text search using maintained ddgs package (fallback: duckduckgo_search)."""
        try:
            from ddgs import DDGS
        except ImportError:
            from duckduckgo_search import DDGS  # type: ignore

        with DDGS(timeout=4) as ddgs:
            return list(ddgs.text(query, max_results=max_results))

    def search_claim(
        self,
        query: str,
        max_results: int = 5,
        force_live: bool = False,
    ) -> tuple[list[WebEvidenceItem], str]:
        """Search free web sources for fact-checking evidence with TTL cache & graceful fallback."""
        cleaned = (query or "").strip()
        if not cleaned:
            return [], "empty_query"

        if not (self.live_enabled or force_live):
            return [], "offline_disabled"

        cache_key = f"ddg:{cleaned.lower()[:120]}:{max_results}"
        cached = self.cache.get(cache_key)
        if isinstance(cached, list):
            return [WebEvidenceItem.model_validate(item) for item in cached], "cache:duckduckgo"

        try:
            raw_hits = self._run_ddg_raw(cleaned, max_results=max_results)
            items: list[WebEvidenceItem] = []
            for hit in raw_hits:
                url = str(hit.get("href") or hit.get("url") or "").strip()
                title = str(hit.get("title") or "").strip()
                snippet = str(hit.get("body") or hit.get("snippet") or "").strip()
                if not title or not url:
                    continue
                items.append(
                    WebEvidenceItem(
                        title=title[:300],
                        url=url,
                        snippet=snippet[:600],
                        publisher=_extract_publisher(url),
                        is_primary_source=is_primary_source_url(url),
                    )
                )
            if not items:
                rss_items = self._google_news_rss_fallback(cleaned, max_results=max_results)
                if rss_items:
                    items = rss_items
                    source_tag = "google_news_rss_fallback"
                else:
                    source_tag = "duckduckgo"
            else:
                source_tag = "duckduckgo"
            self.cache.set(
                cache_key,
                [i.model_dump(mode="json") for i in items],
                ttl_seconds=self.cache_ttl_seconds,
                namespace="web_rag",
            )
            return items, source_tag
        except Exception as exc:
            logger.warning("DuckDuckGo search failed for '%s': %s; trying Google News RSS fallback", cleaned[:60], exc)
            rss_items = self._google_news_rss_fallback(cleaned, max_results=max_results)
            if rss_items:
                self.cache.set(
                    cache_key,
                    [i.model_dump(mode="json") for i in rss_items],
                    ttl_seconds=self.cache_ttl_seconds,
                    namespace="web_rag",
                )
                return rss_items, "google_news_rss_fallback"
            return [], "web_search_error"

    def _google_news_rss_fallback(self, query: str, max_results: int) -> list[WebEvidenceItem]:
        """Zero-key fallback when DuckDuckGo returns 'No results found' or throttles."""
        try:
            import feedparser
            import httpx
            from urllib.parse import quote_plus

            url = f"https://news.google.com/rss/search?q={quote_plus(query)}&hl=en-US&gl=US&ceid=US:en"
            with httpx.Client(timeout=8.0, follow_redirects=True) as client:
                resp = client.get(url, headers={"User-Agent": "Mozilla/5.0 (compatible; NarrativeDriftRadar/1.0)"})
                resp.raise_for_status()
            feed = feedparser.parse(resp.text)
            items: list[WebEvidenceItem] = []
            for entry in (feed.entries or [])[:max_results]:
                raw_title = str(entry.get("title") or "").strip()
                link = str(entry.get("link") or "").strip()
                if not raw_title or not link:
                    continue
                pub = "Google News"
                src_obj = entry.get("source")
                if isinstance(src_obj, dict) and src_obj.get("title"):
                    pub = str(src_obj["title"]).strip()
                elif " - " in raw_title:
                    raw_title, pub = raw_title.rsplit(" - ", 1)
                pub_lower = pub.lower()
                is_prim = is_primary_source_url(link) or any(
                    w in pub_lower for w in ("reuters", "bloomberg", "wsj", "financial times", "cnbc", "sec", "associated press", "nasdaq", "barron")
                )
                items.append(
                    WebEvidenceItem(
                        title=raw_title.strip()[:300],
                        url=link,
                        snippet=f"Live RSS source: {pub} ({entry.get('published', '')})".strip()[:600],
                        publisher=pub.strip(),
                        is_primary_source=is_prim,
                        published_date=str(entry.get("published") or "") or None,
                    )
                )
            return items
        except Exception as exc:
            logger.warning("Google News RSS fallback failed for '%s': %s", query[:60], exc)
            return []
