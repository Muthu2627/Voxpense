"""Shared test setup: an in-memory SQLite database behind a TestClient, with one
person signed in and the sample book loaded into their book.

The environment variables must be set before `app` is imported, because
app/db.py builds the engine at import time. Neither Message Central nor SMTP keys
are set, so login codes come back in the API response (as on a fresh copy with no keys).
"""

import os

os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["VOXPENSE_JOBS"] = "0"  # no background loan job racing the tests
os.environ.pop("GEMINI_API_KEY", None)
for _name in (
    "MC_CUSTOMER_ID", "MC_PASSWORD", "MC_COUNTRY", "MC_EMAIL",
    "SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "BREVO_API_KEY", "OTP_ON_SCREEN",
):
    os.environ.pop(_name, None)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import auth as auth_service  # noqa: E402
from app import db as database  # noqa: E402
from app.main import app  # noqa: E402

OWNER_PHONE = "+919000000001"  # Paati
OTHER_PHONE = "+919000000002"  # Maran


def sign_in(client: TestClient, login: str, name: str | None = None) -> dict:
    """Sign `client` in as `login` (a mobile number, or an email when it has an @) through
    the real endpoints (creating the account the first time). Returns the /me body. The
    cookie stays in the client."""
    auth_service.RESEND_SECONDS = 0  # tests ask for codes back to back
    auth_service.CODES_PER_HOUR = 10_000
    who = {"email": login} if "@" in login else {"phone": login}
    asked = client.post("/api/auth/request-otp", json=who)
    assert asked.status_code == 200, asked.text
    body = {**who, "code": asked.json()["code"]}
    if asked.json()["is_new"]:
        body["name"] = name or f"Person {login[-4:]}"
    done = client.post("/api/auth/verify", json=body)
    assert done.status_code == 200, done.text
    return done.json()


@pytest.fixture()
def client():
    # `with` runs the lifespan, which creates the tables.
    with TestClient(app) as c:
        # A clean database for every test, so ids start at 1 again.
        database.Base.metadata.drop_all(bind=database.engine)
        database.Base.metadata.create_all(bind=database.engine)
        me = sign_in(c, OWNER_PHONE, "Paati")
        c.book_id = me["books"][0]["id"]
        c.user_id = me["user"]["id"]
        # A new book has only Cash and the categories; give every test the sample book.
        assert c.post("/api/admin/reset").status_code == 200
        yield c


@pytest.fixture()
def book_session(client):
    """A database session pointed at the signed-in person's book, for tests that look
    at rows directly."""
    with database.SessionLocal() as session:
        database.use_book(session, client.book_id, client.user_id)
        yield session


@pytest.fixture()
def other(client):
    """A second person, signed in with their own client and their own (empty) book."""
    with TestClient(app) as c:
        me = sign_in(c, OTHER_PHONE, "Maran")
        c.book_id = me["books"][0]["id"]
        c.user_id = me["user"]["id"]
        yield c
