"""Loans: money lent to or borrowed from a person or a bank. Each loan is an account.

  - Lent: the loan account's balance is above zero, its interest is income.
    Borrowed: below zero, its interest is expense.
  - Money given or received (the loan, a top-up, a payment) is a transfer between the
    loan and a cash / bank account; interest rows are added by app/loans.py.
  - New loan (POST): pick an existing loan in `loan_account_id` to add to it (a top-up).
    Without one, an open loan with the same person, direction and terms is offered back
    (409 same_loan) so the screen can ask "add to it?"; `new_loan: true` makes a new one.
  - "Existing loan, no money moves now": no `account_id`; the amount is the opening.
  - Payment (POST /{id}/payments): interest added up to its date is cleared first, then
    the loan amount. More than is owed on that date is refused. Payments are transfers:
    change or delete them with /api/transfers, and the loan is worked out again.
  - Back to zero: settled and closed by itself. A top-up reopens it; so does adding to a
    written-off loan picked on the form (its write-off goes, as with Reopen).
  - Close (POST /{id}/close): closed with money owed, the rest is written off that day
    (lent: expense "Loan written off", borrowed: income "Loan waived"). Reopen undoes it.
  - Overdue: the due date has passed and something is still owed. Interest goes on.
  - Roles: a Viewer reads; a Member adds loans and payments and changes only their own
    loans; the Owner changes anything.
"""

from __future__ import annotations

import re
from datetime import date

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import loans as engine
from ..db import get_db
from ..deps import BookCtx, book_ctx, can_write
from ..errors import ApiError, not_found
from ..ledger import balances_paise, check_changes
from ..models import Account, AccountType, CloseKind, InterestKind, LoanDirection, RatePeriod, Transaction, Transfer
from ..schemas import (
    CloseIn,
    LoanEditIn,
    LoanIn,
    LoanListOut,
    LoanOut,
    PaymentIn,
    PersonOut,
    SplitOut,
    paise,
    rupees,
)

router = APIRouter(prefix="/api/loans", tags=["loans"], dependencies=[Depends(book_ctx)])


# --- helpers -----------------------------------------------------------------


def find_loan(db: Session, loan_id: int) -> Account:
    account = db.get(Account, loan_id)
    if account is None or not account.is_loan:
        raise not_found("Loan", loan_id)
    return account


def loan_out(db: Session, account: Account, balance: int | None = None) -> LoanOut:
    now = engine.state(db, account)
    if balance is None:
        balance = balances_paise(db).get(account.id, account.opening_paise)
    return LoanOut(
        id=account.id,
        name=account.name,
        direction=engine.direction(account),
        balance=rupees(balance),
        owed=rupees(now.owed),
        principal=rupees(now.principal),
        interest_unpaid=rupees(now.unpaid),
        interest_pending=rupees(now.pending),
        total_due=rupees(now.owed + now.pending),
        interest_total=rupees(now.interest_total),
        given_total=rupees(now.lent_total),
        repaid_total=rupees(now.repaid_total),
        rate=(account.rate_bp or 0) / 100,
        rate_period=account.rate_period or RatePeriod.MONTH,
        interest_kind=account.interest_kind or InterestKind.SIMPLE,
        interest_day=account.interest_day,
        start_date=account.start_date,
        due_date=account.loan_due,
        note=account.note or "",
        opening=rupees(abs(account.opening_paise)),
        overdue=now.overdue,
        days_overdue=now.days_overdue,
        closed=account.is_closed,
        close_kind=account.close_kind,
        closed_on=account.closed_on,
        payment_count=sum(1 for s in now.splits.values() if s.interest or s.principal),
        created_by=PersonOut.model_validate(account.creator) if account.creator is not None else None,
    )


def _not_future(day: date, field: str = "date") -> None:
    if day > date.today():
        raise ApiError(422, "The date can't be in the future.", "future_date", field=field)


def _money_account(db: Session, account_id: int, field: str = "account_id") -> Account:
    account = db.get(Account, account_id)
    if account is None:
        raise ApiError(422, f"Account {account_id} does not exist.", "unknown_account", field=field)
    if account.is_loan:
        raise ApiError(422, "Choose a cash, bank or card account for the money.", "two_loans", field=field)
    return account


def _assert_may_change(ctx: BookCtx, account: Account) -> None:
    if not ctx.may_change(account.created_by):
        raise ApiError(403, "You can only change loans you added.", "not_your_entry")


def _words(name: str) -> list[str]:
    words: list[str] = []
    for w in re.split(r"[\s,/()-]+", name.lower()):
        if len(w) >= 2 and w not in words:
            words.append(w)
    return words


def _free_name(db: Session, wanted: str) -> str:
    """Account names are unique in a book: 'Ravi' becomes 'Ravi 2' when Ravi is taken."""
    taken = {n.lower() for n in db.scalars(select(Account.name)).all()}
    if wanted.lower() not in taken:
        return wanted
    n = 2
    while f"{wanted} {n}".lower() in taken:
        n += 1
    return f"{wanted} {n}"[:60]


def _same_name(a: str, b: str) -> bool:
    """'Ravi' and 'ravi 2' are the same person ('Ravi 2' is Ravi's second loan)."""
    return re.sub(r"\s+\d+$", "", a.strip().lower()) == re.sub(r"\s+\d+$", "", b.strip().lower())


def _terms_match(account: Account, body: LoanIn) -> bool:
    rate_bp = round(body.rate * 100)
    if (account.rate_bp or 0) != rate_bp:
        return False
    if rate_bp == 0:
        return True
    return (account.rate_period or RatePeriod.MONTH) == body.rate_period and (
        account.interest_kind or InterestKind.SIMPLE
    ) == body.interest_kind


def matching_loan(db: Session, body: LoanIn) -> Account | None:
    for account in db.scalars(select(Account).where(Account.type == AccountType.LOAN).order_by(Account.id)).all():
        if (
            not account.is_closed
            and engine.direction(account) == body.direction
            and _same_name(account.name, body.name)
            and _terms_match(account, body)
        ):
            return account
    return None


def _move(direction: LoanDirection, loan_id: int, money_id: int, kind: str) -> tuple[int, int]:
    """(from, to) of the transfer. Lending or a lent top-up: money -> loan; a payment on
    a lent loan: loan -> money. Borrowed is the other way round."""
    into_loan = (direction == LoanDirection.LENT) == (kind != "PAYMENT")
    return (money_id, loan_id) if into_loan else (loan_id, money_id)


def _add_transfer(db: Session, account: Account, money: Account, amount: int, day: date, kind: str, note: str) -> Transfer:
    from_id, to_id = _move(engine.direction(account), account.id, money.id, kind)
    check_changes(db, [(from_id, -amount), (to_id, amount)])
    row = Transfer(from_account_id=from_id, to_account_id=to_id, amount_paise=amount, date=day, note=note[:200])
    db.add(row)
    db.flush()
    return row


def _note(account: Account, kind: str) -> str:
    lent = engine.direction(account) == LoanDirection.LENT
    if kind == "PAYMENT":
        return f"{'Received from' if lent else 'Paid to'} {account.name}"
    return f"{'Lent to' if lent else 'Borrowed from'} {account.name}"


def _set_terms(account: Account, body) -> None:
    account.rate_bp = round(body.rate * 100)
    account.rate_period = body.rate_period
    account.interest_kind = body.interest_kind
    account.interest_day = body.interest_day
    account.loan_due = body.due_date
    account.note = body.note


# --- routes ----------------------------------------------------------------------


@router.get("", response_model=LoanListOut)
def list_loans(db: Session = Depends(get_db)) -> LoanListOut:
    """Every loan with where it stands today: open ones first, newest first."""
    rows = db.scalars(select(Account).where(Account.type == AccountType.LOAN)).all()
    bal = balances_paise(db)
    rows = sorted(rows, key=lambda a: (a.is_closed, -(a.start_date or date.min).toordinal(), -a.id))
    return LoanListOut(totals=engine.totals(db), items=[loan_out(db, a, bal.get(a.id)) for a in rows])


@router.get("/match", response_model=LoanOut | None)
def find_match(
    direction: LoanDirection,
    name: str = Query(min_length=1, max_length=60),
    rate: float = Query(default=0, ge=0, le=100),
    rate_period: RatePeriod = RatePeriod.MONTH,
    interest_kind: InterestKind = InterestKind.SIMPLE,
    db: Session = Depends(get_db),
) -> LoanOut | None:
    """The open loan a new one with these details would be added to, or null."""
    body = LoanIn(direction=direction, name=name, amount=1, date=date.today(), rate=rate,
                  rate_period=rate_period, interest_kind=interest_kind)
    found = matching_loan(db, body)
    return loan_out(db, found) if found else None


@router.get("/{loan_id}", response_model=LoanOut)
def get_loan(loan_id: int, db: Session = Depends(get_db)) -> LoanOut:
    return loan_out(db, find_loan(db, loan_id))


@router.post("", response_model=LoanOut, status_code=status.HTTP_201_CREATED)
def create_loan(body: LoanIn, db: Session = Depends(get_db), ctx: BookCtx = Depends(can_write)) -> LoanOut:
    _not_future(body.date)
    if body.due_date is not None and body.due_date < body.date:
        raise ApiError(422, "The due date can't be before the loan date.", "due_before_start", field="due_date")
    money = _money_account(db, body.account_id) if body.account_id is not None else None
    amount = paise(body.amount)

    # Adding to a loan picked on the form (a top-up)
    if body.loan_account_id is not None:
        account = find_loan(db, body.loan_account_id)
        if engine.direction(account) != body.direction:
            word = "lent" if engine.direction(account) == LoanDirection.LENT else "borrowed"
            raise ApiError(422, f"{account.name} is money {word}. Pick a loan of the same kind.", "direction_mismatch",
                           field="loan_account_id")
        if money is None:
            raise ApiError(422, "Choose the account the money went from or came into.", "need_account", field="account_id")
        if account.close_kind == CloseKind.WRITTEN_OFF:
            # lending more on a loan that was written off: it is open again (as Reopen does)
            _assert_may_change(ctx, account)
            account.closed_on = account.close_kind = None
        if body.due_date is not None:
            account.loan_due = body.due_date
        _add_transfer(db, account, money, amount, body.date, "TOPUP", body.note or _note(account, "TOPUP"))
        engine.sync(db, account)
        db.commit()
        return loan_out(db, account)

    # Same person, same terms: ask before making a second loan
    if not body.new_loan:
        same = matching_loan(db, body)
        if same is not None:
            raise ApiError(
                409,
                f"There is already a loan with {same.name} on the same terms. Add this to it, or make a new loan.",
                "same_loan",
                loan_account_id=same.id,
                name=same.name,
                owed=rupees(engine.state(db, same).owed),
            )

    account = Account(
        name=_free_name(db, body.name),
        type=AccountType.LOAN,
        loan_direction=body.direction,
        start_date=body.date,
        is_default=False,
        keywords=_words(body.name),
    )
    _set_terms(account, body)
    sign = 1 if body.direction == LoanDirection.LENT else -1
    account.opening_paise = 0 if money is not None else sign * amount
    db.add(account)
    db.flush()
    if money is not None:
        _add_transfer(db, account, money, amount, body.date, "TOPUP", _note(account, "TOPUP"))
    engine.sync(db, account)
    db.commit()
    db.refresh(account)
    return loan_out(db, account)


@router.put("/{loan_id}", response_model=LoanOut)
def update_loan(loan_id: int, body: LoanEditIn, db: Session = Depends(get_db), ctx: BookCtx = Depends(can_write)) -> LoanOut:
    """Change the name or terms. Every interest row is worked out again."""
    account = find_loan(db, loan_id)
    _assert_may_change(ctx, account)
    clash = db.scalar(
        select(Account.id).where(func.lower(Account.name) == body.name.lower(), Account.id != account.id)
    )
    if clash is not None:
        raise ApiError(409, f"An account named '{body.name}' already exists.", "duplicate_name", field="name")
    if account.opening_paise and body.start_date is not None:
        _not_future(body.start_date, "start_date")
        account.start_date = body.start_date
    if account.opening_paise and body.opening is not None:
        account.opening_paise = engine.sign(account) * paise(body.opening)
    if body.due_date is not None and account.start_date and body.due_date < account.start_date:
        raise ApiError(422, "The due date can't be before the loan date.", "due_before_start", field="due_date")
    account.name = body.name
    account.keywords = _words(body.name)
    _set_terms(account, body)
    engine.sync(db, account)
    db.commit()
    db.refresh(account)
    return loan_out(db, account)


@router.delete("/{loan_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_loan(loan_id: int, db: Session = Depends(get_db), ctx: BookCtx = Depends(can_write)) -> Response:
    """Remove the loan with all its payments and interest rows. The cash / bank
    accounts it moved money in and out of go back to as if it never happened."""
    account = find_loan(db, loan_id)
    _assert_may_change(ctx, account)
    for t in engine.loan_transfers(db, account.id):
        db.delete(t)
    for row in db.scalars(select(Transaction).where(Transaction.account_id == account.id)).all():
        db.delete(row)
    db.flush()
    db.delete(account)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{loan_id}/split", response_model=SplitOut)
def preview_split(
    loan_id: int,
    amount: float = Query(gt=0, le=100_000_000),
    on: date | None = Query(default=None, alias="date"),
    replacing: int | None = Query(default=None, description="id of the payment (transfer) being edited"),
    db: Session = Depends(get_db),
) -> SplitOut:
    """How a payment would be used, before it is saved."""
    account = find_loan(db, loan_id)
    day = on or date.today()
    pay = paise(amount)
    try:
        # the loan as it stands on that day: earlier rows only, interest added up to the day
        events = [e for e in engine.events_of(db, account, skip_transfer=replacing) if e.day <= day]
        before = engine.run(engine.terms_of(account), events + [engine.Event(day, 0, None, 10**9)], day)
    except engine.LoanProblem as p:
        raise engine.problem_error(account, p) from p
    # interest is added up to the payment's day, so `before` already holds it
    interest = min(pay, before.unpaid)
    principal = min(pay - interest, before.principal)
    return SplitOut(
        amount=amount,
        interest=rupees(interest),
        principal=rupees(principal),
        owed_before=rupees(before.owed),
        left_after=rupees(max(before.owed - pay, 0)),
    )


@router.post("/{loan_id}/payments", response_model=LoanOut, status_code=status.HTTP_201_CREATED)
def add_payment(loan_id: int, body: PaymentIn, db: Session = Depends(get_db), _ctx: BookCtx = Depends(can_write)) -> LoanOut:
    """Money paid back on the loan (PAYMENT), or more lent / borrowed on it (TOPUP)."""
    account = find_loan(db, loan_id)
    _not_future(body.date)
    money = _money_account(db, body.account_id)
    if body.kind == "TOPUP" and account.close_kind == CloseKind.WRITTEN_OFF:
        raise ApiError(409, f"{account.name} was closed. Reopen it first.", "loan_closed")
    _add_transfer(db, account, money, paise(body.amount), body.date, body.kind, body.note or _note(account, body.kind))
    engine.sync(db, account)
    db.commit()
    return loan_out(db, account)


@router.post("/{loan_id}/close", response_model=LoanOut)
def close_loan(loan_id: int, body: CloseIn, db: Session = Depends(get_db), ctx: BookCtx = Depends(can_write)) -> LoanOut:
    """Close the loan on a day. What is still owed then is written off."""
    account = find_loan(db, loan_id)
    _assert_may_change(ctx, account)
    _not_future(body.date)
    if account.start_date and body.date < account.start_date:
        raise ApiError(422, "The date can't be before the loan started.", "date_too_early", field="date")
    account.closed_on, account.close_kind = body.date, CloseKind.WRITTEN_OFF
    engine.sync(db, account)
    db.commit()
    return loan_out(db, account)


@router.post("/{loan_id}/reopen", response_model=LoanOut)
def reopen_loan(loan_id: int, db: Session = Depends(get_db), ctx: BookCtx = Depends(can_write)) -> LoanOut:
    """Undo a close: the write-off goes and interest runs on."""
    account = find_loan(db, loan_id)
    _assert_may_change(ctx, account)
    if account.close_kind != CloseKind.WRITTEN_OFF:
        raise ApiError(409, "This loan was paid back in full. Add more money to it to open it again.", "not_written_off")
    account.closed_on = account.close_kind = None
    engine.sync(db, account)
    db.commit()
    return loan_out(db, account)

