"""Owner, Member and Viewer: who may change what in a shared book."""

import pytest

from tests.conftest import sign_in  # noqa: F401


def _join(owner, person, role):
    """`person` joins `owner`'s book with `role`; returns the header that selects it."""
    code = owner.post(f"/api/books/{owner.book_id}/invites", json={"role": role}).json()["code"]
    assert person.post("/api/invites/accept", json={"code": code}).status_code == 200
    return {"X-Book-Id": str(owner.book_id)}


def _entry(c, headers=None, **over):
    meta = c.get("/api/meta", headers=headers).json()
    body = {"type": "EXPENSE", "amount": 50, "account_id": meta["default_account_id"], "date": meta["today"], "note": "tea",
            "category_id": next(x["id"] for x in meta["categories"] if x["kind"] == "EXPENSE"), "source": "FORM", **over}
    return body


def test_viewer_reads_but_changes_nothing(client, other):
    h = _join(client, other, "VIEWER")
    assert other.get("/api/meta", headers=h).json()["book"]["role"] == "VIEWER"
    assert other.get("/api/transactions", params={"period": "all"}, headers=h).json()["count"] > 0
    assert other.get("/api/summary", headers=h).status_code == 200

    row = client.get("/api/transactions", params={"period": "all"}).json()["items"][0]
    for res in (
        other.post("/api/transactions", json=_entry(other, h), headers=h),
        other.put(f"/api/transactions/{row['id']}", json=_entry(other, h), headers=h),
        other.delete(f"/api/transactions/{row['id']}", headers=h),
        other.post("/api/accounts", json={"name": "New", "type": "BANK"}, headers=h),
        other.delete("/api/accounts/1", headers=h),
        other.post("/api/admin/reset", headers=h),
    ):
        assert res.status_code == 403 and res.json()["code"] == "forbidden"


def test_member_adds_and_changes_only_their_own(client, other):
    h = _join(client, other, "MEMBER")
    mine = other.post("/api/transactions", json=_entry(other, h), headers=h)
    assert mine.status_code == 201 and mine.json()["created_by"] == {"id": other.user_id, "name": "Maran"}
    own_id = mine.json()["id"]
    assert other.put(f"/api/transactions/{own_id}", json=_entry(other, h, amount=60), headers=h).json()["amount"] == 60

    paatis = next(r for r in client.get("/api/transactions", params={"period": "all"}).json()["items"] if r["id"] != own_id)
    res = other.put(f"/api/transactions/{paatis['id']}", json=_entry(other, h), headers=h)
    assert res.status_code == 403 and res.json()["code"] == "not_your_entry"
    assert other.delete(f"/api/transactions/{paatis['id']}", headers=h).json()["code"] == "not_your_entry"

    # accounts and sample data are the owner's
    assert other.post("/api/accounts", json={"name": "New", "type": "BANK"}, headers=h).status_code == 403
    assert other.put("/api/accounts/1", json={"name": "Renamed", "type": "CASH", "is_default": True}, headers=h).status_code == 403
    assert other.post("/api/admin/reset", headers=h).status_code == 403

    assert other.delete(f"/api/transactions/{own_id}", headers=h).status_code == 204


def test_owner_changes_anyones_entries(client, other):
    h = _join(client, other, "MEMBER")
    row = other.post("/api/transactions", json=_entry(other, h), headers=h).json()
    edited = client.put(f"/api/transactions/{row['id']}", json=_entry(client, amount=75))
    assert edited.status_code == 200 and edited.json()["amount"] == 75
    assert edited.json()["created_by"]["name"] == "Maran"  # still shown as added by Maran
    assert client.delete(f"/api/transactions/{row['id']}").status_code == 204


def test_a_second_owner_has_full_access(client, other):
    h = _join(client, other, "OWNER")
    assert other.post("/api/accounts", json={"name": "Piggy bank", "type": "CASH"}, headers=h).status_code == 201
    row = client.get("/api/transactions", params={"period": "all"}).json()["items"][0]
    assert other.delete(f"/api/transactions/{row['id']}", headers=h).status_code == 204


def _ask(c, text, headers=None, **more):
    return c.post("/api/ai", json={"text": text, "mode": "text", "lang": "en", **more}, headers=headers).json()


def test_viewer_voice_answers_questions_only(client, other):
    h = _join(client, other, "VIEWER")
    answer = _ask(other, "how much did I spend this month", h)
    assert answer["action"] == "answer" and answer["answer"]["amount"] > 0
    for said in ("lunch 200 cash", "add a new account called SBI", "delete the last entry"):
        out = _ask(other, said, h)
        assert out["action"] == "error" and out["error_code"] == "read_only", said
    assert "only view" in _ask(other, "lunch 200 cash", h)["speak_text"]
    # nor can a card be filled in or confirmed
    card = {"type": "EXPENSE", "amount": 200, "account_id": 1, "category_id": 1, "date": None, "note": ""}
    assert _ask(other, "yes", h, pending=card)["error_code"] == "read_only"


def test_member_voice_cannot_change_others_entries_or_add_accounts(client, other):
    h = _join(client, other, "MEMBER")
    assert _ask(other, "lunch 200 cash", h)["action"] == "confirm"  # adding is fine
    out = _ask(other, "delete the last entry", h)  # the last entry is Paati's
    assert out["action"] == "error" and out["error_code"] == "not_your_entry"
    out = _ask(other, "add a new account called SBI", h)
    assert out["action"] == "error" and out["error_code"] == "owner_only"
    # the owner can do both
    assert _ask(client, "delete the last entry")["action"] == "confirm"


@pytest.mark.parametrize("role", ["MEMBER", "VIEWER"])
def test_settings_are_open_to_every_role(client, other, role):
    h = _join(client, other, role)
    assert other.patch("/api/settings", json={"auto_listen": True}, headers=h).json()["auto_listen"] is True
