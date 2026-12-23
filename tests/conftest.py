"""Shared pytest fixtures isolating temp SQLite & vector stores per test."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.config import Settings
from app.pipelines.market_news import load_articles_from_json
from app.services import PlatformServices

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def isolated_settings(tmp_path: Path) -> Settings:
    """Create isolated settings anchored to 2026-12-23T20:00:00Z with mock LLM & reranker."""
    return Settings(
        chroma_persist_dir=tmp_path / "chroma_db",
        claims_db_path=tmp_path / "claims.db",
        approvals_db_path=tmp_path / "approvals.db",
        cache_db_path=tmp_path / "cache.db",
        brief_cache_path=tmp_path / "latest_brief.json",
        supply_chain_path=ROOT / "data" / "supply_chain_graph.json",
        sample_news_path=ROOT / "data" / "sample_news.json",
        sample_quotes_path=ROOT / "data" / "sample_quotes.json",
        vector_backend="local",
        use_mock_reranker=True,
        llm_provider="mock",
        live_data_enabled=False,
        reference_now="2026-12-23T20:00:00Z",
    )


@pytest.fixture()
def services(isolated_settings: Settings) -> PlatformServices:
    """Fresh PlatformServices seeded with sample market news fixtures."""
    svc = PlatformServices(settings=isolated_settings, auto_bootstrap=False)
    articles = load_articles_from_json(isolated_settings.sample_news_path)
    svc.news_pipeline.ingest(articles, trace_id="test_seed")
    return svc
