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

    _drop_tables_from_before_books()
    _add_missing_columns()
    Base.metadata.create_all(bind=engine)
    _add_missing_indexes()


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
]


def _add_missing_indexes() -> None:
    """create_all() skips tables that already exist, indexes included. A database
    upgraded by _add_missing_columns() gets the indexes declared in models.py here
    (e.g. the unique index on categories.key)."""
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            for index in table.indexes:
                index.create(bind=conn, checkfirst=True)


def _add_missing_columns() -> None:
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    with engine.begin() as conn:
        for table, column, sql_type in _LATER_COLUMNS:
            if table in tables and column not in {c["name"] for c in inspector.get_columns(table)}:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {sql_type}"))
                if (table, column) == ("users", "lang") and "book_members" in tables:
                    # The language used to be kept per book: anyone who had Tamil in a book keeps Tamil.
                    conn.execute(text(
                        "UPDATE users SET lang = 'ta' WHERE id IN "
                        "(SELECT user_id FROM book_members WHERE json_extract(settings, '$.lang') = 'ta')"
                    ))
