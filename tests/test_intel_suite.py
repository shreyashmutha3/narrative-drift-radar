"""Tests for Tone Drift Timeline, Historical Event Backtester, Peer Comparison & /intel API."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.main import app
from app.pipelines.chart_analysis import build_chart_analysis_from_ohlcv
from app.pipelines.intel_suite import (
    build_peer_comparison,
    compute_events_from_ohlcv,
    compute_tone_timeline,
)
from app.services import PlatformServices, get_services


def test_tone_timeline_enforces_bitemporal_no_leakage(services: PlatformServices) -> None:
    """AMD delayed memo (Dec 8 event, Dec 20 ingested) must not leak into Dec 12 tone history."""
    early = compute_tone_timeline(
        services.ledger,
        "AMD",
        as_of_date=datetime(2026, 12, 12, 23, 59, 59, tzinfo=timezone.utc),
    )
    assert all("thermal" not in p.summary.lower() for p in early.points)

    post = compute_tone_timeline(
        services.ledger,
        "AMD",
        as_of_date=datetime(2026, 12, 22, 23, 59, 59, tzinfo=timezone.utc),
    )
    assert any("thermal" in p.summary.lower() for p in post.points)

    # NVDA shifts from definitive bullish -> hedged/bearish packaging note -> deteriorating trend
    nvda = compute_tone_timeline(services.ledger, "NVDA")
    assert len(nvda.points) >= 2
    assert nvda.certainty_delta_pct < 0
    assert nvda.trend_label == "deteriorating"


def test_compute_events_from_ohlcv_forward_returns() -> None:
    """Synthetic 50-bar series with 1 clear high-volume shock day verifies +1d/+5d/+20d math."""
    dates = [f"2026-01-{i+1:02d}" if i < 31 else f"2026-02-{i-30:02d}" for i in range(50)]
    closes = [100.0] * 50
    volumes = [1_000_000.0] * 50
    # Inject a +5% shock on index 25 with 2.5x volume
    closes[25] = 105.0
    volumes[25] = 2_500_000.0
    closes[26] = 107.1  # +2.0% fwd 1d
    closes[30] = 110.25  # +5.0% fwd 5d
    closes[45] = 115.5  # +10.0% fwd 20d

    events = compute_events_from_ohlcv(dates, closes, volumes)
    assert len(events) >= 1
    ev = next(e for e in events if e.date == dates[25])
    assert ev.event_return_pct == 5.0
    assert ev.volume_ratio == 2.5
    assert ev.fwd_1d_pct == 2.0
    assert ev.fwd_5d_pct == 5.0
    assert ev.fwd_20d_pct == 10.0


def test_peer_comparison_and_intel_endpoints(services: PlatformServices) -> None:
    """Peer comparison & /intel, /tone-history, /peers, /backtest routes return valid JSON."""
    peers = build_peer_comparison(services.market_data, services.drift_detector, "NVDA")
    assert peers.sector == "AI Semiconductors"
    assert any(p.ticker == "NVDA" and p.is_target for p in peers.peers)
    assert peers.relative_move_pct is not None

    app.dependency_overrides[get_services] = lambda: services
    try:
        client = TestClient(app)

        r_intel = client.get("/intel/NVDA")
        assert r_intel.status_code == 200
        body = r_intel.json()
        assert body["ticker"] == "NVDA"
        assert len(body["tone_history"]["points"]) >= 2
        assert len(body["peers"]["peers"]) >= 4

        assert client.get("/tone-history/AMD?as_of_date=2026-12-12").status_code == 200
        assert client.get("/tone-history/AMD?as_of_date=bad-date").status_code == 400
        assert client.get("/peers/NVDA").status_code == 200
        assert client.get("/backtest/NVDA").status_code == 200
        assert client.get("/chart/NVDA?range=3mo").status_code == 200
        assert client.get("/chart/NVDA?range=99y").status_code == 422
        assert client.get("/chart/INVALID%20TICKER").status_code == 400
        assert client.get("/intel/INVALID%20TICKER").status_code == 400
    finally:
        app.dependency_overrides.clear()


def test_chart_analysis_detects_spikes_news_and_pit_cutoff(services: PlatformServices) -> None:
    """Verify volume spike detection, bearish-vs-up divergence, silent spike & as_of_date cutoff."""
    # Build 30 weekday-like dates covering Dec 2026
    dates = [f"2026-11-{d:02d}" for d in range(15, 31)] + [f"2026-12-{d:02d}" for d in range(1, 25)]
    closes = [140.0] * len(dates)
    volumes = [1_000_000.0] * len(dates)

    # Silent spike on Dec 10 (no NVDA article that day)
    idx_silent = dates.index("2026-12-10")
    closes[idx_silent] = 143.0
    volumes[idx_silent] = 2_400_000.0

    # Divergence anomaly on Dec 23 (bearish/hedged NVDA packaging article + +2.8% jump on 2.6x vol)
    idx_div = dates.index("2026-12-23")
    closes[idx_div] = 147.0
    volumes[idx_div] = 2_600_000.0

    # Without cutoff: sees both Dec 23 divergence and Dec 10 silent spike
    claims_full = services.ledger.get_claims(entity="NVDA")
    chart = build_chart_analysis_from_ohlcv(
        ticker="NVDA",
        dates=dates,
        closes=closes,
        volumes=volumes,
        claims=claims_full,
        chart_range="3mo",
        currency="USD",
    )
    assert chart.spike_days_count >= 2
    assert chart.news_events_count >= 1
    by_date = {c.date: c for c in chart.candles}
    assert by_date["2026-12-10"].diagnosis == "silent_volume_spike"
    assert by_date["2026-12-23"].diagnosis == "divergence_anomaly"

    # With as_of_date=2026-12-12: Dec 23 bar & news MUST NOT leak
    cutoff = datetime(2026, 12, 12, 23, 59, 59, tzinfo=timezone.utc)
    claims_pit = services.ledger.get_claims(entity="NVDA", as_of_date=cutoff)
    chart_pit = build_chart_analysis_from_ohlcv(
        ticker="NVDA",
        dates=dates,
        closes=closes,
        volumes=volumes,
        claims=claims_pit,
        chart_range="3mo",
        as_of_date=cutoff,
    )
    assert all(c.date <= "2026-12-12" for c in chart_pit.candles)


def test_global_peer_groups_and_bare_stem_fallback(services: PlatformServices) -> None:
    """Verify regional peer groups (e.g. ADANIPOWER.NS) and bare-stem claim lookup."""
    from datetime import datetime, timezone
    from app.core.schemas import MarketArticleInput
    from app.pipelines.intel_suite import resolve_peer_group

    sector, peers = resolve_peer_group("ADANIPOWER.NS")
    assert "India" in sector
    assert "ADANIPOWER.NS" in peers
    assert "TATAPOWER.NS" in peers

    # Unknown Indian stock falls back to India Market Leaders (not NVDA/AAPL)
    fb_sector, fb_peers = resolve_peer_group("ZOMATO.NS")
    assert "India" in fb_sector
    assert "RELIANCE.NS" in fb_peers

    # Legacy bare-stem claim ingested under 'ADANIPOWER' is still returned for 'ADANIPOWER.NS'
    services.news_pipeline.ingest(
        [
            MarketArticleInput(
                article_id="art-adanipower-legacy",
                headline="Adani Power Reports Strong Thermal Plant Utilization",
                body="Adani Power confirmed higher generation dispatch and strong EBITDA visibility.",
                tickers=["ADANIPOWER"],
                publisher="Reuters",
                event_time=datetime(2026, 12, 23, 10, 0, tzinfo=timezone.utc),
                ingested_time=datetime(2026, 12, 23, 10, 5, tzinfo=timezone.utc),
            )
        ],
        trace_id="test_stem",
    )
    claims = services.ensure_live_news_for_ticker("ADANIPOWER.NS")
    assert len(claims) >= 1
    assert any("Adani Power" in c.summary for c in claims)


def test_bull_bear_no_overlap_and_sector_brief_endpoints(services: PlatformServices) -> None:
    """Bull Case must never include bearish NVDA bottleneck news; sector brief endpoints return 200."""
    import asyncio

    brief = asyncio.run(services.brief_generator.generate_brief(trace_id="no_overlap_test"))
    assert all("packaging bottlenecks" not in p.claim.lower() for p in brief.bull_case)
    assert all("…" not in p.claim[-2:] or not p.claim.endswith("potenti") for p in brief.bear_case)

    app.dependency_overrides[get_services] = lambda: services
    try:
        client = TestClient(app)
        filters = client.get("/brief/filters")
        assert filters.status_code == 200
        assert "India" in filters.json()["countries"]
        assert "Power & Energy" in filters.json()["sectors"]

        sec = client.get("/brief/sector?country=United+States&sector=AI+%26+Semiconductors")
        assert sec.status_code == 200
        assert "[United States · AI & Semiconductors]" in sec.json()["executive_summary"]
        assert client.get("/brief/sector?as_of_date=bad-date").status_code == 400
    finally:
        app.dependency_overrides.clear()
