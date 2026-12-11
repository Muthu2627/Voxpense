"""Credit card bills, interest and late fees (app/cards.py)."""

from datetime import date, timedelta

from sqlalchemy import select

from app import cards
from app.models import Account, AutoEntry, Category

TODAY = date.today()
RATE = 3.5  # % a month
FEE = 500


def _month(shift: int, day: int) -> date:
    m = TODAY.year * 12 + TODAY.month - 1 + shift
    return date(m // 12, m % 12 + 1, day)


B0 = _month(-3, 5)  # a bill three months back
DUE0 = _month(-3, 25)
B1 = _month(-2, 5)


def _ids(client):
    meta = client.get("/api/meta").json()
    accounts = {a["name"]: a["id"] for a in meta["accounts"]}
    food = next(c["id"] for c in meta["categories"] if c["key"] == "food_dining")
    return accounts, food


def _card(client, book_session, **over):
    body = {"name": "Axis Card", "type": "CREDIT_CARD", "bill_day": 5, "due_day": 25,
            "card_rate": RATE, "late_fee": FEE, **over}
    res = client.post("/api/accounts", json=body)
    assert res.status_code == 201, res.text
    card = res.json()
    account = book_session.get(Account, card["id"])
    if account.charges_from is not None:  # count charges from the old bill these tests use
        account.charges_from = B0
        book_session.commit()
    return card


def _spend(client, card_id, amount, on):
    _, food = _ids(client)
    res = client.post("/api/transactions", json={"type": "EXPENSE", "amount": amount, "account_id": card_id,
                                                  "category_id": food, "date": on.isoformat(), "note": "shopping"})
    assert res.status_code == 201, res.text
    return res.json()


def _pay(client, card_id, amount, on):
    accounts, _ = _ids(client)
    res = client.post("/api/transfers", json={"from_account_id": accounts["Canara Bank"], "to_account_id": card_id,
                                               "amount": amount, "date": on.isoformat()})
    assert res.status_code == 201, res.text
    return res.json()


def _replay(book_session, card_id, end):
    book_session.expire_all()
    return cards.replay(book_session, book_session.get(Account, card_id), end)


def _a_day(rate=RATE):
    return rate / 100 * 12 / 365


def test_a_bill_paid_in_full_by_the_due_date_costs_nothing(client, book_session):
    card = _card(client, book_session)
    _spend(client, card["id"], 10000, B0 - timedelta(days=4))
    _pay(client, card["id"], 10000, DUE0)
    result = _replay(book_session, card["id"], B1)
    assert [(b.date, b.amount, b.paid_by_due) for b in result.bills] == [(B0, 10000_00, 10000_00)]
    assert result.postings == []


def test_part_paid_gets_interest_on_what_is_left_and_no_late_fee(client, book_session):
    card = _card(client, book_session)
    _spend(client, card["id"], 10000, B0 - timedelta(days=4))
    paid_on = B0 + timedelta(days=15)
    _pay(client, card["id"], 4000, paid_on)  # more than the minimum (₹500), less than the bill
    result = _replay(book_session, card["id"], B1)
    full_days = (paid_on - B0).days - 1  # the whole bill unpaid until the payment day
    part_days = (B1 - paid_on).days + 1  # ₹6,000 unpaid from then to the next bill
    expected = round((full_days * 10000_00 + part_days * 6000_00) * _a_day())
    assert [(p.day, p.auto, p.amount) for p in result.postings] == [(B1, AutoEntry.INTEREST, expected)]


def test_nothing_paid_gets_a_late_fee_and_interest_on_the_whole_bill(client, book_session):
    card = _card(client, book_session)
    _spend(client, card["id"], 10000, B0 - timedelta(days=4))
    result = _replay(book_session, card["id"], B1)
    interest = round((B1 - B0).days * 10000_00 * _a_day())
    assert [(p.day, p.auto, p.amount) for p in result.postings] == [
        (DUE0 + timedelta(days=1), AutoEntry.LATE_FEE, FEE * 100),
        (B1, AutoEntry.INTEREST, interest),
    ]
    # the charges are part of the next bill
    later = _replay(book_session, card["id"], B1 + timedelta(days=1))
    assert later.bills[1].amount == 10000_00 + FEE * 100 + interest


def test_no_charges_without_a_rate_or_fee(client, book_session):
    card = _card(client, book_session, name="Plain Card", card_rate=0, late_fee=0)
    _spend(client, card["id"], 10000, B0 - timedelta(days=4))
    assert _replay(book_session, card["id"], B1).postings == []


def test_auto_pay_is_gone(client):
    # an old client sending it is not refused, and it changes nothing
    body = {"name": "Old Card", "type": "CREDIT_CARD", "bill_day": 5, "due_day": 25, "autopay": True}
    res = client.post("/api/accounts", json=body)
    assert res.status_code == 201 and "autopay" not in res.json()


def test_charges_need_a_bill_day_and_a_due_day(client):
    res = client.post("/api/accounts", json={"name": "New Card", "type": "CREDIT_CARD", "card_rate": 3.5})
    assert res.status_code == 422 and res.json()["code"] == "need_bill_days"


def test_turning_charges_on_counts_from_the_last_bill(client, book_session):
    card = client.post("/api/accounts", json={"name": "New Card", "type": "CREDIT_CARD", "bill_day": 5,
                                              "due_day": 25, "late_fee": 300}).json()
    last_bill = _month(0, 5) if TODAY.day >= 5 else _month(-1, 5)
    assert card["charges_from"] == last_bill.isoformat() and card["late_fee"] == 300 and card["card_rate"] == 0


def test_charges_are_saved_as_entries_and_follow_payments(client, book_session):
    card = _card(client, book_session)
    _spend(client, card["id"], 10000, B0 - timedelta(days=4))
    rows = [e for e in client.get("/api/transactions", params={"period": "all"}).json()["items"]
            if e["account_id"] == card["id"] and e["auto"]]
    kinds = {e["auto"] for e in rows}
    assert {"LATE_FEE", "INTEREST"} <= kinds
    keys = {e["auto"]: book_session.get(Category, e["category_id"]).key for e in rows}
    assert keys == {"LATE_FEE": "bank_charges", "INTEREST": "interest_paid"}
    # the app's rows can't be changed by hand
    res = client.delete(f"/api/transactions/{rows[0]['id']}")
    assert res.status_code == 409 and res.json()["code"] == "auto_entry"
    # paying the first bill in full by its due date removes its charges
    _pay(client, card["id"], 10000, DUE0)
    after = [e for e in client.get("/api/transactions", params={"period": "all"}).json()["items"]
             if e["account_id"] == card["id"] and e["auto"] and e["date"] <= B1.isoformat()]
    assert after == []


def test_the_card_shows_its_current_bill(client, book_session):
    card = _card(client, book_session, name="Bill Card", card_rate=0, late_fee=0)
    last_bill = _month(0, 5) if TODAY.day >= 5 else _month(-1, 5)
    _spend(client, card["id"], 2000, last_bill - timedelta(days=1))
    _spend(client, card["id"], 300, TODAY)  # after the bill: not part of it
    out = next(a for a in client.get("/api/accounts").json() if a["id"] == card["id"])
    assert out["bill"]["date"] == last_bill.isoformat()
    assert out["bill"]["amount"] == 2000 and out["bill"]["min_due"] == 100 and out["bill"]["unpaid"] == 2000
    assert out["balance"] == -2300


def test_turning_charges_off_removes_them(client, book_session):
    card = _card(client, book_session)
    _spend(client, card["id"], 10000, B0 - timedelta(days=4))
    body = {"name": "Axis Card", "type": "CREDIT_CARD", "bill_day": 5, "due_day": 25, "card_rate": 0, "late_fee": 0}
    assert client.put(f"/api/accounts/{card['id']}", json=body).status_code == 200
    book_session.expire_all()
    left = book_session.scalars(select(Account).where(Account.id == card["id"])).one()
    assert left.charges_from is None
    rows = [e for e in client.get("/api/transactions", params={"period": "all"}).json()["items"]
            if e["account_id"] == card["id"] and e["auto"]]
    assert rows == []
