"""POST /approve/{approval_id} — human-in-the-loop approval execution gate."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.logger import get_telemetry
from app.core.schemas import ApprovalDecisionRequest, ApprovalDecisionResponse, ApprovalRecord
from app.services import PlatformServices, get_services

router = APIRouter(tags=["approvals"])


@router.get("/approvals", response_model=list[ApprovalRecord])
async def list_approvals(
    status: str | None = Query(default=None, description="Optional filter: pending | approved | rejected"),
    services: PlatformServices = Depends(get_services),
) -> list[ApprovalRecord]:
    """List human-in-the-loop approval records for dashboard triage."""
    if status is not None and status not in ("pending", "approved", "rejected"):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid status filter '{status}'. Allowed: pending, approved, rejected.",
        )
    return services.approval_store.list_by_status(status=status)


@router.post("/approve/{approval_id}", response_model=ApprovalDecisionResponse)
async def resolve_approval(
    approval_id: str,
    payload: ApprovalDecisionRequest,
    services: PlatformServices = Depends(get_services),
) -> ApprovalDecisionResponse:
    """Approve or reject a queued write action (alert or divergence escalation)."""
    existing = services.approval_store.get(approval_id)
    if existing is None:
        raise HTTPException(status_code=404, detail=f"Approval '{approval_id}' not found.")
    if existing.status != "pending":
        raise HTTPException(
            status_code=409,
            detail=f"Approval '{approval_id}' already resolved with status '{existing.status}'.",
        )

    updated = services.approval_store.resolve(
        approval_id=approval_id,
        decision=payload.decision,
        reviewer_note=payload.reviewer_note,
    )
    assert updated is not None
    executed = updated.status == "approved"
    snap = get_telemetry()
    return ApprovalDecisionResponse(
        approval=updated,
        executed=executed,
        message=(
            f"Approval '{approval_id}' approved and action executed for {updated.ticker}."
            if executed
            else f"Approval '{approval_id}' rejected; no action executed."
        ),
        trace_id=snap.trace_id,
    )
