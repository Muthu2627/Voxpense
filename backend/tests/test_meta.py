from datetime import date

from app.seed import ACCOUNTS, CATEGORIES, EXPENSES


def test_health_reports_db_and_engine(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["db"] == "ok"
    assert body["ai_engine"] == "parser"
    assert body["gemini_key_set"] is False


def test_meta_returns_seeded_book(client):
    res = client.get("/api/meta")
    assert res.status_code == 200
    body = res.json()

    assert body["today"] == date.today().isoformat()
    assert len(body["accounts"]) == len(ACCOUNTS)
    assert len(body["categories"]) == len(CATEGORIES)
    assert body["ai_engine"] == "parser"

    by_name = {a["name_en"]: a for a in body["accounts"]}
    assert body["default_account_id"] == by_name["Cash"]["id"]
    assert by_name["Cash"]["is_default"] is True
    assert by_name["HDFC Card"]["is_owed"] is True
    assert by_name["Canara Bank"]["is_owed"] is False


def test_meta_balances_are_opening_plus_movement(client):
    body = client.get("/api/meta").json()
    by_name = {a["name_en"]: a for a in body["accounts"]}

    cash_spent = sum(r for _, _, r, acc, _, _ in EXPENSES if acc == "cash")
    assert by_name["Cash"]["balance"] == 6200 - cash_spent

    bank_spent = sum(r for _, _, r, acc, _, _ in EXPENSES if acc == "bank")
    assert by_name["Canara Bank"]["balance"] == 22000 + 25000 - bank_spent

    card_spent = sum(r for _, _, r, acc, _, _ in EXPENSES if acc == "card")
    assert by_name["HDFC Card"]["balance"] == -6400 - card_spent


def test_categories_are_bilingual_and_ordered(client):
    cats = client.get("/api/meta").json()["categories"]
    assert cats[0]["name_en"] == "Food" and cats[0]["name_ta"] == "உணவு"
    kinds = {c["kind"] for c in cats}
    assert kinds == {"EXPENSE", "INCOME"}
