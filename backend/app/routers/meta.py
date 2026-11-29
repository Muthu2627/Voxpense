"""GET /api/meta: one call that boots the UI."""

from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..ai.engine import get_understander
from ..config import settings
from ..db import get_db
from ..ledger import accounts_with_balances
from ..models import Account, Category
from ..schemas import CategoryOut, MetaOut
from .stt import stt_available

router = APIRouter(prefix="/api", tags=["meta"])


@router.get("/meta", response_model=MetaOut)
def get_meta(db: Session = Depends(get_db)) -> MetaOut:
    accounts = accounts_with_balances(db)
    categories = db.scalars(select(Category).order_by(Category.sort_order, Category.id)).all()
    default_id = db.scalar(select(Account.id).where(Account.is_default.is_(True)))
    if default_id is None and accounts:
        default_id = accounts[0].id
    return MetaOut(
        today=date.today(),
        accounts=accounts,
        categories=[CategoryOut.model_validate(c) for c in categories],
        default_account_id=default_id,
        ai_engine=get_understander().name,
        gemini_key_set=settings.gemini_key_set,
        stt_available=stt_available(),
    )
