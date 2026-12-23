"""GET /health — service and storage readiness endpoint."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends

from app import __version__
from app.core.schemas import HealthResponse
from app.services import PlatformServices, get_services

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health_check(
    services: PlatformServices = Depends(get_services),
) -> HealthResponse:
    """Return runtime health, vector backend, and index counts."""
    return HealthResponse(
        status="ok",
        app_name=services.settings.app_name,
        version=__version__,
        vector_backend=services.retriever.backend_name,
        indexed_chunks=services.retriever.count_chunks(),
        claims_count=services.ledger.count_claims(),
        pending_approvals=services.approval_store.count_pending(),
        llm_provider=services.settings.llm_provider,
        use_mock_reranker=services.settings.use_mock_reranker,
        timestamp=datetime.now(timezone.utc),
    )
