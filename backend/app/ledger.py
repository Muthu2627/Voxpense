"""Ledger maths. The code calculates, the AI never does.

Everything here is a plain SQL aggregate over the transactions table, so a
spoken answer and the Home screen always agree with the saved entries.
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from .errors import ApiError
from .models import Account, AccountType, EntryKind, Transaction, Transfer
from .schemas import AccountOut, rupees

# +amount for income, -amount for expense: the signed movement of one entry.
SIGNED_AMOUNT = case(
    (Transaction.type == EntryKind.INCOME, Transaction.amount_paise),
    else_=-Transaction.amount_paise,
)


def balances_paise(db: Session) -> dict[int, int]:
    """Balance today for every account, in paise:

        opening + income - expense + transfers in - transfers out

    A loan account is no different: money lent / borrowed and paid back are transfers,
    and its interest is income or expense on it (app/loans.py writes those rows).
    """
    movement: dict[int, int] = {}

    def add(rows, sign=1) -> None:
        for account_id, total in rows:
            movement[account_id] = movement.get(account_id, 0) + sign * int(total or 0)

    add(db.execute(select(Transaction.account_id, func.sum(SIGNED_AMOUNT)).group_by(Transaction.account_id)).all())
    add(db.execute(select(Transfer.to_account_id, func.sum(Transfer.amount_paise)).group_by(Transfer.to_account_id)).all())
    add(
        db.execute(select(Transfer.from_account_id, func.sum(Transfer.amount_paise)).group_by(Transfer.from_account_id)).all(),
        -1,
    )
    accounts = db.scalars(select(Account)).all()
    return {a.id: a.opening_paise + movement.get(a.id, 0) for a in accounts}


def check_changes(
    db: Session,
    changes: list[tuple[int, int]],
    undo: list[tuple[int, int]] | tuple = (),
    field: str = "amount",
) -> None:
    """Refuse money movements that break an account's balance. Used by transfers and loans.

    `changes`: (account_id, signed paise) about to be saved. `undo`: the movements of the
    saved row being edited, which stop counting. Same rules as balance_problem: a normal
    account may not go below zero, a credit card may not be paid more than is due.
    """
    saved = balances_paise(db)
    net: dict[int, int] = {}
    for account_id, delta in changes:
        net[account_id] = net.get(account_id, 0) + delta
    before = dict(saved)
    for account_id, delta in undo:
        if account_id in before:
            before[account_id] -= delta
    for account_id, delta in net.items():
        account = db.get(Account, account_id)
        if account is None or account.is_loan:
            continue  # a loan is checked by replaying it, date by date (app/loans.py)
        after = before[account_id] + delta
        # only refuse when this makes it worse than what is saved now
        if not account.is_owed and after < 0 and after < saved[account_id]:
            have = before[account_id]
            raise ApiError(
                422,
                f"{account.name} has only ₹{rupees(max(have, 0)):,.0f}. This would take it below zero; "
                "choose another account or change the amount.",
                "not_enough_balance", field=field, balance=rupees(have), account_id=account.id,
            )
        if account.is_owed and after > 0 and after > saved[account_id]:
            have = before[account_id]
            raise ApiError(
                422,
                f"Only ₹{rupees(-min(have, 0)):,.0f} is due on {account.name}. This would take it above zero; "
                "change the amount or the account.",
                "more_than_due", field=field, balance=rupees(have), account_id=account.id,
            )


def balance_problem(
    db: Session,
    account_id: int,
    kind: EntryKind,
    amount_paise: int,
    replacing: Transaction | None = None,
    also: list[tuple[int, EntryKind, int]] | None = None,
) -> tuple[str, int] | None:
    """Would this entry break the account's balance? None when it is fine, else (code, balance now).

    - Cash, bank, UPI, debit card, investment, other: an expense may not take the balance below zero
      ("not_enough_balance").
    - Credit card, loan (money owed, balance at or below zero): income may not take it above zero,
      i.e. paying more than is due ("more_than_due").

    `replacing`: the saved entry being edited (its old effect is taken out first).
    `also`: other entries saved together with this one, as (account_id, kind, paise), checked in order.
    """
    account = db.get(Account, account_id)
    if account is None:
        return None
    balance = balances_paise(db).get(account_id, account.opening_paise)
    if replacing is not None and replacing.account_id == account_id:
        balance -= replacing.amount_paise if replacing.type == EntryKind.INCOME else -replacing.amount_paise
    for other_id, other_kind, other_paise in also or []:
        if other_id == account_id:
            balance += other_paise if other_kind == EntryKind.INCOME else -other_paise
    after = balance + amount_paise if kind == EntryKind.INCOME else balance - amount_paise
    if not account.is_owed and kind == EntryKind.EXPENSE and after < 0:
        return "not_enough_balance", balance
    if account.is_owed and kind == EntryKind.INCOME and after > 0:
        return "more_than_due", balance
    return None


def card_due(account: Account, balance_paise: int, today: date | None = None) -> tuple[date | None, bool]:
    """(due date to show, overdue?) for a credit card with a due day.

    The card's bill comes on `bill_day` and is to be paid by `due_day`. From the day
    after the due day until the next bill (ten days when no bill day is set), money
    still owed on the card is overdue, and the date shown is the
    one that passed. Otherwise the date is the next due day. A day past the month's end
    (31 in a 30-day month) means the last day.
    """
    if account.type != AccountType.CREDIT_CARD or not account.due_day:
        return None, False
    today = today or date.today()

    def on(year: int, month: int, day: int) -> date:
        return date(year, month, min(day, calendar.monthrange(year, month)[1]))

    def shift(d: date, months: int) -> tuple[int, int]:
        m = d.year * 12 + d.month - 1 + months
        return m // 12, m % 12 + 1

    this = on(today.year, today.month, account.due_day)
    if this >= today:
        last, upcoming = on(*shift(today, -1), account.due_day), this
    else:
        last, upcoming = this, on(*shift(today, 1), account.due_day)
    if account.bill_day:
        next_bill = on(last.year, last.month, account.bill_day)
        if next_bill <= last:
            next_bill = on(*shift(last, 1), account.bill_day)
    else:
        next_bill = last + timedelta(days=11)
    if balance_paise < 0 and last < today < next_bill:
        return last, True
    return upcoming, False


def card_state(db: Session | None, account: Account, balance_paise: int):
    """(due date to show, overdue?, current bill or None) for any account. A card with a
    bill day and a due day goes by its bills (app/cards.py); otherwise by card_due."""
    from . import cards

    if db is not None and cards.has_bills(account):
        return cards.status(db, account, balance_paise)
    due_date, overdue = card_due(account, balance_paise)
    return due_date, overdue, None


def account_out(account: Account, balance_paise: int, db: Session | None = None) -> AccountOut:
    """Build the API shape for one account, converting paise to rupees."""
    from .schemas import CardBillOut

    due_date, overdue, bill = card_state(db, account, balance_paise)
    is_card = account.type == AccountType.CREDIT_CARD
    return AccountOut(
        id=account.id,
        name=account.name,
        type=account.type,
        opening=rupees(account.opening_paise),
        balance=rupees(balance_paise),
        is_owed=account.is_owed,
        is_default=account.is_default,
        bill_day=account.bill_day,
        due_day=account.due_day,
        due_date=due_date,
        overdue=overdue,
        card_rate=account.rate_bp / 100 if is_card else 0,
        late_fee=rupees(account.late_fee_paise or 0) if is_card else 0,
        charges_from=account.charges_from if is_card else None,
        bill=CardBillOut(date=bill.date, due_date=bill.due_date, next_bill=bill.next_bill, amount=rupees(bill.amount),
                         min_due=rupees(bill.min_due), paid=rupees(min(bill.paid, bill.amount)),
                         unpaid=rupees(bill.unpaid)) if bill else None,
        keywords=list(account.keywords or []),
        loan_direction=(account.loan_direction.value if account.loan_direction else "BORROWED") if account.is_loan else None,
        closed=account.is_closed,
        closed_on=account.closed_on,
    )


def accounts_with_balances(db: Session) -> list[AccountOut]:
    bal = balances_paise(db)
    accounts = db.scalars(select(Account).order_by(Account.id)).all()
    return [account_out(a, bal[a.id], db) for a in accounts]


# --- periods -----------------------------------------------------------------


PERIODS = ("today", "yesterday", "week", "prevWeek", "month", "lastMonth", "all", "custom")


def resolve_period(
    period: str | None,
    from_date: date | None = None,
    to_date: date | None = None,
    today: date | None = None,
) -> tuple[date | None, date | None]:
    """Turn a period name into (start, end) dates, both inclusive.

    Mirrors range() in the prototype. Weeks start on Monday. "all" returns
    (None, None) meaning no bounds. If from/to are given, the period is custom.

        resolve_period("week", today=2026-11-28)      -> (2026-11-23, 2026-11-28)
        resolve_period("lastMonth", today=2026-11-28) -> (2026-10-01, 2026-10-31)
        resolve_period("custom", 2026-11-10, 2026-11-05) -> (2026-11-05, 2026-11-10)  # swapped
    """
    today = today or date.today()
    if from_date or to_date:
        period = "custom"
    period = period or "month"

    if period == "today":
        return today, today
    if period == "yesterday":
        y = today - timedelta(days=1)
        return y, y
    if period == "week":
        return today - timedelta(days=today.weekday()), today
    if period == "prevWeek":
        monday = today - timedelta(days=today.weekday())
        return monday - timedelta(days=7), monday - timedelta(days=1)
    if period == "month":
        return today.replace(day=1), today
    if period == "lastMonth":
        first_this = today.replace(day=1)
        last_prev = first_this - timedelta(days=1)
        return last_prev.replace(day=1), last_prev
    if period == "all":
        return None, None
    if period == "custom":
        start = from_date or today.replace(day=1)
        end = to_date or today
        return (start, end) if start <= end else (end, start)
    raise ValueError(f"Unknown period '{period}'. Use one of: {', '.join(PERIODS)}")


# --- totals and groupings ----------------------------------------------------

from sqlalchemy import ColumnElement  # noqa: E402

from .models import Category  # noqa: E402

DEFAULT_USUAL_PAISE = 500_00  # when a category has no entries yet (same as the prototype)


def _conditions(
    start: date | None,
    end: date | None,
    account_id: int | None = None,
    category_id: int | None = None,
    kind: EntryKind | None = None,
) -> list[ColumnElement[bool]]:
    """The WHERE clauses shared by every ledger query. Absent filters add nothing."""
    conds: list[ColumnElement[bool]] = []
    if start is not None:
        conds.append(Transaction.date >= start)
    if end is not None:
        conds.append(Transaction.date <= end)
    if account_id is not None:
        conds.append(Transaction.account_id == account_id)
    if category_id is not None:
        conds.append(Transaction.category_id == category_id)
    if kind is not None:
        conds.append(Transaction.type == kind)
    return conds


def totals_paise(
    db: Session,
    start: date | None,
    end: date | None,
    account_id: int | None = None,
    category_id: int | None = None,
    kind: EntryKind | None = None,
) -> tuple[int, int, int]:
    """(income, expense, count) over the matching entries, in paise.

    One aggregate query:  SUM(CASE WHEN type='INCOME' THEN amount ELSE 0 END), SUM(... EXPENSE ...), COUNT(*)
    """
    income_sum = func.coalesce(func.sum(case((Transaction.type == EntryKind.INCOME, Transaction.amount_paise), else_=0)), 0)
    expense_sum = func.coalesce(func.sum(case((Transaction.type == EntryKind.EXPENSE, Transaction.amount_paise), else_=0)), 0)
    income, expense, count = db.execute(
        select(income_sum, expense_sum, func.count(Transaction.id)).where(*_conditions(start, end, account_id, category_id, kind))
    ).one()
    return int(income), int(expense), int(count)


def spend_by(db: Session, group: ColumnElement[int], start: date | None, end: date | None,
             kind: EntryKind = EntryKind.EXPENSE) -> list[tuple[int, int]]:
    """Expense (or, with kind=INCOME, income) total per group (Transaction.category_id or
    Transaction.account_id), biggest first.

    Only groups with entries are returned, so the Home tables never show ₹0 rows.
    """
    rows = db.execute(
        select(group, func.sum(Transaction.amount_paise))
        .where(*_conditions(start, end, kind=kind))
        .group_by(group)
        .order_by(func.sum(Transaction.amount_paise).desc())
    ).all()
    return [(int(g), int(total)) for g, total in rows]


def with_shares(rows: list[tuple[int, int]]) -> list[tuple[int, int, float]]:
    """Add each row's share of the total as a percentage with one decimal: (id, paise, share)."""
    total = sum(p for _, p in rows)
    if total == 0:
        return [(g, p, 0.0) for g, p in rows]
    return [(g, p, round(p * 100 / total, 1)) for g, p in rows]


def median_amount_paise(db: Session, category_id: int) -> int:
    """The "usual" amount for a category: the median of its entries.

    Used by the voice route for the misheard-number check: an amount more than
    10x the usual gets an extra "Is that right?". Milk entries of ₹30 -> 3000.
    Returns DEFAULT_USUAL_PAISE when the category has no entries.
    """
    amounts = db.scalars(
        select(Transaction.amount_paise).where(Transaction.category_id == category_id).order_by(Transaction.amount_paise)
    ).all()
    if not amounts:
        return DEFAULT_USUAL_PAISE
    return int(amounts[len(amounts) // 2])  # upper median for even counts, same as the prototype


def recent(db: Session, limit: int = 8) -> list[Transaction]:
    """Newest entries first: by date, then by id (two entries on one day keep insertion order)."""
    return list(db.scalars(select(Transaction).order_by(Transaction.date.desc(), Transaction.id.desc()).limit(limit)).all())


def category_kind(db: Session, category_id: int) -> EntryKind | None:
    cat = db.get(Category, category_id)
    return cat.kind if cat else None
