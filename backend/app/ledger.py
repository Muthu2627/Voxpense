"""Ledger maths. The code calculates, the AI never does.

Everything here is a plain SQL aggregate over the transactions table, so a
spoken answer and the Home screen always agree with the saved entries.
"""

from __future__ import annotations

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from .models import Account, EntryKind, Transaction
from .schemas import AccountOut, rupees

# +amount for income, -amount for expense: the signed movement of one entry.
SIGNED_AMOUNT = case(
    (Transaction.type == EntryKind.INCOME, Transaction.amount_paise),
    else_=-Transaction.amount_paise,
)


def balances_paise(db: Session) -> dict[int, int]:
    """Balance today for every account: opening + income - expense, in paise."""
    movement = dict(
        db.execute(
            select(Transaction.account_id, func.coalesce(func.sum(SIGNED_AMOUNT), 0)).group_by(
                Transaction.account_id
            )
        ).all()
    )
    accounts = db.scalars(select(Account)).all()
    return {a.id: a.opening_paise + movement.get(a.id, 0) for a in accounts}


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


def account_out(account: Account, balance_paise: int) -> AccountOut:
    """Build the API shape for one account, converting paise to rupees."""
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
        autopay=account.autopay,
        keywords=list(account.keywords or []),
    )


def accounts_with_balances(db: Session) -> list[AccountOut]:
    bal = balances_paise(db)
    accounts = db.scalars(select(Account).order_by(Account.id)).all()
    return [account_out(a, bal[a.id]) for a in accounts]


# --- periods -----------------------------------------------------------------

from datetime import date, timedelta  # noqa: E402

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
