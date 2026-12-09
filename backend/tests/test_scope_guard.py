"""The safety net in db.py: book data is never read or written outside one book."""

import pytest
from sqlalchemy import func, select

from app import db as database
from app.db import ScopeError
from app.models import Account, Category, Transaction


def test_book_data_needs_a_book(client):
    with database.SessionLocal() as session:
        with pytest.raises(ScopeError):
            session.scalars(select(Account)).all()
        with pytest.raises(ScopeError):
            session.get(Transaction, 1)
        session.add(Category(kind="EXPENSE", name="Loose"))
        with pytest.raises(ScopeError):
            session.flush()


def test_a_query_the_filter_cannot_reach_is_refused(book_session):
    with pytest.raises(ScopeError):
        book_session.scalar(select(func.count()).where(Transaction.amount_paise > 0))
    # the same count written through the model is filtered and allowed
    assert book_session.scalar(select(func.count(Transaction.id)).where(Transaction.amount_paise > 0)) > 0


def test_rows_of_another_book_are_invisible_even_by_id(client, other):
    with database.use_book(database.SessionLocal(), other.book_id, other.user_id) as theirs:
        assert theirs.get(Transaction, 1) is None
        assert theirs.get(Account, 2) is None
        assert [a.name for a in theirs.scalars(select(Account))] == ["Cash"]
    with database.use_book(database.SessionLocal(), client.book_id, client.user_id) as mine:
        assert mine.get(Transaction, 1) is not None


def test_a_session_stays_in_one_book(client, other):
    with database.use_book(database.SessionLocal(), client.book_id) as session:
        with pytest.raises(ScopeError):
            database.use_book(session, other.book_id)
        account = session.scalars(select(Account)).first()
        account.book_id = other.book_id  # a row cannot be moved to another book
        with pytest.raises(ScopeError):
            session.flush()
