from app.seed import ACCOUNTS, CATEGORIES, EXPENSES


def test_reset_restores_sample_book(client):
    meta = client.get("/api/meta").json()
    cash = next(a["id"] for a in meta["accounts"] if a["name"] == "Cash")
    food = next(c["id"] for c in meta["categories"] if c["name"] == "Food & dining")
    client.post("/api/transactions", json={"type": "EXPENSE", "amount": 999, "account_id": cash, "category_id": food,
                                           "date": meta["today"]})
    client.post("/api/accounts", json={"name": "Temp", "type": "CASH"})
    client.post("/api/ai", json={"text": "Lunch 200 cash"})

    res = client.post("/api/admin/reset")
    assert res.status_code == 200
    assert res.json() == {"status": "reset", "accounts": len(ACCOUNTS), "categories": len(CATEGORIES),
                          "transactions": len(EXPENSES) + 1, "ai_requests": 0}
    assert client.get("/api/transactions", params={"period": "all"}).json()["count"] == len(EXPENSES) + 1
    assert len(client.get("/api/accounts").json()) == len(ACCOUNTS)
    assert client.get("/api/ai-requests").json() == []


def test_reset_can_be_disabled(client, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "allow_reset", False)
    res = client.post("/api/admin/reset")
    assert res.status_code == 403 and res.json()["code"] == "reset_disabled"
