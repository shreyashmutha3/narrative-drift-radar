"""GET /brief/latest — Adversarial Bull/Bear daily market brief endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.logger import get_telemetry
from app.core.schemas import DailyMarketBrief
from app.services import PlatformServices, get_services

router = APIRouter(tags=["brief"])


@router.get("/brief/latest", response_model=DailyMarketBrief)
async def get_latest_brief(
    refresh: bool = Query(default=False, description="Force regeneration of the adversarial brief."),
    as_of_date: str | None = Query(default=None, description="Optional YYYY-MM-DD point-in-time cutoff."),
    services: PlatformServices = Depends(get_services),
) -> DailyMarketBrief:
    """Return the latest verified Adversarial Daily Market Brief."""
    snap = get_telemetry()
    try:
        return await services.get_or_generate_latest_brief(
            refresh=refresh,
            as_of_date=as_of_date,
            trace_id=snap.trace_id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid as_of_date format '{as_of_date}'. Expected YYYY-MM-DD or ISO-8601 datetime.",
        ) from exc
