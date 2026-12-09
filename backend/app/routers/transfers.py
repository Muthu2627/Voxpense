"""Transfers: money moved between two accounts of the book (bank to cash, bank to card).

Rules:
  - Both accounts must exist and be different.
  - A transfer changes both balances and is neither spending nor income, so it never
    shows in the totals.
  - The usual balance rules hold: the account the money leaves may not go below zero,
    and a credit card may not be paid more than is due.
  - Roles as for entries: a Viewer only reads, a Member changes only their own.
"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import BookCtx, book_ctx, can_write
from ..errors import ApiError, not_found
from ..ledger import PERIODS, check_changes, resolve_period
from ..models import Account, Transfer
from ..schemas import DateRange, PersonOut, TransferIn, TransferListOut, TransferOut, paise, rupees

router = APIRouter(prefix="/api/transfers", tags=["transfers"], dependencies=[Depends(book_ctx)])


def _find(db: Session, transfer_id: int) -> Transfer:
    row = db.get(Transfer, transfer_id)
    if row is None:
        raise not_found("Transfer", transfer_id)
    return row


def _moves(from_id: int, to_id: int, amount: int) -> list[tuple[int, int]]:
    return [(from_id, -amount), (to_id, amount)]


def _validate(db: Session, body: TransferIn) -> None:
    for field in ("from_account_id", "to_account_id"):
        account_id = getattr(body, field)
        if db.get(Account, account_id) is None:
            raise ApiError(422, f"Account {account_id} does not exist.", "unknown_account", field=field)
    if body.from_account_id == body.to_account_id:
        raise ApiError(422, "Choose two different accounts.", "same_account", field="to_account_id")


def _apply(row: Transfer, body: TransferIn) -> None:
    row.amount_paise = paise(body.amount)
    row.from_account_id = body.from_account_id
    row.to_account_id = body.to_account_id
    row.date = body.date
    row.note = body.note


def _out(row: Transfer) -> TransferOut:
    return TransferOut(
        id=row.id,
        amount=rupees(row.amount_paise),
        from_account_id=row.from_account_id,
        to_account_id=row.to_account_id,
        date=row.date,
        note=row.note,
        created_at=row.created_at,
        created_by=PersonOut.model_validate(row.creator) if row.creator is not None else None,
    )


def _assert_may_change(ctx: BookCtx, row: Transfer) -> None:
    if not ctx.may_change(row.created_by):
        raise ApiError(403, "You can only change transfers you added.", "not_your_entry")


@router.get("", response_model=TransferListOut)
def list_transfers(
    period: str | None = Query(default=None, description=f"One of: {', '.join(PERIODS)}. Default month."),
    from_date: date | None = Query(default=None, alias="from"),
    to_date: date | None = Query(default=None, alias="to"),
    account_id: int | None = Query(default=None, description="transfers into or out of this account"),
    db: Session = Depends(get_db),
) -> TransferListOut:
    try:
        start, end = resolve_period(period, from_date, to_date)
    except ValueError as exc:
        raise ApiError(422, str(exc), "validation_error", field="period") from exc
    stmt = select(Transfer)
    if start is not None:
        stmt = stmt.where(Transfer.date >= start)
    if end is not None:
        stmt = stmt.where(Transfer.date <= end)
    if account_id is not None:
        stmt = stmt.where(or_(Transfer.from_account_id == account_id, Transfer.to_account_id == account_id))
    rows = db.scalars(stmt.order_by(Transfer.date.desc(), Transfer.id.desc())).all()
    return TransferListOut(range=DateRange(from_=start, to=end), count=len(rows), items=[_out(r) for r in rows])


@router.get("/{transfer_id}", response_model=TransferOut)
def get_transfer(transfer_id: int, db: Session = Depends(get_db)) -> TransferOut:
    return _out(_find(db, transfer_id))


@router.post("", response_model=TransferOut, status_code=status.HTTP_201_CREATED)
def create_transfer(body: TransferIn, db: Session = Depends(get_db), _ctx: BookCtx = Depends(can_write)) -> TransferOut:
    _validate(db, body)
    check_changes(db, _moves(body.from_account_id, body.to_account_id, paise(body.amount)))
    row = Transfer()
    _apply(row, body)
    db.add(row)
    db.commit()
    db.refresh(row)
    return _out(row)


@router.put("/{transfer_id}", response_model=TransferOut)
def update_transfer(
    transfer_id: int, body: TransferIn, db: Session = Depends(get_db), ctx: BookCtx = Depends(can_write)
) -> TransferOut:
    row = _find(db, transfer_id)
    _assert_may_change(ctx, row)
    _validate(db, body)
    check_changes(
        db,
        _moves(body.from_account_id, body.to_account_id, paise(body.amount)),
        undo=_moves(row.from_account_id, row.to_account_id, row.amount_paise),
    )
    _apply(row, body)
    db.commit()
    db.refresh(row)
    return _out(row)


@router.delete("/{transfer_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transfer(transfer_id: int, db: Session = Depends(get_db), ctx: BookCtx = Depends(can_write)) -> Response:
    row = _find(db, transfer_id)
    _assert_may_change(ctx, row)
    db.delete(row)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
