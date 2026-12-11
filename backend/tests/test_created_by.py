"""Every entry records who added it, and each person keeps their own settings per book."""

from tests.conftest import sign_in  # noqa: F401


def test_entries_say_who_added_them(client):
    rows = client.get("/api/transactions", params={"period": "all"}).json()["items"]
    assert {r["created_by"]["name"] for r in rows} == {"Paati"}  # the sample data was loaded by Paati
    recent = client.get("/api/summary").json()["recent"]
    assert recent[0]["created_by"] == {"id": client.user_id, "name": "Paati"}


def test_voice_saves_and_answers_carry_the_name(client, other):
    code = client.post(f"/api/books/{client.book_id}/invites", json={"role": "MEMBER"}).json()["code"]
    other.post("/api/invites/accept", json={"code": code})
    h = {"X-Book-Id": str(client.book_id)}

    card = other.post("/api/ai", json={"text": "lunch 120 cash", "mode": "text", "lang": "en"}, headers=h).json()
    body = {**{k: card["card"][k] for k in ("type", "amount", "account_id", "category_id", "note")},
            "date": card["card"]["date"] or client.get("/api/meta").json()["today"], "source": "AI_TEXT",
            "ai_request_id": card["request_id"]}
    saved = other.post("/api/transactions", json=body, headers=h).json()
    assert saved["created_by"]["name"] == "Maran"

    said = client.post("/api/ai", json={"text": "what was my last entry", "mode": "text", "lang": "en"}).json()
    assert said["answer"]["entries"][0]["created_by"] == "Maran"
    # the usage log of the book has both people's requests
    assert len(client.get("/api/ai-requests").json()) == 2


def test_settings_are_per_person_per_book(client, other):
    assert client.get("/api/settings").json() == {"auto_listen": False, "read_aloud": True}
    assert client.patch("/api/settings", json={"auto_listen": True}).json() == {"auto_listen": True, "read_aloud": True}
    assert client.get("/api/meta").json()["settings"]["auto_listen"] is True

    # the same person, another book: its own values (starting from what the device sends)
    second = client.post("/api/books", json={"name": "Shop", "settings": {"read_aloud": False}}).json()["books"][1]
    assert second["settings"] == {"auto_listen": False, "read_aloud": False}
    h2 = {"X-Book-Id": str(second["id"])}
    assert client.get("/api/settings", headers=h2).json()["auto_listen"] is False
    assert client.get("/api/settings").json()["auto_listen"] is True

    # another person in the same book: their own values
    code = client.post(f"/api/books/{client.book_id}/invites", json={"role": "VIEWER"}).json()["code"]
    other.post("/api/invites/accept", json={"code": code, "settings": {"lang": "en", "auto_listen": False}})
    h = {"X-Book-Id": str(client.book_id)}
    assert other.get("/api/settings", headers=h).json() == {"auto_listen": False, "read_aloud": True}
    other.patch("/api/settings", json={"read_aloud": False}, headers=h)
    assert client.get("/api/settings").json() == {"auto_listen": True, "read_aloud": True}
    books = {b["name"]: b["settings"]["auto_listen"] for b in client.get("/api/auth/me").json()["books"]}
    assert books == {"Paati's book": True, "Shop": False}


def test_language_is_the_persons_own_in_every_book(client, other):
    assert client.get("/api/auth/me").json()["user"]["lang"] == "en"
    me = client.patch("/api/auth/me", json={"lang": "ta"}).json()
    assert me["user"]["lang"] == "ta" and me["user"]["name"] == "Paati"  # the name is left alone
    assert "lang" not in me["books"][0]["settings"]
    assert other.get("/api/auth/me").json()["user"]["lang"] == "en"  # someone else keeps theirs
    assert client.patch("/api/auth/me", json={"lang": "fr"}).status_code == 422
    # a language sent as a book setting changes nothing
    assert "lang" not in client.patch("/api/settings", json={"lang": "en"}).json()
    assert client.get("/api/auth/me").json()["user"]["lang"] == "ta"


def test_unknown_setting_values_are_refused(client):
    assert client.patch("/api/settings", json={"lang": "fr"}).status_code == 422
    assert client.patch("/api/settings", json={"auto_listen": "yes please"}).status_code == 422
