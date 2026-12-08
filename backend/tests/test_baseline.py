"""A new book is never empty, and never pre-filled with sample entries."""

from sqlalchemy.orm import Session

from app.db import Base, make_engine, use_book
from app.models import Account, Book, Category, Transaction, User
from app.seed import ensure_baseline, seed


def _empty_book():
    """A session pointed at a brand-new book with nothing in it."""
    engine = make_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as plain:
        user = User(email="a@example.com", name="A")
        plain.add(user)
        plain.flush()
        book = Book(name="Home", owner_id=user.id)
        plain.add(book)
        plain.commit()
        ids = (book.id, user.id)
    return use_book(Session(engine), *ids)


def test_new_book_gets_default_cash_account_and_categories():
    with _empty_book() as db:
        assert ensure_baseline(db) is True
        accounts = db.query(Account).all()
        assert [(a.name, a.type.value, a.is_default, a.opening_paise) for a in accounts] == [("Cash", "CASH", True, 0)]
        assert len(db.query(Category).all()) == 30
        assert db.query(Transaction).all() == []


def test_baseline_is_idempotent_and_leaves_seeded_book_alone():
    with _empty_book() as db:
        seed(db)
        db.commit()
        before = sorted(a.name for a in db.query(Account))
        assert ensure_baseline(db) is False
        assert sorted(a.name for a in db.query(Account)) == before == ["Canara Bank", "Cash", "HDFC Card"]
        assert ensure_baseline(db) is False  # second call still does nothing


def test_signing_up_gives_a_book_with_the_baseline_only(monkeypatch):
    """A brand-new person's first book has Cash + categories and nothing else."""
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker

    from app import db as database
    from app.main import app
    from tests.conftest import sign_in

    engine = make_engine("sqlite:///:memory:")
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=engine, autoflush=False, expire_on_commit=False))
    with TestClient(app) as c:
        assert c.get("/api/meta").status_code == 401  # nothing is visible before signing in
        me = sign_in(c, "new@example.com", "Selvi")
        assert [(b["name"], b["role"]) for b in me["books"]] == [("Selvi's book", "OWNER")]
        meta = c.get("/api/meta").json()
        assert [(a["name"], a["is_default"], a["balance"]) for a in meta["accounts"]] == [("Cash", True, 0)]
        assert len(meta["categories"]) == 30
        assert c.get("/api/transactions", params={"period": "all"}).json()["count"] == 0
        # Sample data arrives only through the reset endpoint.
        assert c.post("/api/admin/reset").json()["accounts"] == 3
        assert c.get("/api/transactions", params={"period": "all"}).json()["count"] > 0
