"""Two families never see or touch each other's data."""

from tests.conftest import sign_in  # noqa: F401  (fixtures use it)


def _all(c):
    return c.get("/api/transactions", params={"period": "all"}).json()


def test_lists_and_totals_are_separate(client, other):
    mine, theirs = _all(client), _all(other)
    assert mine["count"] > 0 and theirs["count"] == 0
    assert other.get("/api/summary", params={"period": "all"}).json()["expense"] == 0
    assert [a["name"] for a in other.get("/api/accounts").json()] == ["Cash"]
    assert len(client.get("/api/accounts").json()) == 3
    assert other.get("/api/ai-requests").json() == []


def test_ids_from_another_book_are_not_found(client, other):
    row = _all(client)["items"][0]
    account = client.get("/api/accounts").json()[1]
    body = {"type": row["type"], "amount": 1, "account_id": row["account_id"], "category_id": row["category_id"],
            "date": row["date"], "note": "x", "source": "FORM"}

    assert other.put(f"/api/transactions/{row['id']}", json=body).status_code == 404
    assert other.delete(f"/api/transactions/{row['id']}").status_code == 404
    assert other.put(f"/api/accounts/{account['id']}", json={"name": "Stolen", "type": "BANK"}).status_code == 404
    assert other.delete(f"/api/accounts/{account['id']}").status_code == 404
    # nothing changed in the first book
    assert _all(client)["items"][0] == row
    assert client.get("/api/accounts").json()[1] == account


def test_another_books_account_or_category_cannot_be_used(client, other):
    row = _all(client)["items"][0]
    cash = other.get("/api/accounts").json()[0]
    category = next(c for c in other.get("/api/meta").json()["categories"] if c["kind"] == "EXPENSE")
    base = {"type": "EXPENSE", "amount": 10, "date": row["date"], "note": "", "source": "FORM"}

    res = other.post("/api/transactions", json={**base, "account_id": row["account_id"], "category_id": category["id"]})
    assert res.status_code == 422 and res.json()["code"] == "unknown_account"
    res = other.post("/api/transactions", json={**base, "account_id": cash["id"], "category_id": row["category_id"]})
    assert res.status_code == 422 and res.json()["code"] == "unknown_category"
    assert _all(other)["count"] == 0


def test_same_names_are_fine_in_two_books(client, other):
    assert other.post("/api/accounts", json={"name": "Canara Bank", "type": "BANK", "opening": 100}).status_code == 201
    # ...but still unique inside one book
    assert other.post("/api/accounts", json={"name": "canara bank", "type": "BANK"}).json()["code"] == "duplicate_name"
    keys = lambda c: sorted(x["key"] for x in c.get("/api/meta").json()["categories"])  # noqa: E731
    assert keys(client) == keys(other) and len(keys(other)) == 31


def test_sample_data_only_fills_the_callers_book(client, other):
    before = _all(client)
    assert other.post("/api/admin/reset").json()["accounts"] == 3
    assert _all(other)["count"] == before["count"]
    assert _all(client) == before
    # and clearing one leaves the other
    client.post("/api/admin/reset")
    assert _all(other)["count"] == before["count"]


def test_voice_only_knows_its_own_book(client, other):
    answer = other.post("/api/ai", json={"text": "how much did I spend this month", "mode": "text", "lang": "en"}).json()
    assert answer["action"] == "answer" and answer["answer"]["amount"] == 0
    mine = client.post("/api/ai", json={"text": "how much did I spend this month", "mode": "text", "lang": "en"}).json()
    assert mine["answer"]["amount"] > 0
    # naming the other family's bank finds nothing: the reply is about their own Cash account
    reply = other.post("/api/ai", json={"text": "lunch 200 canara bank", "mode": "text", "lang": "en"}).json()
    assert "Cash" in reply["speak_text"] and "Canara" not in reply["speak_text"]
    assert len(other.get("/api/ai-requests").json()) == 2 and len(client.get("/api/ai-requests").json()) == 1
