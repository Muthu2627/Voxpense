"""The usage log: one row per voice/text request. Shown in Settings."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import not_found
from ..models import AiRequest, RequestOutcome
from ..schemas import AiRequestOut, AiRequestPatch

router = APIRouter(prefix="/api/ai-requests", tags=["ai"])


@router.get("", response_model=list[AiRequestOut])
def list_requests(limit: int = Query(default=50, ge=1, le=500), db: Session = Depends(get_db)) -> list[AiRequestOut]:
    rows = db.scalars(select(AiRequest).order_by(AiRequest.at.desc(), AiRequest.id.desc()).limit(limit)).all()
    return [AiRequestOut.model_validate(r) for r in rows]


@router.patch("/{request_id}", response_model=AiRequestOut)
def patch_request(request_id: int, body: AiRequestPatch, db: Session = Depends(get_db)) -> AiRequestOut:
    """Record how a request ended when no entry was saved: CANCELLED ("no"), FAILED (not understood twice),
    CONFIRMED (an account added by voice) or UNDONE (that account removed again)."""
    req = db.get(AiRequest, request_id)
    if req is None:
        raise not_found("AI request", request_id)
    req.outcome = RequestOutcome(body.outcome)
    if req.outcome == RequestOutcome.CONFIRMED:  # e.g. an account added by voice
        req.ended_well()
    if body.followups is not None:
        req.followups = body.followups
    if body.edited is not None:
        req.edited = body.edited
    db.commit()
    db.refresh(req)
    return AiRequestOut.model_validate(req)
