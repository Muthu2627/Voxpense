"""Startup guarantee: the book is never empty, and never pre-filled with sample entries."""

from sqlalchemy.orm import Session

from app.db import Base, make_engine
from app.models import Account, Category, Transaction
from app.seed import ensure_baseline, seed


def _empty_db():
    engine = make_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return Session(engine)


def test_empty_database_gets_default_cash_account_and_categories():
    with _empty_db() as db:
        assert ensure_baseline(db) is True
        accounts = db.query(Account).all()
        assert [(a.name, a.type.value, a.is_default, a.opening_paise) for a in accounts] == [("Cash", "CASH", True, 0)]
        assert db.query(Category).count() == 30
        assert db.query(Transaction).count() == 0


def test_baseline_is_idempotent_and_leaves_seeded_book_alone():
    with _empty_db() as db:
        seed(db)
        db.commit()
        before = sorted(a.name for a in db.query(Account))
        assert ensure_baseline(db) is False
        assert sorted(a.name for a in db.query(Account)) == before == ["Canara Bank", "Cash", "HDFC Card"]
        assert ensure_baseline(db) is False  # second call still does nothing


def test_app_startup_loads_baseline_only(monkeypatch):
    """A brand-new database gets Cash + categories at startup and nothing else."""
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker

    from app import db as database
    from app.main import app

    engine = make_engine("sqlite:///:memory:")
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=engine, autoflush=False, expire_on_commit=False))
    with TestClient(app) as c:
        meta = c.get("/api/meta").json()
        assert [(a["name"], a["is_default"], a["balance"]) for a in meta["accounts"]] == [("Cash", True, 0)]
        assert len(meta["categories"]) == 30
        assert c.get("/api/transactions", params={"period": "all"}).json()["count"] == 0
        # Sample data arrives only through the reset endpoint.
        assert c.post("/api/admin/reset").json()["accounts"] == 3
        assert c.get("/api/transactions", params={"period": "all"}).json()["count"] > 0
