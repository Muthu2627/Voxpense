"""Signing in with a code sent to a mobile number, and staying signed in."""

from datetime import timedelta

from fastapi.testclient import TestClient

from app import auth, db as database
from app.main import app
from app.models import AuthSession, OtpCode
from tests.conftest import OWNER_PHONE, sign_in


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
        asked = c.post("/api/auth/request-otp", json={"phone": " 98765-43210 "}).json()
        assert asked["delivery"] == "screen" and asked["is_new"] is True and len(asked["code"]) == 6
        # the name is asked for the first time, without using up the code
        res = c.post("/api/auth/verify", json={"phone": "+91 98765 43210", "code": asked["code"]})
        assert res.status_code == 422 and res.json()["code"] == "name_required"
        me = c.post("/api/auth/verify", json={"phone": "9876543210", "code": asked["code"], "name": "Selvi R"}).json()
        assert me["user"]["phone"] == "+919876543210" and me["user"]["name"] == "Selvi R"
        assert [(b["name"], b["role"], b["member_count"]) for b in me["books"]] == [("Selvi's book", "OWNER", 1)]
        assert me["max_books"] == 3
        assert c.get("/api/auth/me").json()["user"]["name"] == "Selvi R"  # the cookie keeps them in


def test_signing_in_again_is_the_same_person(client):
    with _fresh() as c:
        asked = c.post("/api/auth/request-otp", json={"phone": OWNER_PHONE}).json()
        assert asked["is_new"] is False
        me = c.post("/api/auth/verify", json={"phone": OWNER_PHONE, "code": asked["code"]}).json()
        assert me["user"]["id"] == client.user_id and me["books"][0]["id"] == client.book_id


def test_wrong_code_is_refused_and_tries_run_out(client):
    with _fresh() as c:
        code = c.post("/api/auth/request-otp", json={"phone": OWNER_PHONE}).json()["code"]
        wrong = "000000" if code != "000000" else "111111"
        for left in (4, 3, 2, 1, 0):
            res = c.post("/api/auth/verify", json={"phone": OWNER_PHONE, "code": wrong})
            assert res.status_code == 400 and res.json()["code"] == "otp_invalid" and res.json()["tries_left"] == left
        # after five wrong tries even the right code is refused
        res = c.post("/api/auth/verify", json={"phone": OWNER_PHONE, "code": code})
        assert res.status_code == 429 and res.json()["code"] == "otp_too_many"
        assert c.get("/api/auth/me").status_code == 401


def test_a_code_works_once_and_expires(client):
    with _fresh() as c:
        code = c.post("/api/auth/request-otp", json={"phone": OWNER_PHONE}).json()["code"]
        assert c.post("/api/auth/verify", json={"phone": OWNER_PHONE, "code": code}).status_code == 200
        again = c.post("/api/auth/verify", json={"phone": OWNER_PHONE, "code": code})
        assert again.status_code == 400 and again.json()["code"] == "otp_invalid"

        code = c.post("/api/auth/request-otp", json={"phone": OWNER_PHONE}).json()["code"]
        with database.SessionLocal() as session:
            row = session.query(OtpCode).order_by(OtpCode.id.desc()).first()
            row.expires_at = auth.now() - timedelta(minutes=1)
            session.commit()
        late = c.post("/api/auth/verify", json={"phone": OWNER_PHONE, "code": code})
        assert late.status_code == 400 and late.json()["code"] == "otp_expired"


def test_codes_cannot_be_asked_for_back_to_back(client, monkeypatch):
    monkeypatch.setattr(auth, "RESEND_SECONDS", 30)
    with _fresh() as c:
        assert c.post("/api/auth/request-otp", json={"phone": "9000000011"}).status_code == 200
        res = c.post("/api/auth/request-otp", json={"phone": "9000000011"})
        assert res.status_code == 429 and res.json()["code"] == "otp_wait" and res.json()["wait"] > 0


def test_bad_number_is_a_field_error(client):
    with _fresh() as c:
        for bad in ("12345", "5876543210", "98765 4321", "not a number", "+44 7700 900123"):
            res = c.post("/api/auth/request-otp", json={"phone": bad})
            assert res.status_code == 422 and res.json()["field"] == "phone", bad


def test_every_way_of_writing_a_number_is_the_same_person():
    for raw in ("9876543210", "98765 43210", "098765-43210", "+91 98765 43210", "0091 9876543210", "919876543210", "(98765) 43210"):
        assert auth.clean_phone(raw) == "+919876543210", raw
    assert auth.pretty_phone("+919876543210") == "+91 98765 43210"


class FakeMessageCentral:
    """Stands in for otp.MessageCentral: remembers what was sent and answers validate."""

    def __init__(self, answer="ok"):
        self.sent = []
        self.checked = []
        self.answer = answer

    def send(self, phone):
        self.sent.append(phone)
        return f"v{len(self.sent)}"

    def validate(self, verification_id, code):
        self.checked.append((verification_id, code))
        return self.answer


def test_code_is_texted_not_shown_when_sms_is_set_up(client, monkeypatch):
    from app import otp

    fake = FakeMessageCentral()
    monkeypatch.setattr(otp, "sender", lambda: fake)
    with _fresh() as c:
        asked = c.post("/api/auth/request-otp", json={"phone": "98765 43210"}).json()
        assert asked == {"delivery": "sms", "is_new": True, "code": None, "resend_in": 60}
        assert fake.sent == ["+919876543210"]
        # the code never reaches this app: Message Central checks it, by its verification id
        me = c.post("/api/auth/verify", json={"phone": "9876543210", "code": "123456", "name": "Selvi"})
        assert me.status_code == 200 and fake.checked == [("v1", "123456")]
        with database.SessionLocal() as session:
            row = session.query(OtpCode).filter_by(phone="+919876543210").one()
            assert row.verification_id == "v1" and row.code_hash is None and row.used_at is not None


def test_message_central_answers_are_turned_into_the_usual_errors(client, monkeypatch):
    from app import otp

    fake = FakeMessageCentral()
    monkeypatch.setattr(otp, "sender", lambda: fake)
    with _fresh() as c:
        assert c.post("/api/auth/request-otp", json={"phone": "9000000016"}).status_code == 200
        for answer, status, code in (("wrong", 400, "otp_invalid"), ("expired", 400, "otp_expired"), ("too_many", 429, "otp_too_many")):
            fake.answer = answer
            res = c.post("/api/auth/verify", json={"phone": "9000000016", "code": "000000", "name": "Nobody"})
            assert (res.status_code, res.json()["code"]) == (status, code), answer
        assert c.get("/api/auth/me").status_code == 401


def test_sms_failure_is_a_503_and_nothing_is_stored(client, monkeypatch):
    from app import otp

    class Down(FakeMessageCentral):
        def send(self, phone):
            raise otp.SendError("Message Central HTTP 500")

    monkeypatch.setattr(otp, "sender", lambda: Down())
    with _fresh() as c:
        res = c.post("/api/auth/request-otp", json={"phone": "9876543210"})
        assert res.status_code == 503 and res.json()["code"] == "sms_failed"
        with database.SessionLocal() as session:
            assert session.query(OtpCode).filter_by(phone="+919876543210").count() == 0


def test_only_hashes_are_stored(client):
    with _fresh() as c:
        code = c.post("/api/auth/request-otp", json={"phone": "9000000012"}).json()["code"]
        c.post("/api/auth/verify", json={"phone": "9000000012", "code": code, "name": "H"})
        token = c.cookies.get(auth.COOKIE)
        assert token
        with database.SessionLocal() as session:
            assert all(code not in row.code_hash and len(row.code_hash) == 64 for row in session.query(OtpCode))
            assert all(token != row.token_hash and len(row.token_hash) == 64 for row in session.query(AuthSession))


def test_sign_out_and_expired_sessions(client):
    with _fresh() as c:
        sign_in(c, "9000000013", "O")
        assert c.get("/api/auth/me").status_code == 200
        assert c.post("/api/auth/logout").status_code == 204
        assert c.get("/api/auth/me").status_code == 401

        sign_in(c, "9000000013")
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
            assert c.post("/api/auth/request-otp", json={"phone": "9000000014"}).status_code == 200
        res = c.post("/api/auth/request-otp", json={"phone": "9000000014"})
        assert res.status_code == 429 and res.json()["code"] == "otp_limit" and 1 <= res.json()["minutes"] <= 60
        # the limit is per number: another number is not held up
        assert c.post("/api/auth/request-otp", json={"phone": "9000000015"}).status_code == 200


# --- email, the second way in -----------------------------------------------------


def _smtp_on(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_user", "vox@example.com")
    monkeypatch.setattr(settings, "smtp_password", "secret")


def test_signing_in_by_email_works_the_same_way(client):
    with _fresh() as c:
        asked = c.post("/api/auth/request-otp", json={"email": "  Selvi@Example.com "}).json()
        assert asked["delivery"] == "screen" and asked["is_new"] is True and asked["resend_in"] == auth.RESEND_SECONDS
        me = c.post("/api/auth/verify", json={"email": "selvi@example.com", "code": asked["code"], "name": "Selvi"}).json()
        assert me["user"]["email"] == "selvi@example.com" and me["user"]["phone"] is None
        # the same address spelled differently is the same person
        again = c.post("/api/auth/request-otp", json={"email": "SELVI@example.com"}).json()
        assert again["is_new"] is False


def test_a_login_is_a_number_or_an_email_not_both_or_neither(client):
    with _fresh() as c:
        for body in ({}, {"phone": "9876543210", "email": "a@example.com"}, {"email": "not-an-email"}, {"phone": "", "email": ""}):
            res = c.post("/api/auth/request-otp", json=body)
            assert res.status_code == 422, body
        assert c.post("/api/auth/request-otp", json={"email": "not-an-email"}).json()["field"] == "email"
        # a blank number next to an email is just an email
        assert c.post("/api/auth/request-otp", json={"phone": "  ", "email": "ok@example.com"}).status_code == 200


def test_code_is_emailed_not_shown_when_email_is_set_up(client, monkeypatch):
    from app import mailer

    _smtp_on(monkeypatch)
    sent = []
    monkeypatch.setattr(mailer, "send_login_code", lambda to, code: sent.append((to, code)) or True)
    with _fresh() as c:
        asked = c.post("/api/auth/request-otp", json={"email": "mail@example.com"}).json()
        assert asked == {"delivery": "email", "is_new": True, "code": None, "resend_in": auth.RESEND_SECONDS}
        assert sent[0][0] == "mail@example.com" and len(sent[0][1]) == 6
        me = c.post("/api/auth/verify", json={"email": "mail@example.com", "code": sent[0][1], "name": "Mail"})
        assert me.status_code == 200
        # the mail server refusing is a 503, and no code is stored for it
        monkeypatch.setattr(mailer, "send_login_code", lambda to, code: False)
        res = c.post("/api/auth/request-otp", json={"email": "down@example.com"})
        assert res.status_code == 503 and res.json()["code"] == "email_failed"
        with database.SessionLocal() as session:
            assert session.query(OtpCode).filter_by(email="down@example.com").count() == 0


def test_methods_say_which_ways_in_are_offered(client, monkeypatch):
    from app import otp
    from app.config import settings

    with _fresh() as c:
        # a fresh copy: nothing set up, both ways show the code on screen, number first
        assert c.get("/api/auth/methods").json() == {"phone": "screen", "email": "screen", "default": "phone"}

        # only SMS set up: email is not offered, and asking for one is a clear 503
        monkeypatch.setattr(otp, "sender", lambda: FakeMessageCentral())
        monkeypatch.setattr(settings, "otp_on_screen", False)
        assert c.get("/api/auth/methods").json() == {"phone": "sms", "email": "off", "default": "phone"}
        res = c.post("/api/auth/request-otp", json={"email": "x@example.com"})
        assert res.status_code == 503 and res.json()["code"] == "method_unavailable" and res.json()["field"] == "email"

        # only email set up: email becomes the default
        monkeypatch.setattr(otp, "sender", lambda: None)
        _smtp_on(monkeypatch)
        assert c.get("/api/auth/methods").json() == {"phone": "off", "email": "email", "default": "email"}
        assert c.post("/api/auth/request-otp", json={"phone": "9876543210"}).status_code == 503

        # both: number first
        monkeypatch.setattr(otp, "sender", lambda: FakeMessageCentral())
        assert c.get("/api/auth/methods").json() == {"phone": "sms", "email": "email", "default": "phone"}
