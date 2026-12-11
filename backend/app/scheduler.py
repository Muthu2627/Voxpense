"""The daily loan job: add the interest that fell due, in every book.

It runs once when the server starts (so days the server was asleep are caught up)
and then a little after every midnight. Loan interest rows are worked out by
replaying each loan (app/loans.py), so running it twice adds nothing twice.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from sqlalchemy import select

from . import cards
from . import db as database
from . import loans as loan_engine
from .models import Account, AccountType, Book

log = logging.getLogger("voxpense.scheduler")


def run_once() -> int:
    """Bring every loan in every book up to today. Returns how many loans were looked at."""
    with database.SessionLocal() as plain:
        book_ids = [
            b for b in plain.scalars(select(Book.id)).all()
        ]
    seen = 0
    for book_id in book_ids:
        db = database.SessionLocal()
        try:
            database.use_book(db, book_id)
            if db.scalar(select(Account.id).where(Account.type == AccountType.LOAN).limit(1)) is not None:
                seen += loan_engine.sync_all(db)
            if db.scalar(select(Account.id).where(Account.type == AccountType.CREDIT_CARD, Account.charges_from.is_not(None)).limit(1)) is not None:
                seen += cards.sync_all(db)
        except Exception:  # noqa: BLE001 - one bad book must not stop the others
            log.exception("loan interest job failed for book %s", book_id)
            db.rollback()
        finally:
            db.close()
    return seen


def _seconds_to_next_run(now: datetime | None = None) -> float:
    now = now or datetime.now()
    nxt = (now + timedelta(days=1)).replace(hour=0, minute=5, second=0, microsecond=0)
    return max((nxt - now).total_seconds(), 60)


async def daily_interest() -> None:
    while True:
        try:
            count = await asyncio.to_thread(run_once)
            log.info("loan interest brought up to date for %s loans", count)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.exception("loan interest job failed")
        await asyncio.sleep(_seconds_to_next_run())
