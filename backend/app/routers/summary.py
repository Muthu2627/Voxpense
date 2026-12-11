"""GET /api/summary: everything the Home screen shows, in one call.

Period and from/to work exactly as in GET /api/transactions. Balances and
recent entries are not limited to the period: the balance card shows money
today, and "recent" is the last 8 things that happened.
"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import BookCtx, book_ctx
from ..errors import ApiError
from .. import loans as loan_math
from ..ledger import (
    PERIODS,
    balances_paise,
    card_state,
    recent,
    resolve_period,
    spend_by,
    totals_paise,
    with_shares,
)
from ..models import Account, Transaction
from ..schemas import BalanceRow, DateRange, SpendRow, SummaryOut, rupees
from .transactions import _out as transaction_out

router = APIRouter(prefix="/api", tags=["summary"], dependencies=[Depends(book_ctx)])


def _balance_row(account: Account, balance: int, db: Session | None = None) -> BalanceRow:
    due_date, overdue, _bill = card_state(db, account, balance)
    return BalanceRow(
        account_id=account.id, balance=rupees(balance), is_owed=account.is_owed, due_date=due_date, overdue=overdue
    )


@router.get("/summary", response_model=SummaryOut)
def get_summary(
    period: str | None = Query(default=None, description=f"One of: {', '.join(PERIODS)}. Default month."),
    from_date: date | None = Query(default=None, alias="from"),
    to_date: date | None = Query(default=None, alias="to"),
    db: Session = Depends(get_db),
) -> SummaryOut:
    try:
        start, end = resolve_period(period, from_date, to_date)
    except ValueError as exc:
        raise ApiError(422, str(exc), "validation_error", field="period") from exc

    income, expense, _count = totals_paise(db, start, end)
    by_cat = with_shares(spend_by(db, Transaction.category_id, start, end))
    by_acc = with_shares(spend_by(db, Transaction.account_id, start, end))

    bal = balances_paise(db)
    accounts = db.scalars(select(Account).order_by(Account.id)).all()

    return SummaryOut(
        range=DateRange(from_=start, to=end),
        income=rupees(income),
        expense=rupees(expense),
        left=rupees(income - expense),
        by_category=[SpendRow(id=i, amount=rupees(p), share=s) for i, p, s in by_cat],
        by_account=[SpendRow(id=i, amount=rupees(p), share=s) for i, p, s in by_acc],
        balances=[_balance_row(a, bal[a.id], db) for a in accounts],
        recent=[transaction_out(t) for t in recent(db, 8)],
        loans=loan_math.totals(db),
    )
