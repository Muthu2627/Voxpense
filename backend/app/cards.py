"""Credit card bills: what each bill was, what was paid by its due date, and the
interest and late fee the app adds when a bill is not paid in full.

A card with a bill day and a due day has a bill on every bill day:
    bill        what is owed on the card at the end of the bill day
    due date    the first due day after the bill day
    minimum due 5% of the bill, at least ₹100 (never more than the bill)
    paid        money that came into the card after the bill day: payments (transfers
                in) and refunds (income on the card)

Charges (only when the card has an interest rate or a late fee, and only for bills from the day charges were turned on, `charges_from`):
    - Paid in full by the due date: nothing.
    - Not paid in full by the due date: interest on the part of the bill still unpaid,
      day by day from the bill day to the next bill day, at the monthly rate x 12 / 365
      a day. It is added on the next bill day, so it is part of that bill.
    - Less than the minimum due paid by the due date: the late fee, the day after.
Both are expense entries on the card (Transaction.auto INTEREST / LATE_FEE), under
"Interest paid" and "Bank charges". Like loan interest, they are worked out again from
the start whenever the card's entries change (`sync`), so they always match; the daily
job adds the ones that fell due. They can't be edited by hand.

Simpler than a bank on purpose: new spending after a bill earns no interest here
(banks charge it from the purchase date once a bill is carried), and no GST is added.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Account, AccountType, AutoEntry, EntryKind, EntrySource, Transaction, Transfer

MIN_DUE_SHARE = 0.05  # minimum due: 5% of the bill
MIN_DUE_FLOOR = 100_00  # ... at least ₹100


@dataclass
class Bill:
    date: date  # the bill day
    due_date: date
    next_bill: date
    amount: int  # paise owed on the bill day
    min_due: int
    paid_by_due: int  # paid after the bill day, up to the due date
    paid: int  # paid after the bill day, up to today (or the next bill)

    @property
    def unpaid(self) -> int:
        return max(0, self.amount - self.paid)


@dataclass
class Posting:
    day: date
    auto: AutoEntry  # INTEREST or LATE_FEE
    amount: int  # paise
    bill: date  # the bill it is for


@dataclass
class Replay:
    bills: list[Bill] = field(default_factory=list)
    postings: list[Posting] = field(default_factory=list)


def _on(year: int, month: int, day: int) -> date:
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def _next_day_of_month(after: date, day: int) -> date:
    """The first date after `after` that falls on `day` of its month (31 = month's end)."""
    this = _on(after.year, after.month, day)
    if this > after:
        return this
    m = after.year * 12 + after.month  # next month, 0-based
    return _on(m // 12, m % 12 + 1, day)


def has_bills(account: Account) -> bool:
    return account.type == AccountType.CREDIT_CARD and bool(account.bill_day) and bool(account.due_day)


def charges_on(account: Account) -> bool:
    return (has_bills(account) and account.charges_from is not None
            and (account.rate_bp > 0 or account.late_fee_paise > 0))


def _start(account: Account, events: list[tuple[date, int]]) -> date:
    first = account.created_at.date() if account.created_at else date.today()
    if events:
        first = min(first, events[0][0])
    return first


def _events(db: Session, account: Account) -> list[tuple[date, int]]:
    """Money movements on the card, oldest first, not counting the app's own charges."""
    rows: list[tuple[date, int]] = []
    for day, kind, amount in db.execute(
        select(Transaction.date, Transaction.type, Transaction.amount_paise)
        .where(Transaction.account_id == account.id, Transaction.auto.is_(None))
    ).all():
        rows.append((day, amount if kind == EntryKind.INCOME else -amount))
    for day, src, dst, amount in db.execute(
        select(Transfer.date, Transfer.from_account_id, Transfer.to_account_id, Transfer.amount_paise)
        .where((Transfer.from_account_id == account.id) | (Transfer.to_account_id == account.id))
    ).all():
        rows.append((day, amount if dst == account.id else -amount))
    rows.sort(key=lambda r: r[0])
    return rows


def replay(db: Session, account: Account, end: date | None = None) -> Replay:
    """Every bill from the card's first day up to `end` (today), and the charges due by then."""
    end = end or date.today()
    out = Replay()
    if not has_bills(account):
        return out
    events = _events(db, account)
    charging = charges_on(account)
    rate_a_day = account.rate_bp / 10_000 * 12 / 365
    bill_day = _next_day_of_month(_start(account, events) - timedelta(days=1), account.bill_day)
    while bill_day <= end:
        due = _next_day_of_month(bill_day, account.due_day)
        next_bill = _next_day_of_month(bill_day, account.bill_day)
        balance = account.opening_paise + sum(d for day, d in events if day <= bill_day) \
            + sum(-p.amount for p in out.postings if p.day <= bill_day)
        owed = max(0, -balance)
        credits = [(day, d) for day, d in events if bill_day < day <= next_bill and d > 0]

        def paid_by(day: date) -> int:
            return sum(d for when, d in credits if when <= day)

        if owed:
            min_due = min(owed, max(round(owed * MIN_DUE_SHARE), MIN_DUE_FLOOR))
            bill = Bill(bill_day, due, next_bill, owed, min_due, paid_by(due), paid_by(min(end, next_bill)))
            out.bills.append(bill)
            if charging and bill_day >= account.charges_from and bill.paid_by_due < owed:
                if account.late_fee_paise and bill.paid_by_due < min_due and due + timedelta(days=1) <= end:
                    out.postings.append(Posting(due + timedelta(days=1), AutoEntry.LATE_FEE, account.late_fee_paise, bill_day))
                if account.rate_bp and next_bill <= end:
                    interest = 0.0
                    day = bill_day + timedelta(days=1)
                    while day <= next_bill:
                        interest += max(0, owed - paid_by(day)) * rate_a_day
                        day += timedelta(days=1)
                    if round(interest):
                        out.postings.append(Posting(next_bill, AutoEntry.INTEREST, round(interest), bill_day))
        out.postings.sort(key=lambda p: p.day)
        bill_day = next_bill
    return out


def latest_bill(db: Session, account: Account, today: date | None = None) -> Bill | None:
    """The last bill (on or before today) that had something owed, if it is the current one."""
    today = today or date.today()
    result = replay(db, account, today)
    if not result.bills:
        return None
    last = result.bills[-1]
    return last if last.next_bill > today else None


def status(db: Session, account: Account, balance_paise: int, today: date | None = None) -> tuple[date | None, bool, Bill | None]:
    """(due date to show, overdue?, the current bill) for a card with a bill day and due day.
    Overdue: the due date passed and the bill is not fully paid (until the next bill)."""
    today = today or date.today()
    bill = latest_bill(db, account, today)
    if bill is None or bill.paid >= bill.amount:
        return _next_day_of_month(today - timedelta(days=1), account.due_day), False, bill
    if today > bill.due_date:
        return bill.due_date, True, bill
    return bill.due_date, False, bill


# --- writing the charge rows ------------------------------------------------------------


def _shape(account: Account, auto: AutoEntry) -> tuple[tuple[str, ...], str]:
    if auto == AutoEntry.LATE_FEE:
        return ("bank_charges", "other_expenses"), f"Late fee: {account.name}"
    return ("interest_paid", "bank_charges", "other_expenses"), f"Card interest: {account.name}"


def sync(db: Session, account: Account, end: date | None = None) -> None:
    """Make the card's interest / late fee rows match the replay (nothing is committed)."""
    from .loans import _category

    if account.is_loan:
        return  # a loan's rows are app/loans.py's
    postings = replay(db, account, end).postings if charges_on(account) else []
    saved = db.scalars(
        select(Transaction).where(Transaction.account_id == account.id, Transaction.auto.is_not(None))
        .order_by(Transaction.date, Transaction.id)
    ).all()
    categories: dict[AutoEntry, int] = {}
    for i, p in enumerate(postings):
        keys, note = _shape(account, p.auto)
        if p.auto not in categories:
            categories[p.auto] = _category(db, EntryKind.EXPENSE, keys).id
        row = saved[i] if i < len(saved) else None
        if row is None:
            row = Transaction(source=EntrySource.FORM, account_id=account.id)
            db.add(row)
        row.type, row.auto, row.amount_paise, row.date = EntryKind.EXPENSE, p.auto, p.amount, p.day
        row.category_id, row.note = categories[p.auto], note[:200]
    for row in saved[len(postings):]:
        db.delete(row)
    db.flush()


def sync_touching(db: Session, *account_ids: int | None) -> None:
    for account_id in {a for a in account_ids if a is not None}:
        account = db.get(Account, account_id)
        if account is not None and account.type == AccountType.CREDIT_CARD:
            sync(db, account)


def sync_all(db: Session) -> int:
    """Bring every card in the session's book up to today, one commit per card."""
    count = 0
    for account in db.scalars(select(Account).where(Account.type == AccountType.CREDIT_CARD)).all():
        sync(db, account)
        db.commit()
        count += 1
    return count
