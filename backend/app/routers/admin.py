"""POST /api/admin/reset: wipe the book and load the sample data.

This is the only place sample entries come from; a fresh start has just the
Cash account and the categories. Used by Settings › "Load sample data" and
before a demo. Allowed by default
in development; in production (APP_ENV=production) only when ALLOW_RESET=true,
so a public live link cannot have its data wiped by anyone who finds the URL.
"""

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..errors import ApiError
from ..models import Account, AiRequest, Category, Transaction
from ..seed import reset_and_seed

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.post("/reset")
def reset(db: Session = Depends(get_db)) -> dict:
    if not settings.allow_reset:
        raise ApiError(403, "Reset is disabled on this server.", "reset_disabled")
    reset_and_seed(db)
    count = lambda model: db.scalar(select(func.count()).select_from(model))  # noqa: E731
    return {
        "status": "reset",
        "accounts": count(Account),
        "categories": count(Category),
        "transactions": count(Transaction),
        "ai_requests": count(AiRequest),
    }
