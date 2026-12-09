"""Signing in with an email code, and staying signed in."""

from datetime import timedelta

from fastapi.testclient import TestClient

from app import auth, db as database
from app.main import app
from app.models import AuthSession, OtpCode
from tests.conftest import OWNER_EMAIL, sign_in


def _fresh():
    return TestClient(app)


def test_nothing_is_readable_without_signing_in(client):
    with _fresh() as anon:
        for path in ("/api/meta", "/api/accounts", "/api/transactions", "/api/summary", "/api/ai-requests", "/api/auth/me", "/api/books"):
            res = anon.get(path)
            assert res.status_code == 401 and res.json()["code"] == "auth_required", path
        assert anon.post("/api/ai", json={"text": "lunch 200 cash"}).status_code == 401
        assert anon.post("/api/admin/reset").status_code == 401
        assert anon.get("/api/health").status_code == 200  # the health check stays public


def test_first_sign_in_makes_the_account_and_a_book(client):
    with _fresh() as c:
        asked = c.post("/api/auth/request-otp", json={"email": "  Selvi@Example.com "}).json()
        assert asked["delivery"] == "screen" and asked["is_new"] is True and len(asked["code"]) == 6
        # the name is asked for the first time, without using up the code
        res = c.post("/api/auth/verify", json={"email": "selvi@example.com", "code": asked["code"]})
        assert res.status_code == 422 and res.json()["code"] == "name_required"
        me = c.post("/api/auth/verify", json={"email": "selvi@example.com", "code": asked["code"], "name": "Selvi R"}).json()
        assert me["user"]["email"] == "selvi@example.com" and me["user"]["name"] == "Selvi R"
        assert [(b["name"], b["role"], b["member_count"]) for b in me["books"]] == [("Selvi's book", "OWNER", 1)]
        assert me["max_books"] == 3
        assert c.get("/api/auth/me").json()["user"]["name"] == "Selvi R"  # the cookie keeps them in


def test_signing_in_again_is_the_same_person(client):
    with _fresh() as c:
        asked = c.post("/api/auth/request-otp", json={"email": OWNER_EMAIL}).json()
        assert asked["is_new"] is False
        me = c.post("/api/auth/verify", json={"email": OWNER_EMAIL, "code": asked["code"]}).json()
        assert me["user"]["id"] == client.user_id and me["books"][0]["id"] == client.book_id


def test_wrong_code_is_refused_and_tries_run_out(client):
    with _fresh() as c:
        code = c.post("/api/auth/request-otp", json={"email": OWNER_EMAIL}).json()["code"]
        wrong = "000000" if code != "000000" else "111111"
        for left in (4, 3, 2, 1, 0):
            res = c.post("/api/auth/verify", json={"email": OWNER_EMAIL, "code": wrong})
            assert res.status_code == 400 and res.json()["code"] == "otp_invalid" and res.json()["tries_left"] == left
        # after five wrong tries even the right code is refused
        res = c.post("/api/auth/verify", json={"email": OWNER_EMAIL, "code": code})
        assert res.status_code == 429 and res.json()["code"] == "otp_too_many"
        assert c.get("/api/auth/me").status_code == 401


def test_a_code_works_once_and_expires(client):
    with _fresh() as c:
        code = c.post("/api/auth/request-otp", json={"email": OWNER_EMAIL}).json()["code"]
        assert c.post("/api/auth/verify", json={"email": OWNER_EMAIL, "code": code}).status_code == 200
        again = c.post("/api/auth/verify", json={"email": OWNER_EMAIL, "code": code})
        assert again.status_code == 400 and again.json()["code"] == "otp_invalid"

        code = c.post("/api/auth/request-otp", json={"email": OWNER_EMAIL}).json()["code"]
        with database.SessionLocal() as session:
            row = session.query(OtpCode).order_by(OtpCode.id.desc()).first()
            row.expires_at = auth.now() - timedelta(minutes=1)
            session.commit()
        late = c.post("/api/auth/verify", json={"email": OWNER_EMAIL, "code": code})
        assert late.status_code == 400 and late.json()["code"] == "otp_expired"


def test_codes_cannot_be_asked_for_back_to_back(client, monkeypatch):
    monkeypatch.setattr(auth, "RESEND_SECONDS", 30)
    with _fresh() as c:
        assert c.post("/api/auth/request-otp", json={"email": "x@example.com"}).status_code == 200
        res = c.post("/api/auth/request-otp", json={"email": "x@example.com"})
        assert res.status_code == 429 and res.json()["code"] == "otp_wait" and res.json()["wait"] > 0


def test_bad_email_is_a_field_error(client):
    with _fresh() as c:
        res = c.post("/api/auth/request-otp", json={"email": "not-an-email"})
        assert res.status_code == 422 and res.json()["field"] == "email"


def test_code_is_emailed_not_shown_when_email_is_set_up(client, monkeypatch):
    from app import mailer

    sent = []
    monkeypatch.setattr(mailer, "send_login_code", lambda to, code: sent.append((to, code)) or True)
    with _fresh() as c:
        asked = c.post("/api/auth/request-otp", json={"email": "mail@example.com"}).json()
        assert asked == {"delivery": "email", "is_new": True, "code": None}
        assert sent[0][0] == "mail@example.com" and len(sent[0][1]) == 6
        me = c.post("/api/auth/verify", json={"email": "mail@example.com", "code": sent[0][1], "name": "Mail"})
        assert me.status_code == 200


def test_only_hashes_are_stored(client):
    with _fresh() as c:
        code = c.post("/api/auth/request-otp", json={"email": "h@example.com"}).json()["code"]
        c.post("/api/auth/verify", json={"email": "h@example.com", "code": code, "name": "H"})
        token = c.cookies.get(auth.COOKIE)
        assert token
        with database.SessionLocal() as session:
            assert all(code not in row.code_hash and len(row.code_hash) == 64 for row in session.query(OtpCode))
            assert all(token != row.token_hash and len(row.token_hash) == 64 for row in session.query(AuthSession))


def test_sign_out_and_expired_sessions(client):
    with _fresh() as c:
        sign_in(c, "o@example.com", "O")
        assert c.get("/api/auth/me").status_code == 200
        assert c.post("/api/auth/logout").status_code == 204
        assert c.get("/api/auth/me").status_code == 401

        sign_in(c, "o@example.com")
        with database.SessionLocal() as session:
            for row in session.query(AuthSession):
                row.expires_at = auth.now() - timedelta(days=1)
            session.commit()
        assert c.get("/api/auth/me").status_code == 401


def test_name_can_be_changed(client):
    me = client.patch("/api/auth/me", json={"name": "  Saroja Paati "}).json()
    assert me["user"]["name"] == "Saroja Paati"
    assert client.patch("/api/auth/me", json={"name": "  "}).status_code == 422


def test_too_many_codes_in_an_hour_says_when_to_try_again(client, monkeypatch):
    monkeypatch.setattr(auth, "CODES_PER_HOUR", 3)
    with _fresh() as c:
        for _ in range(3):
            assert c.post("/api/auth/request-otp", json={"email": "many@example.com"}).status_code == 200
        res = c.post("/api/auth/request-otp", json={"email": "many@example.com"})
        assert res.status_code == 429 and res.json()["code"] == "otp_limit" and 1 <= res.json()["minutes"] <= 60
        # the limit is per address: another email is not held up
        assert c.post("/api/auth/request-otp", json={"email": "other@example.com"}).status_code == 200
