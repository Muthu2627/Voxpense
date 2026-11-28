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

    Base.metadata.create_all(bind=engine)
