"""System categories carry a stable key; older databases get it on startup."""

from sqlalchemy import create_engine, text

from app import db as database
from app.i18n import CATEGORY_NAMES, category_label, key_for
from app.models import Category
from app.seed import CATEGORIES, ensure_baseline


def test_meta_returns_keys_for_system_categories(client):
    cats = client.get("/api/meta").json()["categories"]
    assert len(cats) == 30 and all(c["key"] for c in cats)
    food = next(c for c in cats if c["name"] == "Food & dining")
    assert food["key"] == "food_dining"


def test_every_system_category_has_a_tamil_name():
    keys = {row["key"] for row in CATEGORIES.values()}
    assert keys == set(CATEGORY_NAMES["ta"])
    assert key_for("Vegetables & fruits") == "vegetables_fruits"


def test_label_rules():
    class C:
        def __init__(self, name, key=None):
            self.name, self.key = name, key

    assert category_label(C("Food & dining", "food_dining"), "ta") == "உணவு"
    assert category_label(C("Food & dining", "food_dining"), "en") == "Food & dining"
    assert category_label(C("Kids tuition"), "ta") == "Kids tuition"  # the user's own: as typed
    assert category_label(C("Food & dining", "food_dining"), "hi") == "Food & dining"  # no Hindi yet


def test_database_from_before_books_is_started_clean(tmp_path, monkeypatch):
    """Tables from before logins have no `book_id`. Their data is not carried over:
    they are dropped and created again, empty, with the per-book columns."""
    from sqlalchemy import inspect

    url = f"sqlite:///{tmp_path / 'old.db'}"
    old = create_engine(url)
    with old.begin() as conn:
        conn.execute(text("CREATE TABLE accounts (id INTEGER PRIMARY KEY, name VARCHAR(60) NOT NULL)"))
        conn.execute(text("CREATE TABLE categories (id INTEGER PRIMARY KEY, kind VARCHAR(20) NOT NULL, "
                          "name VARCHAR(60) NOT NULL, color VARCHAR(20) NOT NULL, keywords JSON NOT NULL, "
                          "sort_order INTEGER NOT NULL)"))
        conn.execute(text("INSERT INTO accounts VALUES (1, 'Cash')"))
        conn.execute(text("INSERT INTO categories VALUES (1, 'EXPENSE', 'Food & dining', '--c2', '[]', 0)"))
    old.dispose()

    engine = database.make_engine(url)
    monkeypatch.setattr(database, "engine", engine)
    database.create_tables()
    inspector = inspect(engine)
    for table in ("accounts", "categories", "transactions", "ai_requests"):
        assert "book_id" in {c["name"] for c in inspector.get_columns(table)}
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM accounts")).scalar() == 0
        assert conn.execute(text("SELECT count(*) FROM categories")).scalar() == 0
    assert {"users", "books", "book_members", "sessions", "otp_codes", "invites"} <= set(inspector.get_table_names())


def test_indexes_are_created_on_an_upgraded_database(monkeypatch):
    """A database that already had its tables (so create_all skips them) still gets
    the indexes declared in models.py, e.g. the unique index on a book's category keys."""
    from sqlalchemy import inspect

    from app.db import Base, make_engine

    engine = make_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(text("DROP INDEX ux_categories_book_key"))
    assert "ux_categories_book_key" not in {i["name"] for i in inspect(engine).get_indexes("categories")}

    monkeypatch.setattr(database, "engine", engine)
    database.create_tables()
    names = {i["name"]: i for i in inspect(engine).get_indexes("categories")}
    assert "ux_categories_book_key" in names and names["ux_categories_book_key"]["unique"]
    assert names["ux_categories_book_key"]["column_names"] == ["book_id", "key"]
