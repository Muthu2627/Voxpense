"""Database connection: one SQLAlchemy engine and a session per request.

How a request gets a database session:
    1. A route declares `db: Session = Depends(get_db)`.
    2. FastAPI calls get_db(), which opens a session and hands it to the route.
    3. When the route returns, the `finally` block closes the session.

Keeping each book's data apart:
    Accounts, categories, transactions and voice requests carry a `book_id`
    (the BookScoped mixin). A session that works with them must say which book
    it is for: `session.info["book_id"]` (set by deps.book_ctx for a request).
    Two listeners on every Session then do the rest, so no query has to
    remember the filter:
      - every ORM SELECT / UPDATE / DELETE gets `WHERE book_id = <that book>`,
        including db.get(), lazy loads, joins and aggregates;
      - every new row is stamped with the book (and who added it).
    A statement that touches book data without a book, or that the filter
    does not reach, is refused rather than run across all books.

SQLite notes:
    - check_same_thread=False lets FastAPI's thread pool share the connection.
    - PRAGMA foreign_keys=ON makes SQLite enforce the FOREIGN KEY constraints
      declared in models.py (it ignores them by default).
"""

from pathlib import Path
from typing import Iterator

from sqlalchemy import ForeignKey, create_engine, event
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker, with_loader_criteria
from sqlalchemy.sql.util import find_tables

from .config import settings


class Base(DeclarativeBase):
    """Every table model inherits from this; it collects the table metadata."""


class BookScoped:
    """Mixin for tables whose rows belong to one book."""

    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), nullable=False, index=True)


class ScopeError(RuntimeError):
    """Book data was about to be read or written outside one book. A bug, never a user error."""


_scoped_tables: set | None = None


def _book_tables() -> set:
    global _scoped_tables
    if _scoped_tables is None:
        _scoped_tables = {m.local_table for m in Base.registry.mappers if issubclass(m.class_, BookScoped)}
    return _scoped_tables


@event.listens_for(Session, "do_orm_execute")
def _only_this_book(state) -> None:
    """Limit every ORM statement to the session's book (see the module docstring)."""
    if not (state.is_select or state.is_update or state.is_delete):
        return
    book_id = state.session.info.get("book_id")
    used = {
        getattr(t, "element", t)
        for t in find_tables(
            state.statement, include_joins=True, include_selects=True, include_aliases=True, check_columns=True
        )
    } & _book_tables()
    if book_id is None:
        if used:
            raise ScopeError(f"Query on {sorted(t.name for t in used)} without a book.")
        return
    # `book_id` is a closure variable, so the cached statement takes the value per call.
    state.statement = state.statement.options(
        with_loader_criteria(BookScoped, lambda cls: cls.book_id == book_id, include_aliases=True)
    )
    if state.execution_options.get("book_checked"):
        return
    missed = used - {m.local_table for m in state.all_mappers}
    if missed:
        # e.g. select(func.count()).where(Transaction.x ...): no entity, so no filter.
        raise ScopeError(f"Query on {sorted(t.name for t in missed)} is not limited to the book; select the model.")


@event.listens_for(Session, "before_flush")
def _stamp_book(session, _context, _instances) -> None:
    """New book rows get the session's book, and who added them; nothing moves between books."""
    book_id = session.info.get("book_id")
    user_id = session.info.get("user_id")
    for obj in session.new:
        if not isinstance(obj, BookScoped):
            continue
        if book_id is None:
            raise ScopeError(f"{type(obj).__name__} saved without a book.")
        if obj.book_id is None:
            obj.book_id = book_id
        elif obj.book_id != book_id:
            raise ScopeError(f"{type(obj).__name__} belongs to another book.")
        if hasattr(obj, "created_by") and obj.created_by is None:
            obj.created_by = user_id
        if hasattr(obj, "user_id") and obj.user_id is None:
            obj.user_id = user_id
    for obj in session.dirty:
        if isinstance(obj, BookScoped) and obj.book_id != book_id:
            raise ScopeError(f"{type(obj).__name__} belongs to another book.")


def use_book(db: Session, book_id: int, user_id: int | None = None) -> Session:
    """Point a session at one book. A session works in one book for its whole life:
    rows it already loaded would otherwise skip the filter."""
    current = db.info.get("book_id")
    if current is not None and current != book_id:
        raise ScopeError("A session cannot change books.")
    db.info["book_id"] = book_id
    db.info["user_id"] = user_id
    return db


def make_engine(url: str):
    connect_args = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
        # Make sure the folder for the .db file exists (e.g. backend/data/).
        path = url.removeprefix("sqlite:///")
        if path and path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)

    engine_kwargs = {}
    if url.endswith(":memory:"):
        # Tests: one shared in-memory database for every connection.
        engine_kwargs["poolclass"] = StaticPool
    eng = create_engine(url, connect_args=connect_args, **engine_kwargs)

    if url.startswith("sqlite"):

        @event.listens_for(eng, "connect")
        def _enable_foreign_keys(dbapi_connection, _record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return eng


engine = make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed afterwards."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def create_tables() -> None:
    """Create every table declared in models.py that does not exist yet."""
    from . import models  # noqa: F401  (import registers the models on Base)

    _drop_tables_from_before_phones()
    _drop_tables_from_before_books()
    _add_missing_columns()
    _relax_phone_columns()
    Base.metadata.create_all(bind=engine)
    _add_missing_indexes()
    _convert_old_loans()
    _add_new_categories()
    _refile_loan_rows()
    _clear_autopay()


def _relax_phone_columns(eng=None) -> None:
    """For two days (11-13 Dec 2026) the mobile number was the only way in, so `phone`
    was NOT NULL on users, otp_codes and invites. Now a row may have an email instead.
    SQLite cannot drop NOT NULL in place, so each such table is rebuilt the way SQLite's
    manual says: make the new table, copy the rows, drop the old one, rename. Rows and
    ids are kept; indexes come back from _add_missing_indexes()."""
    from sqlalchemy import MetaData, inspect, text

    eng = eng or engine
    inspector = inspect(eng)
    present = set(inspector.get_table_names())
    for name in ("users", "otp_codes", "invites"):
        if name not in present:
            continue
        columns = {c["name"]: c for c in inspector.get_columns(name)}
        if "phone" not in columns or columns["phone"]["nullable"]:
            continue
        table = Base.metadata.tables[name]
        fresh = table.to_metadata(MetaData(), name=f"{name}__new")
        fresh.indexes.clear()  # the old table's indexes still hold these names
        shared = ", ".join(c for c in table.columns.keys() if c in columns)
        with eng.begin() as conn:
            if eng.url.get_backend_name() == "sqlite":
                conn.execute(text("PRAGMA foreign_keys=OFF"))
            fresh.create(conn)
            conn.execute(text(f"INSERT INTO {fresh.name} ({shared}) SELECT {shared} FROM {name}"))
            conn.execute(text(f"DROP TABLE {name}"))
            conn.execute(text(f"ALTER TABLE {fresh.name} RENAME TO {name}"))


def _drop_tables_from_before_phones() -> None:
    """Sign-in moved from an email address to a mobile number (11 Dec 2026). A database
    whose `users` table still has `email` and no `phone` cannot be signed in to any
    more, and everything hangs off users, so its tables are removed and made again,
    empty. Only databases from the few days of email sign-in are affected."""
    import logging

    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "users" not in inspector.get_table_names():
        return
    if "phone" in {c["name"] for c in inspector.get_columns("users")}:
        return
    logging.getLogger("voxpense").warning("Database from before mobile-number sign-in: starting again, empty.")
    with engine.begin() as conn:
        if engine.url.get_backend_name() == "sqlite":
            conn.execute(text("PRAGMA foreign_keys=OFF"))
        for table in reversed(Base.metadata.sorted_tables):
            table.drop(bind=conn, checkfirst=True)


def _drop_tables_from_before_books() -> None:
    """A database from before logins had one shared book and no `book_id`. Its data
    is not carried over: the old tables are dropped and created again, empty."""
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "accounts" not in inspector.get_table_names():
        return
    if "book_id" in {c["name"] for c in inspector.get_columns("accounts")}:
        return
    with engine.begin() as conn:
        for table in ("transactions", "ai_requests", "accounts", "categories"):  # children first
            conn.execute(text(f"DROP TABLE IF EXISTS {table}"))


# Columns added after the first release. create_all() makes missing tables but never
# changes an existing one, so a database from an older version (a Docker volume, a
# developer's backend/data/voxpense.db) gets them here. Values are filled by seed.py.
_LATER_COLUMNS = [
    ("categories", "key", "VARCHAR(40)"),
    ("ai_requests", "reply", "TEXT"),
    ("ai_requests", "misses", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "lang", "VARCHAR(8) NOT NULL DEFAULT 'en'"),
    # loan accounts (December 2026): a loan is an account, see app/loans.py
    ("accounts", "loan_direction", "VARCHAR(20)"),
    ("accounts", "rate_bp", "INTEGER NOT NULL DEFAULT 0"),
    ("accounts", "rate_period", "VARCHAR(20)"),
    ("accounts", "interest_kind", "VARCHAR(20)"),
    ("accounts", "interest_day", "INTEGER"),
    ("accounts", "start_date", "DATE"),
    ("accounts", "loan_due", "DATE"),
    ("accounts", "closed_on", "DATE"),
    ("accounts", "close_kind", "VARCHAR(20)"),
    ("accounts", "note", "VARCHAR(200) NOT NULL DEFAULT ''"),
    ("accounts", "created_by", "INTEGER REFERENCES users(id) ON DELETE SET NULL"),
    ("transactions", "auto", "VARCHAR(20)"),
    # credit card interest and late fees (December 2026), see app/cards.py
    ("accounts", "late_fee_paise", "INTEGER NOT NULL DEFAULT 0"),
    ("accounts", "charges_from", "DATE"),
    # Email sign-in came back next to the mobile number (13 Dec 2026): a database made
    # with numbers only gets the email columns (users.email's unique index comes from
    # _add_missing_indexes()). Rows from before keep phone set and email empty.
    ("users", "email", "VARCHAR(254)"),
    ("otp_codes", "email", "VARCHAR(254)"),
    ("invites", "email", "VARCHAR(254)"),
]


def _convert_old_loans() -> None:
    """Loans from before loan accounts (tables `loans` and `loan_repayments`) become loan
    accounts: the loan is a transfer out of (lent) or into (borrowed) its account, each
    repayment a transfer back, and the interest rows are worked out again by app/loans.py
    (the old interest entries are removed). Then the old tables are dropped. Bank loans
    (accounts of type LOAN) from before become borrowed loans without interest."""
    from sqlalchemy import inspect, text

    with engine.begin() as conn:
        conn.execute(text(
            "UPDATE accounts SET loan_direction = 'BORROWED', start_date = COALESCE(start_date, DATE(created_at)) "
            "WHERE type = 'LOAN' AND loan_direction IS NULL"
        ))
    if "loans" not in inspect(engine).get_table_names():
        return
    from datetime import date as _date

    from . import loans as loan_engine
    from .models import Account, AccountType, InterestKind, LoanDirection, RatePeriod, Transaction, Transfer
    from .routers.loans import _free_name, _words

    with engine.connect() as conn:
        loans = [dict(r._mapping) for r in conn.execute(text("SELECT * FROM loans ORDER BY id"))]
        reps = [dict(r._mapping) for r in conn.execute(text("SELECT * FROM loan_repayments ORDER BY date, id"))] \
            if "loan_repayments" in inspect(engine).get_table_names() else []

    def day(v):
        return v if isinstance(v, _date) else _date.fromisoformat(str(v)[:10])

    for old in loans:
        db = SessionLocal()
        try:
            use_book(db, old["book_id"], old.get("created_by"))
            lent = old["direction"] == "LENT"
            account = Account(
                name=_free_name(db, old["person_name"]), type=AccountType.LOAN,
                loan_direction=LoanDirection.LENT if lent else LoanDirection.BORROWED,
                rate_bp=old["rate_bp"] or 0, rate_period=RatePeriod(old["rate_period"] or "MONTH"),
                interest_kind=InterestKind.SIMPLE, start_date=day(old["start_date"]),
                loan_due=day(old["due_date"]) if old["due_date"] else None, note=old["note"] or "",
                keywords=_words(old["person_name"]), opening_paise=0,
            )
            db.add(account)
            db.flush()
            cash = old["account_id"]
            out_, in_ = (cash, account.id) if lent else (account.id, cash)
            db.add(Transfer(from_account_id=out_, to_account_id=in_, amount_paise=old["principal_paise"],
                            date=day(old["start_date"]), note=f"{'Lent to' if lent else 'Borrowed from'} {account.name}"))
            for r in (r for r in reps if r["loan_id"] == old["id"]):
                if r["interest_transaction_id"]:
                    entry = db.get(Transaction, r["interest_transaction_id"])
                    if entry is not None:
                        db.delete(entry)
                db.add(Transfer(from_account_id=in_, to_account_id=out_, amount_paise=r["amount_paise"],
                                date=day(r["date"]), note=f"{'Received from' if lent else 'Paid to'} {account.name}"))
            db.flush()
            try:
                loan_engine.sync(db, account)
            except Exception:  # noqa: BLE001 - keep the money rows even if the new maths disagrees
                pass
            db.commit()
        finally:
            db.close()
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS loan_repayments"))
        conn.execute(text("DROP TABLE IF EXISTS loans"))



# The category each kind of loan row is filed under (see app/loans.py _row_shape)
_LOAN_ROW_KEYS = {
    ("INTEREST", "INCOME"): "interest",
    ("INTEREST", "EXPENSE"): "interest_paid",
    ("WRITE_OFF", "EXPENSE"): "other_expenses",
    ("WRITE_OFF", "INCOME"): "other_income",
}


# Standard categories added after books were made: (key, the category it is placed after)
_NEW_CATEGORIES = [("interest_paid", "emi_loan_payments")]


def _add_new_categories() -> None:
    """Books made before a standard category existed get it (once: a book that has it,
    by key, is left alone)."""
    from sqlalchemy import select

    from .models import Book, Category
    from .seed import CATEGORIES

    with SessionLocal() as db:
        book_ids = db.scalars(select(Book.id)).all()
    for book_id in book_ids:
        with SessionLocal() as db:
            use_book(db, book_id)
            if db.scalar(select(Category.id).limit(1)) is None:
                continue  # an empty book gets every category when it is first opened
            for key, after in _NEW_CATEGORIES:
                if db.scalar(select(Category.id).where(Category.key == key)) is not None:
                    continue
                row = next(r for r in CATEGORIES.values() if r["key"] == key)
                near = db.scalar(select(Category.sort_order).where(Category.key == after))
                db.add(Category(sort_order=near if near is not None else 0, **row))
            db.commit()


def _clear_autopay() -> None:
    """Auto-pay was removed (11 Dec 2026): it only hid a card's dues, it never paid them."""
    from sqlalchemy import text

    with engine.begin() as conn:
        conn.execute(text("UPDATE accounts SET autopay = 0 WHERE autopay = 1"))


def _refile_loan_rows() -> None:
    """Interest and write-off rows filed under the wrong category (before 11 Dec 2026,
    interest on money borrowed went to the book's first expense category, Food) are
    worked out again, which files them under Interest paid / Other expenses."""
    from sqlalchemy import text

    from . import loans as loan_engine
    from .models import Account

    with engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT t.book_id, t.account_id, t.auto, t.type, c.key FROM transactions t "
            "JOIN accounts a ON a.id = t.account_id AND a.type = 'LOAN' "
            "LEFT JOIN categories c ON c.id = t.category_id WHERE t.auto IS NOT NULL"
        )).all()
    wrong = sorted({(book_id, account_id) for book_id, account_id, auto, kind, key in rows
                    if _LOAN_ROW_KEYS.get((auto, kind)) != key})
    for book_id, account_id in wrong:
        db = SessionLocal()
        try:
            use_book(db, book_id)
            account = db.get(Account, account_id)
            if account is not None:
                loan_engine.sync(db, account)
                db.commit()
        except Exception:  # a loan whose rows don't add up is left as it is
            db.rollback()
        finally:
            db.close()


def _add_missing_indexes() -> None:
    """create_all() skips tables that already exist, indexes included. A database
    upgraded by _add_missing_columns() gets the indexes declared in models.py here
    (e.g. the unique index on categories.key)."""
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            for index in table.indexes:
                index.create(bind=conn, checkfirst=True)


def _add_missing_columns(eng=None) -> None:
    from sqlalchemy import inspect, text

    eng = eng or engine
    inspector = inspect(eng)
    tables = set(inspector.get_table_names())
    with eng.begin() as conn:
        for table, column, sql_type in _LATER_COLUMNS:
            if table in tables and column not in {c["name"] for c in inspector.get_columns(table)}:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {sql_type}"))
                if (table, column) == ("users", "lang") and "book_members" in tables:
                    # The language used to be kept per book: anyone who had Tamil in a book keeps Tamil.
                    conn.execute(text(
                        "UPDATE users SET lang = 'ta' WHERE id IN "
                        "(SELECT user_id FROM book_members WHERE json_extract(settings, '$.lang') = 'ta')"
                    ))
