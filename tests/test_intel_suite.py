"""Tests for Tone Drift Timeline, Historical Event Backtester, Peer Comparison & /intel API."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.main import app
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
        assert client.get("/intel/INVALID%20TICKER").status_code == 400
    finally:
        app.dependency_overrides.clear()
