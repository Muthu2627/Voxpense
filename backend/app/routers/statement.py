"""GET /api/accounts/{id}/statement: one account's lines with a running balance.

Works for every account: cash, bank, card, loan. A line is the opening balance, an
entry (income / expense, the app's loan interest included) or a transfer in / out.
The running balance is worked out from the first line ever, so a statement for a
month opens with the balance the account had before that month.

Same-day order: the opening first, then loan interest (it is added up to the day,
before a payment of that day uses it), then the rest as saved, then a write-off.
"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import loans as engine
from ..db import get_db
from ..deps import book_ctx
from ..errors import ApiError, not_found
from ..ledger import PERIODS, account_out, balances_paise, resolve_period
from ..models import Account, AutoEntry, EntryKind, Transaction, Transfer
from ..schemas import DateRange, PersonOut, StatementOut, StatementRow, rupees
from .loans import loan_out

router = APIRouter(prefix="/api/accounts", tags=["accounts"], dependencies=[Depends(book_ctx)])


def _person(user) -> PersonOut | None:
    return PersonOut.model_validate(user) if user is not None else None


def lines(db: Session, account: Account) -> list[tuple[tuple, StatementRow]]:
    """Every line of the account, oldest first, with the running balance."""
    raw: list[tuple[tuple, dict]] = []
    entries = db.scalars(select(Transaction).where(Transaction.account_id == account.id)).all()
    transfers = db.scalars(
        select(Transfer).where(or_(Transfer.from_account_id == account.id, Transfer.to_account_id == account.id))
    ).all()
    first = min([e.date for e in entries] + [t.date for t in transfers] + [date.max])
    if account.opening_paise:
        day = account.start_date or (first if first != date.max else date.today())
        raw.append(((day, 0, 0), dict(kind="OPENING", date=day, amount=account.opening_paise, note="Opening balance")))
    for e in entries:
        rank = 1 if e.auto == AutoEntry.INTEREST else 3 if e.auto == AutoEntry.WRITE_OFF else 2
        raw.append((
            (e.date, rank, e.id),
            dict(kind=e.type.value, id=e.id, date=e.date,
                 amount=e.amount_paise if e.type == EntryKind.INCOME else -e.amount_paise,
                 note=e.note, category_id=e.category_id, auto=e.auto.value if e.auto else None,
                 created_by=_person(e.creator)),
        ))
    splits = engine.splits_for(db, transfers) if transfers else {}
    for t in transfers:
        into = t.to_account_id == account.id
        split = splits.get(t.id)
        raw.append((
            (t.date, 2, t.id),
            dict(kind="TRANSFER_IN" if into else "TRANSFER_OUT", id=t.id, date=t.date,
                 amount=t.amount_paise if into else -t.amount_paise, note=t.note,
                 other_account_id=t.from_account_id if into else t.to_account_id,
                 loan_interest=rupees(split.interest) if split and split.interest else None,
                 loan_principal=rupees(split.principal) if split else None,
                 created_by=_person(t.creator)),
        ))
    raw.sort(key=lambda r: r[0])
    out = []
    balance = 0
    for key, row in raw:
        balance += row["amount"]
        row["amount"] = rupees(row["amount"])
        out.append((key, StatementRow(balance=rupees(balance), **row), balance))
    return out


@router.get("/{account_id}/statement", response_model=StatementOut)
def statement(
    account_id: int,
    period: str | None = Query(default=None, description=f"One of: {', '.join(PERIODS)}. Default all."),
    from_date: date | None = Query(default=None, alias="from"),
    to_date: date | None = Query(default=None, alias="to"),
    db: Session = Depends(get_db),
) -> StatementOut:
    account = db.get(Account, account_id)
    if account is None:
        raise not_found("Account", account_id)
    try:
        start, end = resolve_period(period or "all", from_date, to_date)
    except ValueError as exc:
        raise ApiError(422, str(exc), "validation_error", field="period") from exc
    all_lines = lines(db, account)
    before = [b for (key, _row, b) in all_lines if start is not None and key[0] < start]
    shown = [(row, b) for (key, row, b) in all_lines
             if (start is None or key[0] >= start) and (end is None or key[0] <= end)]
    opening = before[-1] if before else 0
    closing = shown[-1][1] if shown else opening
    rows = [row for row, _b in shown]
    money_in = sum(r.amount for r in rows if r.amount > 0 and r.kind != "OPENING")
    money_out = -sum(r.amount for r in rows if r.amount < 0 and r.kind != "OPENING")
    balance_now = balances_paise(db).get(account.id, account.opening_paise)
    return StatementOut(
        account=account_out(account, balance_now, db),
        range=DateRange(from_=start, to=end),
        opening_balance=rupees(opening),
        closing_balance=rupees(closing),
        money_in=money_in,
        money_out=money_out,
        rows=list(reversed(rows)),
        loan=loan_out(db, account, balance_now) if account.is_loan else None,
    )
