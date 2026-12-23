"""POST /query — guarded, time-aware hybrid RAG endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.core.logger import get_telemetry
from app.core.schemas import QueryRequest, QueryResponse
from app.services import PlatformServices, get_services

router = APIRouter(tags=["query"])


@router.post("/query", response_model=QueryResponse)
async def query_market_intelligence(
    payload: QueryRequest,
    services: PlatformServices = Depends(get_services),
) -> QueryResponse:
    """Execute a strict point-in-time hybrid RAG query with guardrails and citations."""
    snap = get_telemetry()
    try:
        return await services.execute_rag_query(payload, trace_id=snap.trace_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid as_of_date format '{payload.as_of_date}'. Expected YYYY-MM-DD or ISO-8601 datetime.",
        ) from exc
