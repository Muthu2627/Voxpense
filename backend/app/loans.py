"""Loans with people: what is owed today, and how a repayment is used.

Simple interest only. It runs on the loan amount still owed, from one event to the
next (the start, each repayment, today). Interest that is not paid yet is carried
forward, but it never earns interest itself.

Time is counted the way such loans are spoken of:
    per month:  whole calendar months, plus leftover days / 30
    per year:   days / 365

    ₹50,000 at 2% a month, 1 June -> 1 December = 6 months = ₹6,000 interest.

A repayment pays the interest due first; the rest reduces the loan amount. The split
is fixed when the repayment is saved (LoanRepayment.interest_paise / principal_paise),
so later changes never rewrite history.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date
from fractions import Fraction

from sqlalchemy import select
from sqlalchemy.orm import Session

from .errors import ApiError
from .models import Loan, LoanDirection, LoanRepayment, RatePeriod
from .schemas import LoanTotals, rupees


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


@dataclass
class LoanState:
    principal_left: int  # paise
    interest_due: int  # interest so far, not paid yet
    interest_total: int  # all interest so far
    repaid: int
    overdue: bool
    days_overdue: int

    @property
    def total_due(self) -> int:
        return self.principal_left + self.interest_due


def state(loan: Loan, on: date | None = None, repayments: list[LoanRepayment] | None = None) -> LoanState:
    """Where the loan stands on a date (today by default), from its saved repayments."""
    on = on or date.today()
    rows = loan.repayments if repayments is None else repayments
    rate = Fraction(loan.rate_bp, 10_000)
    left = loan.principal_paise
    accrued = Fraction(0)
    paid_interest = 0
    repaid = 0
    at = loan.start_date
    for r in rows:
        if r.date > on:
            break
        accrued += left * rate * _periods(loan.rate_period, at, r.date)
        at = max(at, r.date)
        left -= r.principal_paise
        paid_interest += r.interest_paise
        repaid += r.amount_paise
    accrued += left * rate * _periods(loan.rate_period, at, on)
    total = _round(accrued)
    due = max(0, total - paid_interest)
    owing = left + due > 0
    late = loan.due_date is not None and on > loan.due_date and owing
    return LoanState(
        principal_left=left,
        interest_due=due,
        interest_total=max(total, paid_interest),
        repaid=repaid,
        overdue=late,
        days_overdue=(on - loan.due_date).days if late else 0,
    )


def split(loan: Loan, amount_paise: int, on: date, repayments: list[LoanRepayment] | None = None) -> tuple[int, int, LoanState]:
    """(interest part, loan part, state before) of a repayment made on `on`.

    Interest first, then the loan amount. More than is owed is refused.
    """
    before = state(loan, on, repayments)
    if amount_paise > before.total_due:
        who = "They owe" if loan.direction == LoanDirection.LENT else "You owe"
        raise ApiError(
            422,
            f"{who} only ₹{rupees(before.total_due):,.2f} on that date. Enter that amount or less.",
            "more_than_outstanding",
            field="amount",
            total_due=rupees(before.total_due),
        )
    interest = min(amount_paise, before.interest_due)
    return interest, amount_paise - interest, before


def totals(db: Session) -> LoanTotals:
    """What is still to come back and to give back, across the open loans."""
    lent = borrowed = late = count = 0
    for loan in db.scalars(select(Loan).where(Loan.closed_at.is_(None))).all():
        now = state(loan)
        count += 1
        late += int(now.overdue)
        if loan.direction == LoanDirection.LENT:
            lent += now.total_due
        else:
            borrowed += now.total_due
    return LoanTotals(lent=rupees(lent), borrowed=rupees(borrowed), overdue_count=late, open_count=count)
