"""Credit card bill day, due day and auto-pay: the date shown and the overdue flag."""

from datetime import date

from app.ledger import card_due
from app.models import Account, AccountType


def _card(**kw):
    return Account(name="Card", type=AccountType.CREDIT_CARD, **{"bill_day": 5, "due_day": 25, "autopay": False, **kw})


def test_next_due_date_before_the_due_day():
    assert card_due(_card(), -100, date(2026, 12, 9)) == (date(2026, 12, 25), False)
    assert card_due(_card(), -100, date(2026, 12, 25)) == (date(2026, 12, 25), False)  # due today, not late yet


def test_overdue_between_the_due_day_and_the_next_bill():
    assert card_due(_card(), -100, date(2026, 12, 26)) == (date(2026, 12, 25), True)
    assert card_due(_card(), -100, date(2027, 1, 4)) == (date(2026, 12, 25), True)
    assert card_due(_card(), -100, date(2027, 1, 5)) == (date(2027, 1, 25), False)  # the new bill


def test_not_overdue_when_paid_or_on_autopay():
    assert card_due(_card(), 0, date(2026, 12, 28)) == (date(2027, 1, 25), False)
    assert card_due(_card(autopay=True), -100, date(2026, 12, 28)) == (date(2027, 1, 25), False)


def test_day_31_in_a_short_month_and_no_bill_day():
    assert card_due(_card(due_day=31), -100, date(2027, 2, 10))[0] == date(2027, 2, 28)
    card = _card(bill_day=None, due_day=10)
    assert card_due(card, -100, date(2026, 12, 15)) == (date(2026, 12, 10), True)  # ten days of "overdue"
    assert card_due(card, -100, date(2026, 12, 21)) == (date(2027, 1, 10), False)


def test_other_accounts_have_no_due_date():
    assert card_due(Account(name="Bank", type=AccountType.BANK, due_day=5), 100) == (None, False)
    assert card_due(_card(due_day=None), -100) == (None, False)


def test_api_returns_and_keeps_the_fields(client):
    card = next(a for a in client.get("/api/accounts").json() if a["type"] == "CREDIT_CARD")
    assert (card["bill_day"], card["due_day"], card["autopay"]) == (5, 25, False) and card["due_date"]
    body = {"name": card["name"], "type": "CREDIT_CARD", "opening": 6400, "bill_day": 1, "due_day": 20, "autopay": True}
    saved = client.put(f"/api/accounts/{card['id']}", json=body).json()
    assert (saved["bill_day"], saved["due_day"], saved["autopay"], saved["overdue"]) == (1, 20, True, False)
    row = next(b for b in client.get("/api/summary").json()["balances"] if b["account_id"] == card["id"])
    assert row["due_date"] == saved["due_date"]
