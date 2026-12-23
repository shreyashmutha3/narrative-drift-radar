"""POST /ingest — idempotent bi-temporal news and filings ingestion endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.core.logger import get_telemetry
from app.core.schemas import IngestRequest, IngestResponse
from app.pipelines.market_news import load_articles_from_json, load_filing_file
from app.services import PlatformServices, get_services

router = APIRouter(tags=["ingestion"])


@router.post("/ingest", response_model=IngestResponse)
async def ingest_articles(
    payload: IngestRequest,
    services: PlatformServices = Depends(get_services),
) -> IngestResponse:
    """Ingest market news articles, sample fixtures, or local PDF/Markdown earnings filings."""
    batch = list(payload.articles)

    if payload.use_sample_fixtures:
        if not services.settings.sample_news_path.exists():
            raise HTTPException(status_code=404, detail="Sample news fixture file not found.")
        batch.extend(load_articles_from_json(services.settings.sample_news_path))

    for fpath in payload.filing_paths:
        try:
            batch.append(load_filing_file(fpath))
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not batch:
        raise HTTPException(status_code=400, detail="Provide at least one article, filing_path, or use_sample_fixtures=true.")

    if len(batch) > services.settings.max_ingest_batch_size:
        raise HTTPException(
            status_code=413,
            detail=f"Batch size {len(batch)} exceeds max {services.settings.max_ingest_batch_size}.",
        )

    snap = get_telemetry()
    return services.news_pipeline.ingest(batch, trace_id=snap.trace_id)
