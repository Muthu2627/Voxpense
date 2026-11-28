"""Shared test setup: an in-memory SQLite database, seeded, behind a TestClient.

The environment variable must be set before `app` is imported, because
app/db.py builds the engine at import time.
"""

import os

os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ.pop("GEMINI_API_KEY", None)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import db as database  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import reset_and_seed  # noqa: E402


@pytest.fixture()
def client():
    # `with` runs the lifespan: create tables + the Cash/categories baseline.
    with TestClient(app) as c:
        # Startup never loads sample entries, so give every test the sample book explicitly.
        with database.SessionLocal() as session:
            reset_and_seed(session)
        yield c
