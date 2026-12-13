"""Sharing a book: invite by mobile number or with a family code, roles, leaving."""

from datetime import timedelta

from fastapi.testclient import TestClient

from app import auth, db as database
from app.main import app
from app.models import Invite
from tests.conftest import OTHER_PHONE, sign_in


def _invite(c, **body):
    return c.post(f"/api/books/{c.book_id}/invites", json=body)


def _members(c, book_id=None):
    return c.get(f"/api/books/{book_id or c.book_id}/members").json()


def test_invite_by_phone_is_accepted_in_the_app(client, other):
    inv = _invite(client, role="MEMBER", phone=" 90000 00002 ").json()  # Maran, typed the everyday way
    assert inv["phone"] == OTHER_PHONE and inv["role"] == "MEMBER" and inv["book_name"] == "Paati's book"

    waiting = other.get("/api/auth/me").json()["invites"]
    assert [(i["book_name"], i["role"], i["invited_by"]) for i in waiting] == [("Paati's book", "MEMBER", "Paati")]
    me = other.post(f"/api/invites/{waiting[0]['id']}/accept").json()
    assert [b["name"] for b in me["books"]] == ["Maran's book", "Paati's book"] and me["invites"] == []
    assert [(m["name"], m["role"], m["is_you"]) for m in _members(client)] == [("Paati", "OWNER", True), ("Maran", "MEMBER", False)]
    assert client.get("/api/auth/me").json()["books"][0]["member_count"] == 2
    # used up: the owner no longer sees it as open
    assert client.get(f"/api/books/{client.book_id}/invites").json() == []


def test_phone_invite_is_only_for_that_person_and_can_be_declined(client, other):
    inv = _invite(client, role="VIEWER", phone="+919000000003").json()
    assert other.get("/api/auth/me").json()["invites"] == []
    assert other.post(f"/api/invites/{inv['id']}/accept").status_code == 404
    assert other.post("/api/invites/accept", json={"code": inv["code"]}).status_code == 403  # the code alone is not enough

    mine = _invite(client, role="VIEWER", phone=OTHER_PHONE).json()
    assert other.post(f"/api/invites/{mine['id']}/decline").json()["invites"] == []
    assert other.post(f"/api/invites/{mine['id']}/accept").status_code == 404
    assert len(_members(client)) == 1


def test_a_person_invited_before_signing_up_sees_it_after(client):
    _invite(client, role="MEMBER", phone="9000000004")
    with TestClient(app) as c:
        me = sign_in(c, "+919000000004", "Newbie")
        assert [i["book_name"] for i in me["invites"]] == ["Paati's book"]


def test_family_code_works_for_several_people_until_cancelled(client, other):
    inv = _invite(client, role="VIEWER").json()
    assert inv["phone"] is None and len(inv["code"]) == 8

    preview = other.get(f"/api/invites/{inv['code'].lower()}").json()
    assert preview == {"book_name": "Paati's book", "role": "VIEWER", "invited_by": "Paati", "already_member": False}
    assert other.post("/api/invites/accept", json={"code": inv["code"].lower()}).status_code == 200
    again = other.post("/api/invites/accept", json={"code": inv["code"]})
    assert again.status_code == 409 and again.json()["code"] == "already_member"

    with TestClient(app) as third:
        sign_in(third, "+919000000005", "Third")
        assert third.post("/api/invites/accept", json={"code": inv["code"]}).status_code == 200
        assert [m["role"] for m in _members(client)] == ["OWNER", "VIEWER", "VIEWER"]
        assert client.get(f"/api/books/{client.book_id}/invites").json()[0]["uses"] == 2

        assert client.delete(f"/api/books/{client.book_id}/invites/{inv['id']}").status_code == 204
    with TestClient(app) as fourth:
        sign_in(fourth, "+919000000006", "Fourth")
        res = fourth.post("/api/invites/accept", json={"code": inv["code"]})
        assert res.status_code == 404 and res.json()["code"] == "invite_invalid"


def test_expired_and_unknown_codes(client, other):
    inv = _invite(client, role="MEMBER").json()
    with database.SessionLocal() as session:
        session.get(Invite, inv["id"]).expires_at = auth.now() - timedelta(days=1)
        session.commit()
    res = other.post("/api/invites/accept", json={"code": inv["code"]})
    assert res.status_code == 410 and res.json()["code"] == "invite_expired"
    assert other.post("/api/invites/accept", json={"code": "NOSUCH12"}).json()["code"] == "invite_invalid"


def test_only_owners_invite_and_manage_members(client, other):
    code = _invite(client, role="MEMBER").json()["code"]
    other.post("/api/invites/accept", json={"code": code})
    book = client.book_id
    assert other.post(f"/api/books/{book}/invites", json={"role": "VIEWER"}).status_code == 403
    assert other.get(f"/api/books/{book}/invites").status_code == 403
    assert other.patch(f"/api/books/{book}/members/{client.user_id}", json={"role": "VIEWER"}).status_code == 403
    assert other.delete(f"/api/books/{book}/members/{client.user_id}").status_code == 403
    assert len(other.get(f"/api/books/{book}/members").json()) == 2  # members can see who is in the book
    # someone already in the book is not invited again
    res = _invite(client, role="VIEWER", phone=OTHER_PHONE)
    assert res.status_code == 409 and res.json()["code"] == "already_member" and res.json()["field"] == "phone"


def test_roles_can_change_but_a_book_keeps_an_owner(client, other):
    code = _invite(client, role="MEMBER").json()["code"]
    other.post("/api/invites/accept", json={"code": code})
    book = client.book_id

    res = client.patch(f"/api/books/{book}/members/{client.user_id}", json={"role": "MEMBER"})
    assert res.status_code == 409 and res.json()["code"] == "last_owner"
    assert client.delete(f"/api/books/{book}/members/{client.user_id}").json()["code"] == "last_owner"

    roles = client.patch(f"/api/books/{book}/members/{other.user_id}", json={"role": "OWNER"}).json()
    assert [m["role"] for m in roles] == ["OWNER", "OWNER"]
    # with two owners the first can step down, and the new owner can remove them
    assert client.patch(f"/api/books/{book}/members/{client.user_id}", json={"role": "VIEWER"}).status_code == 200
    assert other.delete(f"/api/books/{book}/members/{client.user_id}").status_code == 200
    assert [m["name"] for m in _members(other, book)] == ["Maran"]
    assert client.get("/api/meta").status_code == 403  # Paati has no book left to fall back on


def test_leaving_a_book(client, other):
    code = _invite(client, role="MEMBER").json()["code"]
    other.post("/api/invites/accept", json={"code": code})
    left = other.delete(f"/api/books/{client.book_id}/members/{other.user_id}").json()
    assert [b["name"] for b in left["books"]] == ["Maran's book"]
    assert other.get("/api/meta", headers={"X-Book-Id": str(client.book_id)}).status_code == 403
    assert len(_members(client)) == 1
    # entries they added stay, still marked with their name? (none here) and their own book is intact
    assert other.get("/api/meta").json()["book"]["name"] == "Maran's book"
    # the only book cannot be left
    res = other.delete(f"/api/books/{other.book_id}/members/{other.user_id}")
    assert res.status_code == 409


def test_a_bad_number_is_a_field_error(client):
    res = _invite(client, role="MEMBER", phone="12345")
    assert res.status_code == 422 and res.json()["field"] == "phone"
    res = _invite(client, role="MEMBER", phone="+14155550100")  # not Indian: refused with a clear message
    assert res.status_code == 422 and "+91" in res.json()["detail"]
    assert _invite(client, role="MEMBER", phone="   ").json()["phone"] is None  # blank = a family code


# --- by email too ------------------------------------------------------------------


def test_invite_by_email_is_accepted_by_that_email(client):
    inv = _invite(client, role="MEMBER", email=" Maran@Example.com ").json()
    assert inv["email"] == "maran@example.com" and inv["phone"] is None
    with TestClient(app) as by_mail:
        me = sign_in(by_mail, "maran@example.com", "Maran M")
        assert [i["book_name"] for i in me["invites"]] == ["Paati's book"]
        me = by_mail.post(f"/api/invites/{inv['id']}/accept").json()
        assert [b["name"] for b in me["books"]] == ["Maran's book", "Paati's book"]
    members = _members(client)
    assert [(m["name"], m["phone"], m["email"]) for m in members] == [("Paati", "+919000000001", None), ("Maran M", None, "maran@example.com")]


def test_an_email_invite_is_not_for_a_number_and_the_other_way_round(client, other):
    by_mail = _invite(client, role="VIEWER", email="someone@example.com").json()
    assert other.get("/api/auth/me").json()["invites"] == []  # Maran signs in by number
    assert other.post(f"/api/invites/{by_mail['id']}/accept").status_code == 404
    assert other.post("/api/invites/accept", json={"code": by_mail["code"]}).status_code == 403
    by_phone = _invite(client, role="VIEWER", phone=OTHER_PHONE).json()
    with TestClient(app) as mail_person:
        sign_in(mail_person, "someone@example.com", "Someone")
        assert mail_person.post(f"/api/invites/{by_phone['id']}/accept").status_code == 404
        assert mail_person.post("/api/invites/accept", json={"code": by_phone["code"]}).status_code == 403
    # not both at once
    res = _invite(client, role="VIEWER", phone="9000000007", email="x@example.com")
    assert res.status_code == 422


def test_invite_is_emailed_when_email_is_set_up(client, monkeypatch):
    from app import mailer

    sent = []
    monkeypatch.setattr(mailer, "send_invite", lambda *args: sent.append(args) or True)
    code = _invite(client, role="MEMBER", email="friend@example.com").json()["code"]
    # no address known for the app: the code alone
    assert sent == [("friend@example.com", "Paati", "Paati's book", "MEMBER", code, "")]
    _invite(client, role="MEMBER", phone="9000000008")  # nothing is texted for a number
    _invite(client, role="MEMBER")  # nor for a family code
    assert len(sent) == 1


def test_invite_email_links_to_the_app(client, monkeypatch):
    from app import mailer
    from app.config import settings

    sent = []
    monkeypatch.setattr(mailer, "send_invite", lambda *args: sent.append(args[-1]) or True)
    origin = {"Origin": "http://localhost:5173"}
    body = {"role": "MEMBER", "email": "friend@example.com"}

    # on a developer's machine the address of the inviter's browser is used
    code = client.post(f"/api/books/{client.book_id}/invites", json=body, headers=origin).json()["code"]
    assert sent[-1] == f"http://localhost:5173/join/{code}"

    # APP_URL, when set, is the address
    monkeypatch.setattr(settings, "app_url", "https://voxpense.example.com")
    code = client.post(f"/api/books/{client.book_id}/invites", json=body, headers=origin).json()["code"]
    assert sent[-1] == f"https://voxpense.example.com/join/{code}"

    # a public server never takes the address from the browser
    monkeypatch.setattr(settings, "app_url", "")
    monkeypatch.setattr(settings, "app_env", "production")
    client.post(f"/api/books/{client.book_id}/invites", json=body, headers={"Origin": "https://evil.example.com"})
    assert sent[-1] == ""
