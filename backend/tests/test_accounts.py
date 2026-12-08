from app.seed import EXPENSES

NEW = {"name": "SBI Savings", "type": "BANK", "opening": 15000}


def _by_name(client):
    return {a["name"]: a for a in client.get("/api/accounts").json()}


def test_list_matches_meta(client):
    accounts = client.get("/api/accounts").json()
    assert [a["id"] for a in accounts] == [a["id"] for a in client.get("/api/meta").json()["accounts"]]
    assert len(accounts) == 3


def test_create_bank_account_derives_keywords(client):
    res = client.post("/api/accounts", json=NEW)
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["balance"] == 15000 and body["opening"] == 15000
    assert body["is_default"] is False and body["is_owed"] is False
    assert body["keywords"] == ["sbi", "savings"]
    assert body["bill_day"] is None
    assert len(client.get("/api/accounts").json()) == 4


def test_create_without_type_defaults_to_cash(client):
    res = client.post("/api/accounts", json={"name": "Kitchen box"})
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["type"] == "CASH" and body["is_owed"] is False
    assert body["opening"] == 0 and body["balance"] == 0
    assert body["is_default"] is False  # the seeded Cash account stays default


def test_update_without_type_keeps_current_type(client):
    bank = _by_name(client)["Canara Bank"]
    res = client.put(f"/api/accounts/{bank['id']}", json={"name": "Canara Savings", "opening": 22000})
    assert res.status_code == 200, res.text
    assert res.json()["type"] == "BANK"
    assert res.json()["name"] == "Canara Savings"


def test_create_credit_card_stores_owed_as_negative(client):
    res = client.post(
        "/api/accounts",
        json={"name": "ICICI Card", "type": "CREDIT_CARD", "opening": 3000, "bill_day": 10, "due_day": 28, "autopay": True},
    )
    body = res.json()
    assert res.status_code == 201
    assert body["opening"] == -3000 and body["balance"] == -3000
    assert body["is_owed"] is True and body["bill_day"] == 10 and body["autopay"] is True


def test_duplicate_name_ignores_case(client):
    res = client.post("/api/accounts", json={"name": "  cash ", "type": "CASH"})
    assert res.status_code == 409
    assert res.json()["code"] == "duplicate_name"
    assert res.json()["field"] == "name"


def test_rejects_bad_input(client):
    res = client.post("/api/accounts", json={"name": "", "type": "CASH"})
    assert res.status_code == 422
    assert res.json()["code"] == "validation_error" and res.json()["field"] == "name"
    assert client.post("/api/accounts", json={"name": "X", "type": "WALLET"}).status_code == 422
    assert client.post("/api/accounts", json={"name": "X", "type": "CASH", "opening": -5}).status_code == 422


def test_new_default_replaces_old_default(client):
    res = client.post("/api/accounts", json={**NEW, "is_default": True})
    assert res.json()["is_default"] is True
    accounts = client.get("/api/accounts").json()
    assert [a["name"] for a in accounts if a["is_default"]] == ["SBI Savings"]
    assert client.get("/api/meta").json()["default_account_id"] == res.json()["id"]


def test_update_renames_and_keeps_balance(client):
    bank = _by_name(client)["Canara Bank"]
    res = client.put(
        f"/api/accounts/{bank['id']}",
        json={"name": "Canara Savings", "type": "BANK", "opening": 22000},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    bank_spent = sum(r for _, _, r, acc, _, _ in EXPENSES if acc == "bank")
    assert body["name"] == "Canara Savings"
    assert body["balance"] == 22000 + 25000 - bank_spent  # entries still count


def test_update_to_existing_name_conflicts(client):
    bank = _by_name(client)["Canara Bank"]
    res = client.put(f"/api/accounts/{bank['id']}", json={"name": "HDFC CARD", "type": "BANK", "opening": 1})
    assert res.status_code == 409 and res.json()["code"] == "duplicate_name"


def test_cannot_untick_the_only_default(client):
    cash = _by_name(client)["Cash"]
    res = client.put(f"/api/accounts/{cash['id']}", json={"name": "Cash", "type": "CASH", "opening": 6200, "is_default": False})
    assert res.status_code == 409 and res.json()["code"] == "default_required"


def test_delete_blocked_while_entries_use_it(client):
    card = _by_name(client)["HDFC Card"]
    res = client.delete(f"/api/accounts/{card['id']}")
    assert res.status_code == 409
    body = res.json()
    assert body["code"] == "account_in_use"
    assert body["entry_count"] == sum(1 for *_, acc, _, _ in EXPENSES if acc == "card")


def test_delete_unused_account_moves_default(client):
    new_id = client.post("/api/accounts", json={**NEW, "is_default": True}).json()["id"]
    assert client.delete(f"/api/accounts/{new_id}").status_code == 204
    accounts = client.get("/api/accounts").json()
    assert len(accounts) == 3
    assert [a["name"] for a in accounts if a["is_default"]] == ["Cash"]  # oldest remaining


def test_missing_account_is_404(client):
    assert client.get("/api/accounts").status_code == 200
    assert client.put("/api/accounts/999", json=NEW).status_code == 404
    assert client.delete("/api/accounts/999").status_code == 404
    assert client.delete("/api/accounts/999").json()["code"] == "not_found"


def test_last_account_cannot_be_deleted(client):
    # No delete route for entries yet (step 3), so clear them straight in the DB.
    from sqlalchemy import delete

    from app import db as database
    from app.models import Transaction

    with database.use_book(database.SessionLocal(), client.book_id, client.user_id) as session:
        session.execute(delete(Transaction))
        session.commit()

    ids = [a["id"] for a in client.get("/api/accounts").json()]
    for account_id in ids[:-1]:
        assert client.delete(f"/api/accounts/{account_id}").status_code == 204
    res = client.delete(f"/api/accounts/{ids[-1]}")
    assert res.status_code == 409 and res.json()["code"] == "last_account"
    remaining = client.get("/api/accounts").json()
    assert len(remaining) == 1 and remaining[0]["is_default"] is True
