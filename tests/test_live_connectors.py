"""Unit & integration tests for free live connectors, SQLite TTL cache, 3-gate Reality Analyzer, and live endpoints."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app.connectors.market_data import UnifiedMarketDataConnector
from app.connectors.news_rss import GoogleNewsRSSConnector, parse_rss_xml
from app.connectors.web_rag import WebFactCheckConnector, is_primary_source_url
from app.core.cache import SQLiteTTLCache
from app.main import app
from app.mcp_server.tools import FinanceMCPTools
from app.pipelines.reality_analyzer import RealityAnalyzer
from app.services import PlatformServices, get_services

SAMPLE_RSS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Google News - Financial Markets</title>
    <item>
      <title>NVIDIA Reports Record Q4 Guidance After Blackwell Ramp - Reuters</title>
      <link>https://www.reuters.com/technology/nvda-q4-guidance</link>
      <pubDate>Wed, 23 Dec 2026 14:30:00 GMT</pubDate>
      <description>&lt;p&gt;NVIDIA raised Q4 guidance above Wall Street consensus on strong Blackwell rack shipments.&lt;/p&gt;</description>
      <source url="https://www.reuters.com">Reuters</source>
    </item>
    <item>
      <title>Viral Reddit Rumor Claims AAPL Could Soar on Unconfirmed Mystery Gadget - RandomBlog</title>
      <link>https://randomblog.example/aapl-rumor</link>
      <pubDate>Wed, 23 Dec 2026 13:00:00 GMT</pubDate>
      <description>Social media chatter speculates about an unconfirmed product launch.</description>
      <source url="https://randomblog.example">RandomBlog</source>
    </item>
  </channel>
</rss>
"""


def test_sqlite_ttl_cache_hit_and_expiry(tmp_path: Path) -> None:
    cache = SQLiteTTLCache(db_path=tmp_path / "cache.db", default_ttl_seconds=60)
    cache.set("quote:NVDA", {"price": 146.82}, ttl_seconds=10, namespace="quotes", now_ts=1000.0)

    # Valid before expiry
    assert cache.get("quote:NVDA", now_ts=1005.0) == {"price": 146.82}
    # Expired at/after TTL
    assert cache.get("quote:NVDA", now_ts=1010.5) is None
    assert cache.count() == 0


def test_parse_rss_xml_and_caching_and_429_fallback(tmp_path: Path) -> None:
    cache = SQLiteTTLCache(db_path=tmp_path / "cache.db")
    parsed = parse_rss_xml(SAMPLE_RSS_XML, limit=5, ingested_time=datetime(2026, 12, 23, 19, 0, tzinfo=timezone.utc))
    assert len(parsed) == 2
    assert parsed[0].article_id.startswith("rss-")
    assert parsed[0].publisher == "Reuters"
    assert "NVDA" in parsed[0].tickers
    assert parsed[0].event_time.year == 2026

    # Live fetch -> populates cache
    calls = {"count": 0}
    rss = GoogleNewsRSSConnector(
        cache=cache,
        live_enabled=True,
        cache_ttl_seconds=900,
        sample_news_path=Path("data/sample_news.json"),
    )

    def fake_fetch(_url: str) -> str:
        calls["count"] += 1
        return SAMPLE_RSS_XML

    rss.fetch_rss_xml = fake_fetch  # type: ignore[method-assign]
    arts1, src1 = rss.fetch_headlines("markets", limit=5)
    assert src1 == "google_news_rss"
    assert len(arts1) == 2
    assert calls["count"] == 1

    # Second call hits SQLite TTL cache (0 extra network calls)
    arts2, src2 = rss.fetch_headlines("markets", limit=5)
    assert src2 == "cache:google_news_rss"
    assert len(arts2) == 2
    assert calls["count"] == 1

    # Simulated HTTP 429 falls back cleanly to offline fixtures
    def fake_429(_url: str) -> str:
        req = httpx.Request("GET", _url)
        resp = httpx.Response(429, request=req)
        raise httpx.HTTPStatusError("Too Many Requests", request=req, response=resp)

    rss_429 = GoogleNewsRSSConnector(
        cache=SQLiteTTLCache(db_path=tmp_path / "cache2.db"),
        live_enabled=True,
        sample_news_path=Path("data/sample_news.json"),
    )
    rss_429.fetch_rss_xml = fake_429  # type: ignore[method-assign]
    arts_fb, src_fb = rss_429.fetch_headlines("NVDA", limit=3)
    assert src_fb == "offline_fixture"
    assert len(arts_fb) >= 1


def test_market_data_429_fallback_chain_and_cache(tmp_path: Path) -> None:
    cache = SQLiteTTLCache(db_path=tmp_path / "mkt_cache.db")
    connector = UnifiedMarketDataConnector(
        cache=cache,
        live_enabled=True,
        finnhub_api_key="fake_key",
        twelvedata_api_key="fake_td_key",
        sample_quotes_path=Path("data/sample_quotes.json"),
        cache_ttl_seconds=300,
    )

    # Finnhub returns 429 -> falls back to Twelve Data -> yfinance -> offline fixture
    def fake_finnhub_429(_ticker: str):
        connector._mark_rate_limited("finnhub", cooldown_seconds=60.0)
        return None

    connector._fetch_finnhub = fake_finnhub_429  # type: ignore[method-assign]
    connector._fetch_twelvedata = lambda _t: None  # type: ignore[method-assign]
    connector._fetch_yfinance = lambda _t: None  # type: ignore[method-assign]

    res = connector.get_quote_and_technicals("NVDA")
    assert res["source"] == "offline_fixture"
    assert res["price"] > 0
    assert connector._is_rate_limited("finnhub") is True

    # Global/Indian .NS ticker bypasses Finnhub and hits yfinance directly
    called_finnhub_for_ns = {"flag": False}

    def watch_finnhub(t: str):
        called_finnhub_for_ns["flag"] = True
        return None

    connector._fetch_finnhub = watch_finnhub  # type: ignore[method-assign]
    connector._fetch_yfinance = lambda t: {  # type: ignore[method-assign]
        "ticker": t,
        "price": 1295.4,
        "prev_close": 1270.0,
        "daily_change_pct": 2.0,
        "volume": 5000000,
        "avg_volume_20d": 3200000,
        "volume_ratio": 1.56,
        "volume_zscore": 1.9,
        "rsi_14": 61.2,
        "ma20": 1250.0,
        "ma50": 1210.0,
        "ma200": 1180.0,
        "source": "yfinance",
    }
    in_res = connector.get_quote_and_technicals("RELIANCE.NS")
    assert called_finnhub_for_ns["flag"] is False
    assert in_res["source"] == "yfinance"
    # Subsequent call hits cache
    in_res_cached = connector.get_quote_and_technicals("RELIANCE.NS")
    assert in_res_cached.get("cache_hit") is True


def test_web_fact_check_connector_mocked_ddg_and_primary_detection(tmp_path: Path) -> None:
    assert is_primary_source_url("https://www.sec.gov/Archives/edgar/data/1045810") is True
    assert is_primary_source_url("https://www.reuters.com/markets/us/nvda") is True
    assert is_primary_source_url("https://random-meme-blog.example/post") is False

    cache = SQLiteTTLCache(db_path=tmp_path / "web_cache.db")
    web = WebFactCheckConnector(cache=cache, live_enabled=True, cache_ttl_seconds=900)
    web._run_ddg_raw = lambda q, max_results: [  # type: ignore[method-assign]
        {
            "title": "SEC Form 8-K Filing — TSMC CoWoS Capacity Update",
            "href": "https://www.sec.gov/Archives/edgar/sample-8k",
            "body": "Official filing disclosing 6% Q1 CoWoS-L wafer output adjustment.",
        },
        {
            "title": "Forum speculation thread",
            "href": "https://forum.example/thread/123",
            "body": "Unverified retail trader post.",
        },
    ]

    items, src = web.search_claim("TSMC CoWoS-L output cut", max_results=3)
    assert src == "duckduckgo"
    assert len(items) == 2
    assert items[0].is_primary_source is True
    assert items[1].is_primary_source is False

    # Second call uses cache
    items2, src2 = web.search_claim("TSMC CoWoS-L output cut", max_results=3)
    assert src2 == "cache:duckduckgo"
    assert len(items2) == 2


def test_three_gate_reality_analyzer_verdicts(services: PlatformServices) -> None:
    analyzer = RealityAnalyzer(
        retriever=services.retriever,
        market_data=services.market_data,
        web_fact_checker=services.web_fact_checker,
    )

    # 1. STRUCTURAL_CATALYST: TSM filing cut + -4.1% move on high volume ratio (2.63x)
    tsm_res = analyzer.analyze_headline(
        headline="TSMC Cuts Q1 CoWoS-L Wafer Output Outlook by 6% Amid Thermal-Cycling Yield Defects",
        body="TSMC disclosed a sharp guidance setback cutting Q1 wafer output by 6%.",
        ticker="TSM",
        publisher="Reuters Institutional",
        doc_type="filing",
        use_web_search=False,
    )
    assert tsm_res.impact_verdict == "STRUCTURAL_CATALYST"
    assert tsm_res.primary_source_verified is True
    assert tsm_res.signal_vs_noise_score >= 70
    assert "What happened:" in tsm_res.plain_english_explanation

    # 2. UNPRICED_ANOMALY: NVDA bearish/hedged packaging bottleneck news yet +2.8% on 1.86x vol
    nvda_res = analyzer.analyze_headline(
        headline="NVIDIA Warns of Blackwell Packaging Bottlenecks, Cuts Margin Guidance Tone",
        body="Management cautioned packaging delays and lowered margin outlook.",
        ticker="NVDA",
        publisher="Financial Times",
        doc_type="news",
        use_web_search=False,
    )
    assert nvda_res.impact_verdict == "UNPRICED_ANOMALY"
    assert nvda_res.primary_source_verified is True

    # 3. NOISE_OR_HYPE: Unverified rumor blog headline
    hype_res = analyzer.analyze_headline(
        headline="Viral Reddit Rumor Claims AAPL Could Soar on Secret Gadget",
        body="Unconfirmed social media speculation and anonymous post chatter.",
        ticker="AAPL",
        publisher="RandomMemeBlog",
        doc_type="news",
        use_web_search=False,
    )
    assert hype_res.impact_verdict == "NOISE_OR_HYPE"
    assert hype_res.primary_source_verified is False
    assert hype_res.signal_vs_noise_score <= 40


def test_live_fastapi_endpoints_and_mcp_tools(services: PlatformServices) -> None:
    app.dependency_overrides[get_services] = lambda: services
    try:
        client = TestClient(app)

        tr = client.get("/trending?topic=markets&limit=5")
        assert tr.status_code == 200
        tr_body = tr.json()
        assert tr_body["count"] == 5
        assert tr_body["live_data_used"] is False
        assert len(tr_body["items"]) == 5

        an = client.get("/analyze/NVDA")
        assert an.status_code == 200
        an_body = an.json()
        assert an_body["ticker"] == "NVDA"
        assert an_body["quote"]["price"] > 0
        assert an_body["divergence"]["classification"] == "unpriced_anomaly"
        assert an_body["reality_check"]["impact_verdict"] in {
            "STRUCTURAL_CATALYST",
            "SHORT_TERM_SWING",
            "NOISE_OR_HYPE",
            "UNPRICED_ANOMALY",
        }

        rs = client.post(
            "/research",
            json={"claim": "TSMC cut Q1 CoWoS-L wafer output outlook by 6%", "ticker": "TSM"},
        )
        assert rs.status_code == 200
        rs_body = rs.json()
        assert rs_body["primary_source_verified"] is True
        assert rs_body["impact_verdict"] == "STRUCTURAL_CATALYST"
        assert len(rs_body["citations"]) >= 1

        # Dashboard root & approvals list endpoint
        dash = client.get("/")
        assert dash.status_code == 200
        assert "Narrative Drift &amp; Contradiction Radar" in dash.text
        approvals = client.get("/approvals")
        assert approvals.status_code == 200
        assert isinstance(approvals.json(), list)

        # New FastMCP tools
        tools = FinanceMCPTools(services)
        mcp_tr = tools.get_trending_news_analysis("TSM", limit=3)
        assert mcp_tr["count"] >= 1
        mcp_res = asyncio.run(tools.deep_research_claim("NVIDIA Blackwell packaging bottlenecks", ticker="NVDA"))
        assert mcp_res["ticker"] == "NVDA"
        assert mcp_res["impact_verdict"] in {
            "STRUCTURAL_CATALYST",
            "SHORT_TERM_SWING",
            "NOISE_OR_HYPE",
            "UNPRICED_ANOMALY",
        }
    finally:
        app.dependency_overrides.clear()
