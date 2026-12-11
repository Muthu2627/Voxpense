"""Transactions: the Entries list with filters and totals, plus add, edit, delete.

Rules:
  - account_id and category_id must exist, and the category's kind must match
    the entry type (an INCOME entry cannot use the Food category).
  - Totals are computed over everything that matches the filters, not just the
    returned page, so the header numbers never depend on `limit`.
  - Saving a card from the voice panel (ai_request_id) marks that request
    CONFIRMED (or EDITED if the user corrected it); undoing marks it UNDONE.
  - Roles: a Viewer cannot add, edit or delete. A Member adds entries and edits or
    deletes only the ones they added. An Owner can change any entry.
  - Each entry records who added it (`created_by`).
"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import cards
from ..db import get_db
from ..deps import BookCtx, book_ctx, can_write
from ..errors import ApiError, not_found
from ..ledger import PERIODS, _conditions, balance_problem, resolve_period, totals_paise
from ..models import Account, AiRequest, Category, EntryKind, RequestOutcome, Transaction
from ..schemas import (
    DateRange,
    Totals,
    TransactionIn,
    TransactionListOut,
    PersonOut,
    TransactionOut,
    paise,
    rupees,
)

router = APIRouter(prefix="/api/transactions", tags=["transactions"], dependencies=[Depends(book_ctx)])


# --- helpers -----------------------------------------------------------------


def _find(db: Session, transaction_id: int) -> Transaction:
    row = db.get(Transaction, transaction_id)
    if row is None:
        raise not_found("Entry", transaction_id)
    return row


def _assert_may_change(ctx: BookCtx, row: Transaction) -> None:
    if not ctx.may_change(row.created_by):
        raise ApiError(403, "You can only change entries you added.", "not_your_entry")


def _assert_not_loan_interest(db: Session, row: Transaction) -> None:
    """Loan interest, write-offs and card charges are worked out by the app
    (app/loans.py, app/cards.py)."""
    if row.auto is not None:
        account = db.get(Account, row.account_id)
        what = "card charge" if account is not None and account.type.value == "CREDIT_CARD" else "loan interest"
        then = "the card's payments" if what == "card charge" else "the loan or its payments"
        raise ApiError(409, f"The app adds this {what} itself. Change {then} instead.", "auto_entry")


def _article(kind: str) -> str:
    kind = kind.lower()
    return f"an {kind}" if kind[0] in "aeiou" else f"a {kind}"


def _validate_refs(db: Session, body: TransactionIn) -> None:
    """The account and category must exist, and the category must fit the type."""
    account = db.get(Account, body.account_id)
    if account is None:
        raise ApiError(422, f"Account {body.account_id} does not exist.", "unknown_account", field="account_id")
    if account.is_loan:
        raise ApiError(
            422,
            f"{account.name} is a loan. Record money paid or received on the loan's page; the app adds its interest.",
            "loan_account",
            field="account_id",
        )
    category = db.get(Category, body.category_id)
    if category is None:
        raise ApiError(422, f"Category {body.category_id} does not exist.", "unknown_category", field="category_id")
    if category.kind != body.type:
        raise ApiError(
            422,
            f"'{category.name}' is {_article(category.kind.value)} category and cannot be used for "
            f"{_article(body.type.value)} entry.",
            "category_kind_mismatch",
            field="category_id",
        )


def _check_balance(db: Session, body: TransactionIn, replacing: Transaction | None = None) -> None:
    """No expense that takes cash / bank / UPI below zero, no income that takes a credit card or
    loan above zero (paying more than is due). See ledger.balance_problem."""
    problem = balance_problem(db, body.account_id, body.type, paise(body.amount), replacing)
    if problem is None:
        return
    code, balance = problem
    account = db.get(Account, body.account_id)
    if code == "not_enough_balance":
        detail = (f"{account.name} has only ₹{rupees(max(balance, 0)):,.0f}. This expense would take it below zero; "
                  "choose another account or change the amount.")
    else:
        detail = (f"Only ₹{rupees(-min(balance, 0)):,.0f} is due on {account.name}. This would take it above zero; "
                  "change the amount or the account.")
    raise ApiError(422, detail, code, field="amount", balance=rupees(balance), account_id=account.id)


def _apply(row: Transaction, body: TransactionIn) -> None:
    row.type = body.type
    row.amount_paise = paise(body.amount)
    row.account_id = body.account_id
    row.category_id = body.category_id
    row.date = body.date
    row.note = body.note
    row.source = body.source


def _out(row: Transaction) -> TransactionOut:
    return TransactionOut(
        id=row.id,
        type=row.type,
        amount=rupees(row.amount_paise),
        account_id=row.account_id,
        category_id=row.category_id,
        date=row.date,
        note=row.note,
        source=row.source,
        ai_request_id=row.ai_request_id,
        auto=row.auto.value if row.auto else None,
        created_at=row.created_at,
        created_by=PersonOut.model_validate(row.creator) if row.creator is not None else None,
    )


def _link_request(db: Session, row: Transaction, request_id: int | None) -> None:
    """Close the loop with the voice request that produced this entry."""
    if request_id is None:
        return
    req = db.get(AiRequest, request_id)
    if req is None:
        raise ApiError(422, f"AI request {request_id} does not exist.", "unknown_request", field="ai_request_id")
    row.ai_request_id = req.id
    req.outcome = RequestOutcome.EDITED if req.edited else RequestOutcome.CONFIRMED
    req.ended_well()
    req.transaction_id = row.id


# --- routes ------------------------------------------------------------------


@router.get("", response_model=TransactionListOut)
def list_transactions(
    period: str | None = Query(default=None, description=f"One of: {', '.join(PERIODS)}. Default month."),
    from_date: date | None = Query(default=None, alias="from"),
    to_date: date | None = Query(default=None, alias="to"),
    account_id: int | None = None,
    category_id: int | None = None,
    type: EntryKind | None = None,  # noqa: A002 - matches the query parameter name
    limit: int = Query(default=500, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> TransactionListOut:
    """Entries for the chosen range and filters, newest first, with totals."""
    try:
        start, end = resolve_period(period, from_date, to_date)
    except ValueError as exc:
        raise ApiError(422, str(exc), "validation_error", field="period") from exc

    # The same WHERE clauses feed the totals (whole range) and the items (one page).
    conditions = _conditions(start, end, account_id, category_id, type)
    income, expense, count = totals_paise(db, start, end, account_id, category_id, type)

    rows = db.scalars(
        select(Transaction)
        .where(*conditions)
        .order_by(Transaction.date.desc(), Transaction.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    return TransactionListOut(
        range=DateRange(from_=start, to=end),
        totals=Totals(income=rupees(income), expense=rupees(expense), net=rupees(income - expense)),
        count=count,
        items=[_out(r) for r in rows],
    )


@router.post("", response_model=TransactionOut, status_code=status.HTTP_201_CREATED)
def create_transaction(
    body: TransactionIn, db: Session = Depends(get_db), _ctx: BookCtx = Depends(can_write)
) -> TransactionOut:
    _validate_refs(db, body)
    _check_balance(db, body)
    row = Transaction()
    _apply(row, body)
    db.add(row)
    db.flush()  # assigns row.id, needed to link the AI request
    _link_request(db, row, body.ai_request_id)
    cards.sync_touching(db, row.account_id)
    db.commit()
    db.refresh(row)
    return _out(row)


@router.put("/{transaction_id}", response_model=TransactionOut)
def update_transaction(
    transaction_id: int, body: TransactionIn, db: Session = Depends(get_db), ctx: BookCtx = Depends(can_write)
) -> TransactionOut:
    row = _find(db, transaction_id)
    _assert_may_change(ctx, row)
    _assert_not_loan_interest(db, row)
    _validate_refs(db, body)
    _check_balance(db, body, replacing=row)
    was_on = row.account_id
    _apply(row, body)
    if body.ai_request_id is not None:  # an entry changed by voice: close that request
        req = db.get(AiRequest, body.ai_request_id)
        if req is not None:
            req.outcome = RequestOutcome.EDITED if req.edited else RequestOutcome.CONFIRMED
            req.ended_well()
            req.transaction_id = row.id
    db.flush()
    cards.sync_touching(db, was_on, row.account_id)
    db.commit()
    db.refresh(row)
    return _out(row)


@router.delete("/{transaction_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transaction(
    transaction_id: int,
    reason: str | None = Query(default=None, description='"undo" when removed from the voice panel\'s undo button'),
    ai_request_id: int | None = Query(default=None, description="voice request that asked for this delete"),
    db: Session = Depends(get_db),
    ctx: BookCtx = Depends(can_write),
) -> Response:
    row = _find(db, transaction_id)
    _assert_may_change(ctx, row)
    _assert_not_loan_interest(db, row)
    if ai_request_id is not None:  # deleted by voice ("delete the last entry"): close that request
        req = db.get(AiRequest, ai_request_id)
        if req is not None:
            req.outcome = RequestOutcome.CONFIRMED
            req.ended_well()
    if reason == "undo" and row.ai_request_id is not None:
        req = db.get(AiRequest, row.ai_request_id)
        if req is not None:
            req.outcome = RequestOutcome.UNDONE
    was_on = row.account_id
    db.delete(row)
    db.flush()
    cards.sync_touching(db, was_on)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
