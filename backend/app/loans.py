"""Loan accounts: the interest engine.

A loan with a person (or a bank) is an account of type LOAN:
    lent      balance above zero: money to come back. Its interest is income.
    borrowed  balance below zero: money to give back. Its interest is expense.

Everything that happens to a loan is a row the rest of the app already knows:
    - the amount owed when the loan was entered without moving money: the account's opening
    - money given or received (the loan itself, a top-up, a repayment): a transfer
      between the loan account and a cash / bank account
    - interest: an income or expense entry on the loan account, written by this module
      (Transaction.auto = INTEREST), never by a person
    - a write-off when a loan is closed with money still owed (Transaction.auto = WRITE_OFF)

So the balance, net worth, the statement and the month's totals need no loan maths:
they add up rows. This module only decides which interest rows exist.

How interest is worked out (`run`), replaying the loan from its first day:
    - Interest is added on every interest day (each month on `interest_day`, by default
      the day the loan started) and on the day of every payment or top-up, so a payment
      always sees the interest up to its own date.
    - Simple: interest on the loan amount still owed. Unpaid interest earns nothing.
      Compound: interest on everything owed, loan amount plus unpaid interest.
    - Time:  per month: whole calendar months plus leftover days / 30;  per year: days / 365.
    - A payment clears the unpaid interest first, then the loan amount: that is its split.
    - A payment larger than what is owed on its date is refused.
    - Balance back to zero: the loan is settled (closed). A later top-up reopens it.
    - Closed with money still owed (`close`): the rest is written off on that day, and
      nothing may be dated after it until the loan is reopened.

`sync` writes the result: it makes the saved interest rows match the replay, so any
add, edit or delete, of any date, simply runs it again. The daily job (`sync_all`)
does the same for every open loan, so interest days that passed while nobody opened
the app still get their entry. Running it twice changes nothing.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date
from fractions import Fraction

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .errors import ApiError
from .models import (
    Account,
    AccountType,
    AutoEntry,
    Category,
    CloseKind,
    EntryKind,
    EntrySource,
    InterestKind,
    LoanDirection,
    RatePeriod,
    Transaction,
    Transfer,
)
from .schemas import LoanTotals, rupees


# --- time ----------------------------------------------------------------------


def _periods(period: RatePeriod, start: date, end: date) -> Fraction:
    """How many rate periods lie between two dates (0 when `end` is not after `start`)."""
    if end <= start:
        return Fraction(0)
    if period == RatePeriod.YEAR:
        return Fraction((end - start).days, 365)
    months = (end.year - start.year) * 12 + (end.month - start.month)
    if end.day < start.day:
        months -= 1
    m = start.year * 12 + start.month - 1 + months
    year, month = m // 12, m % 12 + 1
    anchor = date(year, month, min(start.day, calendar.monthrange(year, month)[1]))
    if anchor > end:  # 31 Jan -> 28 Feb: the clamped anchor can overshoot
        return Fraction((end - start).days, 30)
    return months + Fraction((end - anchor).days, 30)


def _round(value: Fraction) -> int:
    return int(value + Fraction(1, 2))


def _month_day(year: int, month: int, day: int) -> date:
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def interest_days(anchor_day: int, after: date, until: date) -> list[date]:
    """Each month's interest day strictly after `after`, up to and including `until`."""
    out: list[date] = []
    y, m = after.year, after.month
    while True:
        d = _month_day(y, m, anchor_day)
        if d > until:
            return out
        if d > after:
            out.append(d)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


# --- the replay -----------------------------------------------------------------


@dataclass
class Event:
    """Something that moves what is owed. `amount` is in paise, from the lender's
    side of the loan: above zero more is owed (the loan, a top-up), below zero less
    (a payment)."""

    day: date
    amount: int
    transfer_id: int | None = None  # None for the opening amount or a hand entry
    order: int = 0  # same-day order: the opening first, then in the order saved


@dataclass
class Split:
    interest: int  # paise of the payment that cleared interest
    principal: int  # paise that cleared the loan amount (or, for a top-up, was added to it)


@dataclass
class Posting:
    day: date
    amount: int  # paise, always above zero
    auto: AutoEntry


@dataclass
class Result:
    postings: list[Posting] = field(default_factory=list)
    splits: dict[int, Split] = field(default_factory=dict)  # by transfer id
    principal: int = 0  # loan amount still owed, after the last event / interest day
    unpaid: int = 0  # interest added and not yet paid
    interest_total: int = 0  # all interest added so far
    lent_total: int = 0  # everything given (or borrowed), opening included
    repaid_total: int = 0
    accrued_since: date | None = None  # interest is added up to this day
    pending: int = 0  # interest from accrued_since to the end day, not added yet
    settled_on: date | None = None  # the balance came back to zero on this day (and stays there)
    first_day: date | None = None

    @property
    def owed(self) -> int:
        return self.principal + self.unpaid


class LoanProblem(Exception):
    """The loan's rows don't add up: a payment more than is owed, or a row after a write-off."""

    def __init__(self, code: str, day: date, owed: int = 0, transfer_id: int | None = None):
        super().__init__(code)
        self.code, self.day, self.owed, self.transfer_id = code, day, owed, transfer_id


@dataclass
class Terms:
    rate_bp: int = 0
    rate_period: RatePeriod = RatePeriod.MONTH
    kind: InterestKind = InterestKind.SIMPLE
    interest_day: int | None = None
    start: date | None = None
    write_off_on: date | None = None  # closed with money owed: the rest is written off on this day


def run(terms: Terms, events: list[Event], end: date) -> Result:
    """Replay a loan from its first event up to `end` (today). Pure: no database.
    Raises LoanProblem when the rows don't add up."""
    out = Result()
    events = sorted(events, key=lambda e: (e.day, e.order))
    if not events:
        return out
    out.first_day = events[0].day
    rate = Fraction(terms.rate_bp, 10_000)
    anchor = terms.interest_day or (terms.start or events[0].day).day
    stop = min(end, terms.write_off_on) if terms.write_off_on else end
    if terms.write_off_on:
        late = next((e for e in events if e.day > terms.write_off_on), None)
        if late is not None:
            raise LoanProblem("loan_closed", late.day, transfer_id=late.transfer_id)

    at = events[0].day  # interest counted up to here

    def base() -> int:
        return out.principal + (out.unpaid if terms.kind == InterestKind.COMPOUND else 0)

    def accrue(to: date) -> None:
        nonlocal at
        if to <= at:
            return
        if rate and base() > 0:
            amount = _round(base() * rate * _periods(terms.rate_period, at, to))
            if amount > 0:
                out.postings.append(Posting(to, amount, AutoEntry.INTEREST))
                out.unpaid += amount
                out.interest_total += amount
        at = to

    def accrue_through(to: date) -> None:
        for d in interest_days(anchor, at, to):
            accrue(d)
        accrue(to)

    for e in events:
        accrue_through(e.day)
        if e.amount >= 0:
            out.principal += e.amount
            out.lent_total += e.amount
            if e.transfer_id is not None:
                out.splits[e.transfer_id] = Split(0, e.amount)
            if e.amount:
                out.settled_on = None
        else:
            pay = -e.amount
            if pay > out.owed:
                raise LoanProblem("more_than_owed", e.day, out.owed, e.transfer_id)
            interest = min(pay, out.unpaid)
            out.unpaid -= interest
            out.principal -= pay - interest
            out.repaid_total += pay
            if e.transfer_id is not None:
                out.splits[e.transfer_id] = Split(interest, pay - interest)
            if out.owed == 0:
                out.settled_on = e.day

    for d in interest_days(anchor, at, stop):
        accrue(d)
    if terms.write_off_on:
        accrue(terms.write_off_on)
        if out.owed > 0:
            out.postings.append(Posting(terms.write_off_on, out.owed, AutoEntry.WRITE_OFF))
            out.principal = out.unpaid = 0
    out.accrued_since = at
    if rate and base() > 0 and stop > at:
        out.pending = _round(base() * rate * _periods(terms.rate_period, at, stop))
    return out


# --- reading a loan account from the database ------------------------------------


def direction(account: Account) -> LoanDirection:
    return account.loan_direction or LoanDirection.BORROWED  # a bank loan from before loan accounts


def sign(account: Account) -> int:
    """+1 lent (the balance is money to get), -1 borrowed (money to give)."""
    return 1 if direction(account) == LoanDirection.LENT else -1


def terms_of(account: Account) -> Terms:
    return Terms(
        rate_bp=account.rate_bp or 0,
        rate_period=account.rate_period or RatePeriod.MONTH,
        kind=account.interest_kind or InterestKind.SIMPLE,
        interest_day=account.interest_day,
        start=account.start_date,
        write_off_on=account.closed_on if account.close_kind == CloseKind.WRITTEN_OFF else None,
    )


def loan_transfers(db: Session, account_id: int) -> list[Transfer]:
    return db.scalars(
        select(Transfer)
        .where(or_(Transfer.from_account_id == account_id, Transfer.to_account_id == account_id))
        .order_by(Transfer.date, Transfer.id)
    ).all()


def events_of(db: Session, account: Account, skip_transfer: int | None = None, extra: list[Event] | None = None) -> list[Event]:
    """The loan's events, from the lender's side. Interest and write-off rows are not events:
    they are what the replay produces. A hand entry on the account (none should exist) counts
    as a change of the loan amount so the balance still adds up."""
    s = sign(account)
    events: list[Event] = []
    start = account.start_date or (account.created_at.date() if account.created_at else date.today())
    if account.opening_paise:
        events.append(Event(start, s * account.opening_paise, None, 0))
    for t in loan_transfers(db, account.id):
        if t.id == skip_transfer:
            continue
        delta = t.amount_paise if t.to_account_id == account.id else -t.amount_paise
        events.append(Event(t.date, s * delta, t.id, t.id + 1))
    for row in db.scalars(select(Transaction).where(Transaction.account_id == account.id, Transaction.auto.is_(None))):
        delta = row.amount_paise if row.type == EntryKind.INCOME else -row.amount_paise
        events.append(Event(row.date, s * delta, None, 1))
    events.extend(extra or [])
    return events


def replay(db: Session, account: Account, end: date | None = None, **kw) -> Result:
    return run(terms_of(account), events_of(db, account, **kw), end or date.today())


def problem_error(account: Account, p: LoanProblem) -> ApiError:
    when = p.day.strftime("%d %b %Y").lstrip("0")
    if p.code == "loan_closed":
        return ApiError(
            409,
            f"{account.name} was closed on {account.closed_on:%d %b %Y}. Reopen it before adding anything dated after that.",
            "loan_closed",
            field="date",
        )
    return ApiError(
        422,
        f"On {when} {account.name} owes only ₹{rupees(p.owed):,}. A payment can't be more than that.",
        "more_than_owed",
        field="amount",
        owed=rupees(p.owed),
        date=p.day.isoformat(),
    )


# --- writing the interest rows ------------------------------------------------------


def _category(db: Session, kind: EntryKind, keys: tuple[str, ...]) -> Category:
    """The category for a loan row: the first of `keys` (category keys). A book made
    before that category existed (e.g. "Interest paid") gets it now, placed next to the
    next key's category; the other keys and the first category of the kind are fallbacks."""
    found = db.scalar(select(Category).where(Category.key == keys[0], Category.kind == kind))
    if found is not None:
        return found
    from .seed import CATEGORIES

    standard = next((row for row in CATEGORIES.values() if row["key"] == keys[0] and row["kind"] == kind), None)
    if standard is not None:
        near = db.scalar(select(Category.sort_order).where(Category.kind == kind, Category.key.in_(keys[1:])).limit(1))
        last = db.scalar(select(func.max(Category.sort_order)))
        made = Category(sort_order=near if near is not None else (last or 0) + 1, **standard)
        db.add(made)
        db.flush()
        return made
    for key in keys[1:]:
        found = db.scalar(select(Category).where(Category.key == key, Category.kind == kind))
        if found is not None:
            return found
    found = db.scalar(select(Category).where(Category.kind == kind).order_by(Category.sort_order, Category.id).limit(1))
    if found is None:
        raise ApiError(409, "This book has no category to record loan interest under.", "no_category")
    return found


def _row_shape(account: Account, p: Posting) -> tuple[EntryKind, tuple[str, ...], str]:
    lent = direction(account) == LoanDirection.LENT
    if p.auto == AutoEntry.INTEREST:
        if lent:
            return EntryKind.INCOME, ("interest", "other_income"), f"Interest: {account.name}"
        return EntryKind.EXPENSE, ("interest_paid", "emi_loan_payments", "other_expenses"), f"Interest: {account.name}"
    if lent:
        return EntryKind.EXPENSE, ("other_expenses",), f"Loan written off: {account.name}"
    return EntryKind.INCOME, ("other_income",), f"Loan waived: {account.name}"


def sync(db: Session, account: Account, end: date | None = None) -> Result:
    """Make the account's interest / write-off rows match the replay, and its settled
    state. Raises ApiError when the loan's rows don't add up (nothing is committed here)."""
    try:
        result = replay(db, account, end)
    except LoanProblem as p:
        raise problem_error(account, p) from p
    saved = db.scalars(
        select(Transaction).where(Transaction.account_id == account.id, Transaction.auto.is_not(None))
        .order_by(Transaction.date, Transaction.id)
    ).all()
    categories: dict[tuple, Category] = {}
    for i, p in enumerate(result.postings):
        kind, keys, note = _row_shape(account, p)
        if (kind, keys) not in categories:
            categories[(kind, keys)] = _category(db, kind, keys)
        row = saved[i] if i < len(saved) else None
        if row is None:
            row = Transaction(source=EntrySource.FORM, account_id=account.id)
            db.add(row)
        row.type, row.auto, row.amount_paise, row.date = kind, p.auto, p.amount, p.day
        row.category_id, row.note = categories[(kind, keys)].id, note[:200]
    for row in saved[len(result.postings):]:
        db.delete(row)
    # Settled: back to zero after something was paid. A write-off keeps its own close.
    if account.close_kind != CloseKind.WRITTEN_OFF:
        if result.settled_on is not None and result.owed == 0:
            account.closed_on, account.close_kind = result.settled_on, CloseKind.SETTLED
        else:
            account.closed_on = account.close_kind = None
    db.flush()
    return result


def sync_touching(db: Session, *account_ids: int | None) -> None:
    """After a transfer changed: replay the loan accounts on either side, and work out a
    credit card's interest and late fees again (app/cards.py)."""
    from . import cards

    for account_id in {a for a in account_ids if a is not None}:
        account = db.get(Account, account_id)
        if account is not None and account.is_loan:
            sync(db, account)
        elif account is not None and account.type == AccountType.CREDIT_CARD:
            cards.sync(db, account)


def sync_all(db: Session) -> int:
    """Bring every open loan with interest in the session's book up to today, one commit
    per loan. A loan whose rows don't add up is left as it is (its next edit reports it).
    Returns how many loans were brought up to date."""
    count = 0
    ids = db.scalars(select(Account.id).where(Account.type == AccountType.LOAN)).all()
    for account_id in ids:
        account = db.get(Account, account_id)
        if account is None or not account.rate_bp or account.close_kind == CloseKind.WRITTEN_OFF:
            continue
        try:
            sync(db, account)
            db.commit()
            count += 1
        except ApiError:
            db.rollback()
    return count


# --- what the screens show ------------------------------------------------------------


@dataclass
class LoanState:
    owed: int  # paise: loan amount + interest added, not paid
    principal: int
    unpaid: int
    pending: int  # interest since the last interest day, not added yet
    interest_total: int
    lent_total: int
    repaid_total: int
    overdue: bool
    days_overdue: int
    splits: dict[int, Split]
    accrued_since: date | None


def state(db: Session, account: Account, today: date | None = None) -> LoanState:
    today = today or date.today()
    try:
        r = replay(db, account, today)
    except LoanProblem:
        r = Result()
    due = account.loan_due
    owed_now = r.owed + r.pending
    overdue = bool(due and due < today and owed_now > 0 and not account.is_closed)
    return LoanState(
        owed=r.owed,
        principal=r.principal,
        unpaid=r.unpaid,
        pending=r.pending,
        interest_total=r.interest_total,
        lent_total=r.lent_total,
        repaid_total=r.repaid_total,
        overdue=overdue,
        days_overdue=(today - due).days if overdue else 0,
        splits=r.splits,
        accrued_since=r.accrued_since,
    )


def totals(db: Session) -> LoanTotals:
    """What is still to come back and to give back across open loans, interest so far included."""
    lent = borrowed = overdue = open_count = 0
    for account in db.scalars(select(Account).where(Account.type == AccountType.LOAN)).all():
        if account.is_closed:
            continue
        now = state(db, account)
        open_count += 1
        overdue += now.overdue
        if direction(account) == LoanDirection.LENT:
            lent += now.owed + now.pending
        else:
            borrowed += now.owed + now.pending
    return LoanTotals(lent=rupees(lent), borrowed=rupees(borrowed), overdue_count=overdue, open_count=open_count)


def splits_for(db: Session, transfers: list[Transfer]) -> dict[int, Split]:
    """Interest / principal split of each transfer that touches a loan account."""
    out: dict[int, Split] = {}
    loan_ids = set()
    for t in transfers:
        loan_ids.update((t.from_account_id, t.to_account_id))
    for account_id in loan_ids:
        account = db.get(Account, account_id)
        if account is not None and account.is_loan:
            out.update(state(db, account).splits)
    return out
