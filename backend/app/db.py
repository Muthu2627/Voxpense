"""Database connection: one SQLAlchemy engine and a session per request.

How a request gets a database session:
    1. A route declares `db: Session = Depends(get_db)`.
    2. FastAPI calls get_db(), which opens a session and hands it to the route.
    3. When the route returns, the `finally` block closes the session.

SQLite notes:
    - check_same_thread=False lets FastAPI's thread pool share the connection.
    - PRAGMA foreign_keys=ON makes SQLite enforce the FOREIGN KEY constraints
      declared in models.py (it ignores them by default).
"""

from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    """Every table model inherits from this; it collects the table metadata."""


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

    _add_missing_columns()
    Base.metadata.create_all(bind=engine)
    _add_missing_indexes()


# Columns added after the first release. create_all() makes missing tables but never
# changes an existing one, so a database from an older version (a Docker volume, a
# developer's backend/data/voxpense.db) gets them here. Values are filled by seed.py.
_LATER_COLUMNS = [
    ("categories", "key", "VARCHAR(40)"),
    ("ai_requests", "reply", "TEXT"),
    ("ai_requests", "misses", "INTEGER NOT NULL DEFAULT 0"),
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
