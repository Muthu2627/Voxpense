"""Accounts: list, create, edit, delete.

Rules (from the prototype, section 8 of the planning notes):
  - Names are unique within the book, ignoring case.
  - Credit card and loan accounts are entered as "amount owed" (positive) and
    stored as a negative opening balance.
  - Exactly one account is the default at any time.
  - An account cannot be deleted while entries use it (409 with the count),
    and the last account can never be deleted.
  - Everyone in the book sees the accounts; only an Owner adds, edits or deletes them.
  - Credit card: bill day, due day, and the charges for a bill not paid in full
    (`card_rate` % a month, `late_fee`), worked out by app/cards.py. Charges count from the
    card's last bill day on or before the day they were turned on (`charges_from`).
  - A LOAN account made here is a borrowed loan without interest (a bank loan entered by
    its amount owed). Loans with a person, interest or money lent are made and changed in
    /api/loans, which keeps their interest rows right; this router refuses to change them.
"""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .. import cards
from ..db import get_db
from ..deps import BookCtx, book_ctx, owner_only
from ..errors import ApiError, not_found
from ..ledger import account_out, accounts_with_balances, balances_paise
from ..models import OWED_TYPES, Account, AccountType, AiRequest, LoanDirection, RequestOutcome, Transaction, Transfer
from ..schemas import AccountIn, AccountOut, paise

router = APIRouter(prefix="/api/accounts", tags=["accounts"], dependencies=[Depends(book_ctx)])


# --- helpers -----------------------------------------------------------------


def _find(db: Session, account_id: int) -> Account:
    account = db.get(Account, account_id)
    if account is None:
        raise not_found("Account", account_id)
    return account


def _assert_unique_name(db: Session, name: str, exclude_id: int | None = None) -> None:
    stmt = select(Account.id).where(func.lower(Account.name) == name.lower())
    if exclude_id is not None:
        stmt = stmt.where(Account.id != exclude_id)
    if db.scalar(stmt) is not None:
        raise ApiError(409, f"An account named '{name}' already exists.", "duplicate_name", field="name")


def _opening_paise(body: AccountIn) -> int:
    # The user types the amount owed as a positive number; we store owed money as negative.
    value = paise(body.opening)
    return -value if body.type in OWED_TYPES else value


def _derive_keywords(body: AccountIn) -> list[str]:
    """Words the voice parser can match. 'SBI Savings' -> ['sbi', 'savings'].""" 
    if body.keywords is not None:
        return [k.strip().lower() for k in body.keywords if k.strip()]
    words: list[str] = []
    for w in re.split(r"[\s,/()-]+", body.name.lower()):
        if len(w) >= 2 and w not in words:
            words.append(w)
    return words


def _clear_other_defaults(db: Session, keep_id: int | None) -> None:
    stmt = update(Account).values(is_default=False)
    if keep_id is not None:
        stmt = stmt.where(Account.id != keep_id)
    db.execute(stmt)


def _apply(account: Account, body: AccountIn) -> None:
    account.name = body.name
    account.type = body.type
    account.opening_paise = _opening_paise(body)
    is_card = body.type.value == "CREDIT_CARD"
    account.bill_day = body.bill_day if is_card else None
    account.due_day = body.due_day if is_card else None
    # Auto-pay was a flag only (no money moved), so a card "on auto-pay" with an empty bank
    # looked paid. It is gone: a card's bill is paid by entering the payment.
    account.autopay = False
    _apply_charges(account, body if is_card else None)
    account.keywords = _derive_keywords(body)
    if body.type == AccountType.LOAN:
        account.loan_direction = account.loan_direction or LoanDirection.BORROWED
        if account.start_date is None:
            from datetime import date

            account.start_date = date.today()


def _apply_charges(account: Account, body: AccountIn | None) -> None:
    """A credit card's interest rate and late fee. Turning them on sets `charges_from` to
    the last bill day (so the current bill counts); turning both off clears it."""
    if account.is_loan:
        return  # a loan's rate_bp is its own (app/loans.py)
    rate_bp = round((body.card_rate if body else 0) * 100)
    fee = paise(body.late_fee) if body else 0
    if (rate_bp or fee) and not (body.bill_day and body.due_day):
        raise ApiError(422, "Set the bill day and the due day so the card's charges can be worked out.",
                       "need_bill_days", field="bill_day")
    was_on = bool(account.rate_bp or account.late_fee_paise) and account.charges_from is not None
    account.rate_bp, account.late_fee_paise = rate_bp, fee
    if not (rate_bp or fee):
        account.charges_from = None
    elif not was_on:
        from datetime import date, timedelta

        today = date.today()
        last_bill = cards._next_day_of_month(today - timedelta(days=32), body.bill_day)
        while (following := cards._next_day_of_month(last_bill, body.bill_day)) <= today:
            last_bill = following
        account.charges_from = last_bill


def _assert_not_loan(account: Account, body: AccountIn | None = None) -> None:
    if account.is_loan or (body is not None and body.type == AccountType.LOAN):
        raise ApiError(409, "Change a loan on its own page, under Loans.", "use_loans")


# --- routes ------------------------------------------------------------------


@router.get("", response_model=list[AccountOut])
def list_accounts(db: Session = Depends(get_db)) -> list[AccountOut]:
    """Every account with its balance today."""
    return accounts_with_balances(db)


@router.post("", response_model=AccountOut, status_code=status.HTTP_201_CREATED)
def create_account(body: AccountIn, db: Session = Depends(get_db), _ctx: BookCtx = Depends(owner_only)) -> AccountOut:
    _assert_unique_name(db, body.name)
    account = Account()
    _apply(account, body)

    no_accounts_yet = db.scalar(select(func.count(Account.id))) == 0
    account.is_default = body.is_default or no_accounts_yet
    db.add(account)
    db.flush()  # get the id before clearing the other defaults
    cards.sync(db, account)
    if account.is_default:
        _clear_other_defaults(db, keep_id=account.id)
    if body.ai_request_id is not None:  # added by voice: close that request in the usage log
        req = db.get(AiRequest, body.ai_request_id)
        if req is not None:
            req.outcome = RequestOutcome.EDITED if req.edited else RequestOutcome.CONFIRMED
            req.ended_well()
    db.commit()
    db.refresh(account)
    return account_out(account, balances_paise(db)[account.id], db)


@router.put("/{account_id}", response_model=AccountOut)
def update_account(
    account_id: int, body: AccountIn, db: Session = Depends(get_db), _ctx: BookCtx = Depends(owner_only)
) -> AccountOut:
    account = _find(db, account_id)
    _assert_unique_name(db, body.name, exclude_id=account.id)
    if account.is_loan or ("type" in body.model_fields_set and body.type == AccountType.LOAN):
        _assert_not_loan(account, body)
    if "type" not in body.model_fields_set:
        # The schema default (CASH) is for new accounts; an edit that leaves
        # `type` out must not silently turn a bank account into cash.
        body.type = account.type

    if account.is_default and not body.is_default:
        raise ApiError(
            409,
            "This is the default account. Choose another account as default instead of unticking this one.",
            "default_required",
            field="is_default",
        )

    _apply(account, body)
    if body.is_default and not account.is_default:
        _clear_other_defaults(db, keep_id=account.id)
        account.is_default = True
    db.flush()
    cards.sync(db, account)
    db.commit()
    db.refresh(account)
    return account_out(account, balances_paise(db)[account.id], db)


@router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(account_id: int, db: Session = Depends(get_db), _ctx: BookCtx = Depends(owner_only)) -> Response:
    account = _find(db, account_id)

    # entries, transfers (either side), loans and repayments all hold the account
    entry_count = sum(
        db.scalar(select(func.count(model.id)).where(column == account.id)) or 0
        for model, column in (
            (Transaction, Transaction.account_id),
            (Transfer, Transfer.from_account_id),
            (Transfer, Transfer.to_account_id),
        )
    )
    if entry_count:
        raise ApiError(
            409,
            f"'{account.name}' still has {entry_count} entries. Move or delete them first.",
            "account_in_use",
            entry_count=entry_count,
        )

    total = db.scalar(select(func.count(Account.id))) or 0
    if total <= 1:
        raise ApiError(409, "The book needs at least one account.", "last_account")

    was_default = account.is_default
    db.delete(account)
    db.flush()
    if was_default:
        # Hand the default to the oldest remaining account.
        next_id = db.scalar(select(Account.id).order_by(Account.id).limit(1))
        db.execute(update(Account).where(Account.id == next_id).values(is_default=True))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
