"""Application configuration powered by Pydantic Settings."""

from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized runtime settings loaded from environment / .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # App
    app_name: str = "narrative-drift-radar"
    app_env: str = "development"
    log_level: str = "INFO"
    api_host: str = "0.0.0.0"
    api_port: int = 8000

    # LLM
    llm_provider: Literal["mock", "openai", "gemini", "anthropic"] = "mock"
    llm_model: str = "gpt-4o-mini"
    openai_api_key: str = ""
    gemini_api_key: str = ""
    anthropic_api_key: str = ""
    llm_temperature: float = 0.1
    llm_max_tokens: int = 1200

    # Storage paths
    data_dir: Path = Path("data")
    chroma_persist_dir: Path = Path("data/chroma_db")
    chroma_collection: str = "market_intelligence"
    claims_db_path: Path = Path("data/claims.db")
    approvals_db_path: Path = Path("data/approvals.db")
    brief_cache_path: Path = Path("data/latest_brief.json")
    supply_chain_path: Path = Path("data/supply_chain_graph.json")
    sample_news_path: Path = Path("data/sample_news.json")
    sample_quotes_path: Path = Path("data/sample_quotes.json")

    # Retrieval & Reranking
    vector_backend: Literal["auto", "chroma", "local"] = "auto"
    use_mock_reranker: bool = True
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    rrf_k: int = 60
    recency_half_life_hours: float = 72.0
    top_k_candidates: int = 15
    top_k_final: int = 6
    confidence_threshold: float = 0.22

    # Drift & Divergence Gate
    hedging_drift_alert_threshold: float = 0.35
    divergence_auto_approve_severity: float = 0.65
    max_query_length: int = 1000
    max_ingest_batch_size: int = 200

    # Optional deterministic reference clock (ISO-8601 UTC string)
    reference_now: str = Field(default="")

    # Free Live Data Connectors (default false for deterministic CI/offline mode)
    live_data_enabled: bool = False
    finnhub_api_key: str = ""
    twelvedata_api_key: str = ""
    cache_db_path: Path = Path("data/cache.db")
    cache_ttl_seconds: int = 300
    news_cache_ttl_seconds: int = 900
    default_market_region: str = "US"

    def get_now(self) -> datetime:
        """Return pinned REFERENCE_NOW if configured, otherwise current UTC time."""
        if self.reference_now:
            raw = self.reference_now.strip()
            if raw.endswith("Z"):
                raw = raw[:-1] + "+00:00"
            dt = datetime.fromisoformat(raw)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        return datetime.now(timezone.utc)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings singleton."""
    return Settings()
