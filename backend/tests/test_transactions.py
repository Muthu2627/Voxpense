from datetime import date, timedelta

from app.seed import EXPENSES

TODAY = date.today()


def _ids(client):
    meta = client.get("/api/meta").json()
    acc = {a["name"]: a["id"] for a in meta["accounts"]}
    cat = {c["name"]: c["id"] for c in meta["categories"]}
    return acc, cat


def _seed_expense_sum(pred):
    return sum(r for days, cat, r, acc, note, src in EXPENSES if pred(days, cat, acc))


# --- list and filters --------------------------------------------------------


def test_default_period_is_this_month_with_totals(client):
    body = client.get("/api/transactions").json()
    assert body["range"] == {"from": TODAY.replace(day=1).isoformat(), "to": TODAY.isoformat()}
    in_month = _seed_expense_sum(lambda d, c, a: TODAY - timedelta(days=d) >= TODAY.replace(day=1))
    assert body["totals"]["expense"] == in_month
    assert body["totals"]["income"] == 25000
    assert body["totals"]["net"] == 25000 - in_month
    assert body["count"] == len(body["items"])
    # newest first
    dates = [i["date"] for i in body["items"]]
    assert dates == sorted(dates, reverse=True)


def test_period_all_returns_every_entry(client):
    body = client.get("/api/transactions", params={"period": "all"}).json()
    assert body["range"] == {"from": None, "to": None}
    assert body["count"] == len(EXPENSES) + 1
    assert body["totals"]["expense"] == _seed_expense_sum(lambda d, c, a: True)


def test_period_today_and_yesterday(client):
    today = client.get("/api/transactions", params={"period": "today"}).json()
    assert today["totals"]["expense"] == _seed_expense_sum(lambda d, c, a: d == 0)
    assert all(i["date"] == TODAY.isoformat() for i in today["items"])
    yday = client.get("/api/transactions", params={"period": "yesterday"}).json()
    assert yday["totals"]["expense"] == _seed_expense_sum(lambda d, c, a: d == 1)


def test_custom_range_from_to(client):
    start, end = TODAY - timedelta(days=5), TODAY - timedelta(days=3)
    body = client.get("/api/transactions", params={"from": start.isoformat(), "to": end.isoformat()}).json()
    assert body["range"] == {"from": start.isoformat(), "to": end.isoformat()}
    assert body["totals"]["expense"] == _seed_expense_sum(lambda d, c, a: 3 <= d <= 5)


def test_filters_by_account_category_and_type(client):
    acc, cat = _ids(client)
    by_card = client.get("/api/transactions", params={"period": "all", "account_id": acc["HDFC Card"]}).json()
    assert by_card["totals"]["expense"] == _seed_expense_sum(lambda d, c, a: a == "card")
    assert all(i["account_id"] == acc["HDFC Card"] for i in by_card["items"])

    milk = client.get("/api/transactions", params={"period": "all", "category_id": cat["Milk & dairy"]}).json()
    assert milk["count"] == sum(1 for *_, c, _, _, _, _ in EXPENSES if c == "milk")

    income = client.get("/api/transactions", params={"period": "all", "type": "INCOME"}).json()
    assert income["count"] == 1 and income["totals"]["expense"] == 0 and income["totals"]["income"] == 25000


def test_limit_does_not_change_totals(client):
    full = client.get("/api/transactions", params={"period": "all"}).json()
    page = client.get("/api/transactions", params={"period": "all", "limit": 5}).json()
    assert len(page["items"]) == 5
    assert page["count"] == full["count"] and page["totals"] == full["totals"]


def test_unknown_period_is_422(client):
    res = client.get("/api/transactions", params={"period": "fortnight"})
    assert res.status_code == 422 and res.json()["field"] == "period"


# --- create / edit / delete --------------------------------------------------


def _lunch(acc, cat, **over):
    body = {"type": "EXPENSE", "amount": 200, "account_id": acc["Cash"], "category_id": cat["Food & dining"],
            "date": TODAY.isoformat(), "note": "  Lunch ", "source": "AI_SPEECH"}
    body.update(over)
    return body


def test_create_expense_lowers_account_balance(client):
    acc, cat = _ids(client)
    before = {a["id"]: a["balance"] for a in client.get("/api/accounts").json()}
    res = client.post("/api/transactions", json=_lunch(acc, cat))
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["amount"] == 200 and body["note"] == "Lunch" and body["source"] == "AI_SPEECH"
    assert body["ai_request_id"] is None
    after = {a["id"]: a["balance"] for a in client.get("/api/accounts").json()}
    assert after[acc["Cash"]] == before[acc["Cash"]] - 200


def test_create_income_raises_balance_and_keeps_paise(client):
    acc, cat = _ids(client)
    before = {a["id"]: a["balance"] for a in client.get("/api/accounts").json()}
    res = client.post("/api/transactions", json={"type": "INCOME", "amount": 1500.5, "account_id": acc["Canara Bank"],
                                                 "category_id": cat["Gift received"], "date": TODAY.isoformat()})
    assert res.status_code == 201 and res.json()["amount"] == 1500.5
    after = {a["id"]: a["balance"] for a in client.get("/api/accounts").json()}
    assert after[acc["Canara Bank"]] == before[acc["Canara Bank"]] + 1500.5


def test_category_kind_must_match_type(client):
    acc, cat = _ids(client)
    res = client.post("/api/transactions", json=_lunch(acc, cat, type="INCOME"))
    assert res.status_code == 422
    assert res.json()["code"] == "category_kind_mismatch" and res.json()["field"] == "category_id"


def test_unknown_account_or_category(client):
    acc, cat = _ids(client)
    assert client.post("/api/transactions", json=_lunch(acc, cat, account_id=999)).json()["code"] == "unknown_account"
    assert client.post("/api/transactions", json=_lunch(acc, cat, category_id=999)).json()["code"] == "unknown_category"


def test_rejects_bad_amounts_and_dates(client):
    acc, cat = _ids(client)
    assert client.post("/api/transactions", json=_lunch(acc, cat, amount=0)).status_code == 422
    assert client.post("/api/transactions", json=_lunch(acc, cat, amount=-5)).status_code == 422
    assert client.post("/api/transactions", json=_lunch(acc, cat, amount=20_000_000)).status_code == 422
    res = client.post("/api/transactions", json=_lunch(acc, cat, date="28-11-2026"))
    assert res.status_code == 422 and res.json()["field"] == "date"


def test_update_moves_entry_between_accounts(client):
    acc, cat = _ids(client)
    row = client.post("/api/transactions", json=_lunch(acc, cat)).json()
    res = client.put(f"/api/transactions/{row['id']}", json=_lunch(acc, cat, amount=250, account_id=acc["Canara Bank"]))
    assert res.status_code == 200 and res.json()["amount"] == 250
    balances = {a["name"]: a["balance"] for a in client.get("/api/accounts").json()}
    cash_spent = _seed_expense_sum(lambda d, c, a: a == "cash")
    assert balances["Cash"] == 6200 - cash_spent  # lunch no longer on cash
    assert client.put("/api/transactions/999", json=_lunch(acc, cat)).status_code == 404


def test_delete_restores_balance(client):
    acc, cat = _ids(client)
    row = client.post("/api/transactions", json=_lunch(acc, cat)).json()
    assert client.delete(f"/api/transactions/{row['id']}").status_code == 204
    assert client.delete(f"/api/transactions/{row['id']}").status_code == 404
    balances = {a["name"]: a["balance"] for a in client.get("/api/accounts").json()}
    assert balances["Cash"] == 6200 - _seed_expense_sum(lambda d, c, a: a == "cash")


# --- link to the voice request -----------------------------------------------


def _new_request(client, edited=False):
    from app import db as database
    from app.models import AiRequest, RequestMode

    with database.use_book(database.SessionLocal(), client.book_id, client.user_id) as session:
        req = AiRequest(mode=RequestMode.SPEECH, lang="en", action="create", edited=edited)
        session.add(req)
        session.commit()
        return req.id


def _request_state(client, request_id):
    from app import db as database
    from app.models import AiRequest

    with database.use_book(database.SessionLocal(), client.book_id, client.user_id) as session:
        req = session.get(AiRequest, request_id)
        return req.outcome.value, req.transaction_id


def test_saving_a_card_confirms_its_request(client):
    acc, cat = _ids(client)
    req_id = _new_request(client)
    row = client.post("/api/transactions", json=_lunch(acc, cat, ai_request_id=req_id)).json()
    assert row["ai_request_id"] == req_id
    assert _request_state(client, req_id) == ("CONFIRMED", row["id"])


def test_saving_an_edited_card_marks_edited_then_undo(client):
    acc, cat = _ids(client)
    req_id = _new_request(client, edited=True)
    row = client.post("/api/transactions", json=_lunch(acc, cat, ai_request_id=req_id)).json()
    assert _request_state(client, req_id)[0] == "EDITED"
    assert client.delete(f"/api/transactions/{row['id']}", params={"reason": "undo"}).status_code == 204
    assert _request_state(client, req_id)[0] == "UNDONE"


def test_unknown_request_id_is_rejected(client):
    acc, cat = _ids(client)
    res = client.post("/api/transactions", json=_lunch(acc, cat, ai_request_id=999))
    assert res.status_code == 422 and res.json()["code"] == "unknown_request"
