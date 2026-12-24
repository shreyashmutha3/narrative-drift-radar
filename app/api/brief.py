"""GET /brief/latest — Adversarial Bull/Bear daily market brief endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.logger import get_telemetry
from app.core.schemas import DailyMarketBrief
from app.pipelines.sector_brief import generate_scoped_brief, list_brief_filters
from app.services import PlatformServices, get_services

router = APIRouter(tags=["brief"])


@router.get("/brief/filters")
def get_brief_filters() -> dict[str, list[str]]:
    """Return supported countries and sectors for scoped Bull / Bear briefs."""
    return list_brief_filters()


@router.get("/brief/sector", response_model=DailyMarketBrief)
async def get_sector_brief(
    country: str = Query(default="All Global"),
    sector: str = Query(default="All Sectors"),
    refresh: bool = Query(default=True),
    as_of_date: str | None = Query(default=None),
    services: PlatformServices = Depends(get_services),
) -> DailyMarketBrief:
    """Return live Adversarial Bull / Bear brief scoped by country and/or sector."""
    snap = get_telemetry()
    try:
        return await generate_scoped_brief(
            services=services,
            country=country,
            sector=sector,
            as_of_date=as_of_date,
            refresh=refresh,
            trace_id=snap.trace_id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid as_of_date format '{as_of_date}'. Expected YYYY-MM-DD or ISO-8601 datetime.",
        ) from exc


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
