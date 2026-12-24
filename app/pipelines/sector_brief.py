"""Sector-wise and country-wise live Adversarial Bull / Red-Team Bear Brief generator."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.core.schemas import DailyMarketBrief
from app.retrieval.time_parser import parse_as_of_datetime
from app.services import PlatformServices

COUNTRY_REGIONS: dict[str, str] = {
    "All Global": "US",
    "United States": "US",
    "India": "IN",
    "United Kingdom": "GB",
    "Europe": "EU",
    "Japan": "US",
    "Hong Kong": "US",
}

COUNTRY_QUERY_PREFIX: dict[str, str] = {
    "All Global": "global",
    "United States": "US Wall Street",
    "India": "India NSE BSE Sensex Nifty",
    "United Kingdom": "UK FTSE London",
    "Europe": "Europe STOXX ECB",
    "Japan": "Japan Nikkei Tokyo",
    "Hong Kong": "Hong Kong Hang Seng China",
}

SECTOR_KEYWORDS: dict[str, str] = {
    "All Sectors": "stock market bull run rally earnings",
    "AI & Semiconductors": "AI semiconductor chip stocks NVIDIA TSMC AMD",
    "Technology & Cloud": "technology cloud software stocks earnings",
    "Power & Energy": "power energy renewables utility stocks",
    "Banking & Finance": "banking finance stocks earnings interest rates",
    "Autos & EV": "auto EV automotive stocks deliveries",
    "Metals & Mining": "metals mining steel copper gold stocks",
    "Healthcare & Pharma": "healthcare pharma biotech stocks",
    "Consumer & Retail": "consumer retail FMCG stocks earnings",
}

# Known representative watchlist tickers per (Country, Sector) for local/offline fixture filtering
SECTOR_TICKERS: dict[str, list[str]] = {
    "AI & Semiconductors": ["NVDA", "TSM", "AMD", "ASML", "MU", "INTC"],
    "Technology & Cloud": ["MSFT", "AAPL", "GOOGL", "META", "AMZN", "TCS.NS", "INFY.NS", "SAP.DE"],
    "Power & Energy": ["ADANIPOWER.NS", "ADANIGREEN.NS", "TATAPOWER.NS", "NTPC.NS", "RELIANCE.NS"],
    "Banking & Finance": ["HDFCBANK.NS", "ICICIBANK.NS", "SBIN.NS", "JPM", "HSBA.L", "HSBC"],
    "Autos & EV": ["TSLA", "TATAMOTORS.NS", "TMPV.NS", "TM", "7203.T"],
    "Metals & Mining": ["TATASTEEL.NS", "BHP", "BHP.AX", "GC=F"],
    "Healthcare & Pharma": ["AZN.L", "LLY", "SUNPHARMA.NS"],
    "Consumer & Retail": ["AAPL", "TATACONSUM.NS", "ITC.NS", "AMZN", "NFLX"],
}

COUNTRY_SUFFIXES: dict[str, tuple[str, ...]] = {
    "India": (".NS", ".BO"),
    "United Kingdom": (".L",),
    "Europe": (".DE", ".PA", ".AS", ".MI", ".MC", ".F"),
    "Japan": (".T",),
    "Hong Kong": (".HK",),
    "United States": (),
}


def list_brief_filters() -> dict[str, list[str]]:
    return {
        "countries": list(COUNTRY_REGIONS.keys()),
        "sectors": list(SECTOR_KEYWORDS.keys()),
    }


async def generate_scoped_brief(
    services: PlatformServices,
    country: str = "All Global",
    sector: str = "All Sectors",
    as_of_date: str | None = None,
    refresh: bool = True,
    trace_id: str = "",
) -> DailyMarketBrief:
    """Generate a live Bull vs. Red-Team Bear brief scoped by country and/or sector."""
    norm_country = country if country in COUNTRY_REGIONS else "All Global"
    norm_sector = sector if sector in SECTOR_KEYWORDS else "All Sectors"

    # Global + All Sectors without refresh reuses existing cached brief
    if norm_country == "All Global" and norm_sector == "All Sectors":
        return await services.get_or_generate_latest_brief(
            refresh=refresh,
            as_of_date=as_of_date,
            trace_id=trace_id,
        )

    as_of_dt: datetime | None = parse_as_of_datetime(as_of_date) if as_of_date else None
    region = COUNTRY_REGIONS[norm_country]
    scope_label = f"{norm_country} · {norm_sector}"

    # When live mode is ON and no historical cutoff is pinned, pull fresh RSS headlines for this country + sector
    live_tickers: list[str] = []
    if services.settings.live_data_enabled and as_of_dt is None:
        c_prefix = COUNTRY_QUERY_PREFIX[norm_country]
        s_kw = SECTOR_KEYWORDS[norm_sector]
        rss_query = f"{c_prefix} {s_kw}".strip()
        articles, src = services.rss_connector.fetch_headlines(
            topic_or_ticker=rss_query,
            limit=12,
            region=region,
        )
        if src in ("google_news_rss", "cache:google_news_rss") and articles:
            # Tag articles with a clean scope token + extracted tickers so retrieval filters tightly
            scope_tag = (
                f"{norm_country.split()[0].upper()}-{norm_sector.split()[0].upper()}"
                .replace("&", "")
            )
            tagged = []
            for a in articles:
                tks = list(dict.fromkeys([t.upper() for t in a.tickers if t != "MKT"] + [scope_tag]))
                tagged.append(a.model_copy(update={"tickers": tks[:6]}))
            services.news_pipeline.ingest(tagged, trace_id=trace_id or "sector_brief")
            live_tickers.append(scope_tag)

    # Combine scope tag with representative sector/country tickers
    candidate_tickers = list(live_tickers)
    if norm_sector in SECTOR_TICKERS:
        for t in SECTOR_TICKERS[norm_sector]:
            if norm_country == "All Global":
                candidate_tickers.append(t)
            elif norm_country == "United States" and "." not in t:
                candidate_tickers.append(t)
            elif norm_country in COUNTRY_SUFFIXES and COUNTRY_SUFFIXES[norm_country]:
                if t.endswith(COUNTRY_SUFFIXES[norm_country]):
                    candidate_tickers.append(t)

    # Fall back gracefully to watchlist if a specific combination had zero local symbols
    if not candidate_tickers:
        candidate_tickers = services.drift_detector.get_watchlist_tickers()

    brief = await services.brief_generator.generate_brief(
        tickers=list(dict.fromkeys(candidate_tickers)),
        as_of_date=as_of_dt,
        trace_id=trace_id,
        persist=False,
    )
    # Prefix summary clearly with the active Country · Sector scope
    return brief.model_copy(
        update={
            "executive_summary": f"[{scope_label}] {brief.executive_summary}",
        }
    )
