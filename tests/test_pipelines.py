"""Unit tests for idempotent ingestion, bi-temporal claim ledger, drift, and supply-chain ripples."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from app.core.schemas import MarketArticleInput
from app.pipelines.claim_extractor import compute_hedging_score
from app.pipelines.market_news import load_articles_from_json, load_filing_file
from app.services import PlatformServices


def test_idempotent_ingestion_skips_duplicates(services: PlatformServices) -> None:
    """Re-ingesting identical articles must skip every duplicate cleanly."""
    initial_chunks = services.retriever.count_chunks()
    initial_claims = services.ledger.count_claims()

    articles = load_articles_from_json(services.settings.sample_news_path)
    resp = services.news_pipeline.ingest(articles, trace_id="dup_test")

    assert resp.articles_received == len(articles)
    assert resp.articles_ingested == 0
    assert resp.articles_skipped_duplicate == len(articles)
    assert resp.claims_extracted == 0
    assert services.retriever.count_chunks() == initial_chunks
    assert services.ledger.count_claims() == initial_claims


def test_hedging_score_distinguishes_definitive_vs_hedged() -> None:
    """Definitive phrasing scores significantly lower than hedged phrasing."""
    definitive = (
        "Management confirmed shipments definitively exceed 40,000 units and "
        "reaffirmed gross margin guidance firmly above 74% with full visibility."
    )
    hedged = (
        "Management cautioned timelines may remain subject to bottlenecks and "
        "could potentially slip, suggesting margins might soften amid uncertainty."
    )
    def_score = compute_hedging_score(definitive)
    hedge_score = compute_hedging_score(hedged)
    assert def_score < 0.25
    assert hedge_score > 0.70


def test_bitemporal_ledger_prevents_lookahead_bias(services: PlatformServices) -> None:
    """Delayed AMD memo (event Dec 8, ingested Dec 20) MUST NOT appear as of Dec 12."""
    as_of_early = datetime(2026, 12, 12, 23, 59, 59, tzinfo=timezone.utc)
    claims_early = services.ledger.get_claims(entity="AMD", as_of_date=as_of_early)
    assert all("thermal" not in c.summary.lower() for c in claims_early)

    as_of_post = datetime(2026, 12, 21, 23, 59, 59, tzinfo=timezone.utc)
    claims_post = services.ledger.get_claims(entity="AMD", as_of_date=as_of_post)
    assert any("thermal" in c.summary.lower() for c in claims_post)


def test_narrative_drift_and_contradiction_detection(services: PlatformServices) -> None:
    """NVDA should register positive hedging_delta and flag a thesis contradiction."""
    report = services.drift_detector.analyze_ticker("NVDA")
    assert report.hedging_delta > 0.35
    assert len(report.contradictions) >= 1
    assert report.contradictions[0].entity == "NVDA"


def test_supply_chain_ripple_from_tsm_to_nvda_amd_aapl(services: PlatformServices) -> None:
    """Negative TSM packaging guidance shock must propagate to NVDA, AMD, and AAPL."""
    ripples = services.drift_detector.detect_ripple_alerts()
    downstream_from_tsm = {r.downstream_ticker for r in ripples if r.supplier == "TSM"}
    assert {"NVDA", "AMD", "AAPL"}.issubset(downstream_from_tsm)


def test_markdown_filing_ingestion(services: PlatformServices, tmp_path: Path) -> None:
    """Markdown earnings filing loads and ingests cleanly with deterministic hash."""
    filing = tmp_path / "NVDA_Q4_earnings.md"
    filing.write_text(
        "NVIDIA Q4 FY27 earnings update confirms gross margins remained above 73.5% with solid backlog.",
        encoding="utf-8",
    )
    art = load_filing_file(filing, default_event_time=datetime(2026, 12, 23, 18, 0, tzinfo=timezone.utc))
    assert isinstance(art, MarketArticleInput)
    assert "NVDA" in art.tickers
    resp = services.news_pipeline.ingest([art], trace_id="md_test")
    assert resp.articles_ingested == 1
