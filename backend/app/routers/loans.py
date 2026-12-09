"""Loans with people: money lent or borrowed, and its repayments.

Rules:
  - The loan amount moves the balance of the chosen account when the loan starts
    (lent: out, borrowed: in) and is never spending or income.
  - Interest is optional and simple: a rate per month or per year (app/loans.py).
  - A repayment pays the interest due first, then the loan amount. Its interest part
    is saved as a normal entry (income "Interest" when lent, expense "EMI & loan
    payments" when borrowed), so the totals count it. That entry belongs to the
    repayment: it changes or goes when the repayment does.
  - Only the latest repayment can be changed or deleted, because every split depends
    on the ones before it. Once a loan has repayments, its direction, amount, date
    and interest are fixed.
  - A loan closes by itself when nothing is left, and reopens if that repayment is deleted.
  - Overdue: the due date has passed and something is still owed.
  - Roles as for entries: a Viewer only reads; a Member adds, and changes only their own.
"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import loans as loan_math
from ..db import get_db
from ..deps import BookCtx, book_ctx, can_write
from ..errors import ApiError, not_found
from ..ledger import check_changes
from ..models import (
    Account,
    Category,
    EntryKind,
    EntrySource,
    Loan,
    LoanDirection,
    LoanRepayment,
    Transaction,
    utcnow,
)
from ..schemas import (
    LoanIn,
    LoanListOut,
    LoanOut,
    PersonOut,
    RepaymentIn,
    RepaymentOut,
    SplitOut,
    paise,
    rupees,
)

router = APIRouter(prefix="/api/loans", tags=["loans"], dependencies=[Depends(book_ctx)])


# --- helpers -----------------------------------------------------------------


def _find(db: Session, loan_id: int) -> Loan:
    loan = db.get(Loan, loan_id)
    if loan is None:
        raise not_found("Loan", loan_id)
    return loan


def _person(user) -> PersonOut | None:
    return PersonOut.model_validate(user) if user is not None else None


def _out(loan: Loan, detail: bool = False) -> LoanOut:
    now = loan_math.state(loan)
    rows = loan.repayments
    return LoanOut(
        id=loan.id,
        direction=loan.direction,
        person=loan.person_name,
        amount=rupees(loan.principal_paise),
        account_id=loan.account_id,
        date=loan.start_date,
        due_date=loan.due_date,
        rate=loan.rate_bp / 100,
        rate_period=loan.rate_period,
        note=loan.note,
        closed=loan.closed_at is not None,
        created_by=_person(loan.creator),
        principal_left=rupees(now.principal_left),
        interest_due=rupees(now.interest_due),
        total_due=rupees(now.total_due),
        interest_total=rupees(now.interest_total),
        repaid=rupees(now.repaid),
        overdue=now.overdue,
        days_overdue=now.days_overdue,
        repayment_count=len(rows),
        repayments=[
            RepaymentOut(
                id=r.id,
                date=r.date,
                amount=rupees(r.amount_paise),
                account_id=r.account_id,
                principal=rupees(r.principal_paise),
                interest=rupees(r.interest_paise),
                is_latest=r is rows[-1],
                created_by=_person(r.creator),
            )
            for r in reversed(rows)  # newest first
        ]
        if detail
        else None,
    )


def _need_account(db: Session, account_id: int) -> None:
    if db.get(Account, account_id) is None:
        raise ApiError(422, f"Account {account_id} does not exist.", "unknown_account", field="account_id")


def _not_future(day: date, field: str = "date") -> None:
    if day > date.today():
        raise ApiError(422, "The date can't be in the future.", "future_date", field=field)


def _start_move(direction: LoanDirection, account_id: int, amount: int) -> list[tuple[int, int]]:
    """Lending takes money out of the account; borrowing puts it in."""
    return [(account_id, -amount if direction == LoanDirection.LENT else amount)]


def _repay_move(direction: LoanDirection, account_id: int, amount: int) -> list[tuple[int, int]]:
    """A repayment does the opposite: lent money comes back in, borrowed money goes out."""
    return [(account_id, amount if direction == LoanDirection.LENT else -amount)]


def _interest_category(db: Session, direction: LoanDirection) -> Category:
    kind, key = (EntryKind.INCOME, "interest") if direction == LoanDirection.LENT else (EntryKind.EXPENSE, "emi")
    found = db.scalar(select(Category).where(Category.key == key)) or db.scalar(
        select(Category).where(Category.kind == kind).order_by(Category.sort_order, Category.id).limit(1)
    )
    if found is None:
        raise ApiError(409, "This book has no category to record the interest under.", "no_category")
    return found


def _set_interest_entry(db: Session, loan: Loan, rep: LoanRepayment) -> None:
    """Keep the repayment's interest entry in step with its interest part."""
    entry = db.get(Transaction, rep.interest_transaction_id) if rep.interest_transaction_id else None
    if rep.interest_paise <= 0:
        if entry is not None:
            rep.interest_transaction_id = None
            db.flush()
            db.delete(entry)
        return
    if entry is None:
        entry = Transaction(source=EntrySource.FORM)
        db.add(entry)
    category = _interest_category(db, loan.direction)
    entry.type = category.kind
    entry.category_id = category.id
    entry.amount_paise = rep.interest_paise
    entry.account_id = rep.account_id
    entry.date = rep.date
    entry.note = f"Interest: {loan.person_name}"[:200]
    db.flush()
    rep.interest_transaction_id = entry.id


def _close_or_reopen(loan: Loan, rows: list[LoanRepayment]) -> None:
    """Closed when the loan amount is all back and no interest was left unpaid."""
    left = loan.principal_paise - sum(r.principal_paise for r in rows)
    settled = bool(rows) and left <= 0 and loan_math.state(loan, rows[-1].date, rows).total_due <= 0
    if settled and loan.closed_at is None:
        loan.closed_at = utcnow()
    elif not settled:
        loan.closed_at = None


def _assert_may_change(ctx: BookCtx, created_by: int | None, what: str) -> None:
    if not ctx.may_change(created_by):
        raise ApiError(403, f"You can only change {what} you added.", "not_your_entry")


# --- loans -------------------------------------------------------------------


@router.get("", response_model=LoanListOut)
def list_loans(db: Session = Depends(get_db)) -> LoanListOut:
    """Every loan with where it stands today: open ones first, newest first."""
    rows = db.scalars(select(Loan).order_by(Loan.closed_at.is_not(None), Loan.start_date.desc(), Loan.id.desc())).all()
    return LoanListOut(totals=loan_math.totals(db), items=[_out(loan) for loan in rows])


@router.get("/{loan_id}", response_model=LoanOut)
def get_loan(loan_id: int, db: Session = Depends(get_db)) -> LoanOut:
    return _out(_find(db, loan_id), detail=True)


def _check_dates(body: LoanIn) -> None:
    _not_future(body.date)
    if body.due_date is not None and body.due_date < body.date:
        raise ApiError(422, "The due date can't be before the loan date.", "due_before_start", field="due_date")


@router.post("", response_model=LoanOut, status_code=status.HTTP_201_CREATED)
def create_loan(body: LoanIn, db: Session = Depends(get_db), _ctx: BookCtx = Depends(can_write)) -> LoanOut:
    _need_account(db, body.account_id)
    _check_dates(body)
    amount = paise(body.amount)
    check_changes(db, _start_move(body.direction, body.account_id, amount))
    loan = Loan(
        direction=body.direction,
        person_name=body.person,
        principal_paise=amount,
        start_date=body.date,
        account_id=body.account_id,
        rate_bp=round(body.rate * 100),
        rate_period=body.rate_period,
        due_date=body.due_date,
        note=body.note,
    )
    db.add(loan)
    db.commit()
    db.refresh(loan)
    return _out(loan, detail=True)


@router.put("/{loan_id}", response_model=LoanOut)
def update_loan(loan_id: int, body: LoanIn, db: Session = Depends(get_db), ctx: BookCtx = Depends(can_write)) -> LoanOut:
    loan = _find(db, loan_id)
    _assert_may_change(ctx, loan.created_by, "loans")
    _need_account(db, body.account_id)
    _check_dates(body)
    amount = paise(body.amount)
    rate_bp = round(body.rate * 100)
    if loan.repayments and (
        body.direction != loan.direction
        or amount != loan.principal_paise
        or body.date != loan.start_date
        or rate_bp != loan.rate_bp
        or (rate_bp and body.rate_period != loan.rate_period)
    ):
        raise ApiError(
            409,
            "This loan has repayments, so its type, amount, date and interest can't change. Delete the repayments first.",
            "loan_has_repayments",
        )
    check_changes(
        db,
        _start_move(body.direction, body.account_id, amount),
        undo=_start_move(loan.direction, loan.account_id, loan.principal_paise),
    )
    loan.direction = body.direction
    loan.person_name = body.person
    loan.principal_paise = amount
    loan.start_date = body.date
    loan.account_id = body.account_id
    loan.rate_bp = rate_bp
    loan.rate_period = body.rate_period
    loan.due_date = body.due_date
    loan.note = body.note
    db.commit()
    db.refresh(loan)
    return _out(loan, detail=True)


@router.delete("/{loan_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_loan(loan_id: int, db: Session = Depends(get_db), ctx: BookCtx = Depends(can_write)) -> Response:
    """Remove the loan with its repayments and their interest entries."""
    loan = _find(db, loan_id)
    _assert_may_change(ctx, loan.created_by, "loans")
    for rep in list(loan.repayments):
        entry = db.get(Transaction, rep.interest_transaction_id) if rep.interest_transaction_id else None
        db.delete(rep)
        db.flush()
        if entry is not None:
            db.delete(entry)
    db.flush()
    db.delete(loan)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- repayments --------------------------------------------------------------


@router.get("/{loan_id}/split", response_model=SplitOut)
def preview_split(
    loan_id: int,
    amount: float = Query(gt=0, le=10_000_000),
    on: date | None = Query(default=None, alias="date"),
    replacing: int | None = Query(default=None, description="id of the repayment being edited"),
    db: Session = Depends(get_db),
) -> SplitOut:
    """How a repayment would be used, before it is saved."""
    loan = _find(db, loan_id)
    others = [r for r in loan.repayments if r.id != replacing]
    interest, principal, before = loan_math.split(loan, paise(amount), on or date.today(), others)
    return SplitOut(
        amount=amount,
        interest=rupees(interest),
        principal=rupees(principal),
        left_after=rupees(before.principal_left - principal),
        total_due=rupees(before.total_due),
    )


def _save_repayment(db: Session, loan: Loan, rep: LoanRepayment | None, body: RepaymentIn) -> LoanRepayment:
    _need_account(db, body.account_id)
    _not_future(body.date)
    others = [r for r in loan.repayments if r is not rep]
    earliest = others[-1].date if others else loan.start_date
    if body.date < earliest:
        raise ApiError(
            422,
            "The date can't be before the loan date or the last repayment.",
            "date_too_early",
            field="date",
            earliest=earliest.isoformat(),
        )
    amount = paise(body.amount)
    interest, principal, _before = loan_math.split(loan, amount, body.date, others)
    check_changes(
        db,
        _repay_move(loan.direction, body.account_id, amount),
        undo=_repay_move(loan.direction, rep.account_id, rep.amount_paise) if rep is not None else (),
    )
    if rep is None:
        rep = LoanRepayment(loan_id=loan.id)
        db.add(rep)
    rep.date = body.date
    rep.amount_paise = amount
    rep.account_id = body.account_id
    rep.principal_paise = principal
    rep.interest_paise = interest
    db.flush()
    _set_interest_entry(db, loan, rep)
    _close_or_reopen(loan, others + [rep])
    db.commit()
    db.refresh(loan)
    return rep


def _latest(loan: Loan, repayment_id: int) -> LoanRepayment:
    rep = next((r for r in loan.repayments if r.id == repayment_id), None)
    if rep is None:
        raise not_found("Repayment", repayment_id)
    if rep is not loan.repayments[-1]:
        raise ApiError(409, "Only the latest repayment can be changed or deleted.", "not_latest")
    return rep


@router.post("/{loan_id}/repayments", response_model=LoanOut, status_code=status.HTTP_201_CREATED)
def add_repayment(
    loan_id: int, body: RepaymentIn, db: Session = Depends(get_db), _ctx: BookCtx = Depends(can_write)
) -> LoanOut:
    loan = _find(db, loan_id)
    _save_repayment(db, loan, None, body)
    return _out(loan, detail=True)


@router.put("/{loan_id}/repayments/{repayment_id}", response_model=LoanOut)
def update_repayment(
    loan_id: int, repayment_id: int, body: RepaymentIn, db: Session = Depends(get_db), ctx: BookCtx = Depends(can_write)
) -> LoanOut:
    loan = _find(db, loan_id)
    rep = _latest(loan, repayment_id)
    _assert_may_change(ctx, rep.created_by, "repayments")
    _save_repayment(db, loan, rep, body)
    return _out(loan, detail=True)


@router.delete("/{loan_id}/repayments/{repayment_id}", response_model=LoanOut)
def delete_repayment(
    loan_id: int, repayment_id: int, db: Session = Depends(get_db), ctx: BookCtx = Depends(can_write)
) -> LoanOut:
    loan = _find(db, loan_id)
    rep = _latest(loan, repayment_id)
    _assert_may_change(ctx, rep.created_by, "repayments")
    entry = db.get(Transaction, rep.interest_transaction_id) if rep.interest_transaction_id else None
    remaining = [r for r in loan.repayments if r is not rep]
    db.delete(rep)
    db.flush()
    if entry is not None:
        db.delete(entry)
    _close_or_reopen(loan, remaining)
    db.commit()
    db.refresh(loan)
    return _out(loan, detail=True)
