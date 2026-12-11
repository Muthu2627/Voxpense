"""Loan accounts: the interest engine (app/loans.py) and the API (routers/loans.py)."""

from datetime import date, timedelta

import pytest

from app import loans as engine
from app.loans import Event, LoanProblem, Terms
from app.models import AutoEntry, InterestKind, RatePeriod

TODAY = date.today()


# --- the engine, no database ------------------------------------------------------


def _terms(**kw):
    return Terms(**{"rate_bp": 200, "rate_period": RatePeriod.MONTH, "kind": InterestKind.SIMPLE,
                    "start": date(2026, 6, 1), **kw})


def _interest(result):
    return [(p.day, p.amount) for p in result.postings if p.auto == AutoEntry.INTEREST]


def test_simple_interest_is_added_every_month():
    # ₹50,000 at 2% a month from 1 June: ₹1,000 on the 1st of every month
    r = engine.run(_terms(), [Event(date(2026, 6, 1), 50_000_00)], date(2026, 12, 1))
    assert _interest(r) == [(date(2026, m, 1), 1_000_00) for m in range(7, 13)]
    assert (r.principal, r.unpaid, r.owed, r.pending) == (50_000_00, 6_000_00, 56_000_00, 0)
    # part of a month is pending until the next interest day: 15 days = half a month
    r = engine.run(_terms(), [Event(date(2026, 6, 1), 50_000_00)], date(2026, 6, 16))
    assert (r.postings, r.pending) == ([], 500_00)


def test_compound_interest_earns_on_unpaid_interest():
    r = engine.run(_terms(rate_bp=1000, kind=InterestKind.COMPOUND), [Event(date(2026, 1, 1), 10_000_00)], date(2026, 3, 1))
    assert _interest(r) == [(date(2026, 2, 1), 1_000_00), (date(2026, 3, 1), 1_100_00)]
    assert r.owed == 12_100_00


def test_yearly_rate_and_interest_day():
    # 12% a year, interest on the 1st although the loan started on the 10th
    r = engine.run(_terms(rate_bp=1200, rate_period=RatePeriod.YEAR, interest_day=1, start=date(2026, 6, 10)),
                   [Event(date(2026, 6, 10), 36_500_00)], date(2026, 7, 1))
    assert _interest(r) == [(date(2026, 7, 1), 252_00)]  # 36,500 x 12% x 21/365


def test_a_payment_clears_interest_first_then_the_loan():
    events = [Event(date(2026, 6, 1), 50_000_00), Event(date(2026, 7, 1), -21_000_00, transfer_id=7, order=8)]
    r = engine.run(_terms(), events, date(2026, 8, 1))
    assert r.splits[7].interest == 1_000_00 and r.splits[7].principal == 20_000_00
    assert _interest(r)[-1] == (date(2026, 8, 1), 600_00)  # on the ₹30,000 left
    # mid-month: interest up to the payment's own day is added first
    events = [Event(date(2026, 6, 1), 50_000_00), Event(date(2026, 6, 16), -10_000_00, transfer_id=3, order=4)]
    r = engine.run(_terms(), events, date(2026, 6, 16))
    assert _interest(r) == [(date(2026, 6, 16), 500_00)] and r.splits[3].interest == 500_00


def test_simple_unpaid_interest_does_not_earn_interest():
    events = [Event(date(2026, 6, 1), 50_000_00), Event(date(2026, 7, 1), -400_00, transfer_id=1, order=2)]
    r = engine.run(_terms(), events, date(2026, 8, 1))
    assert r.unpaid == 600_00 + 1_000_00 and r.principal == 50_000_00


def test_overpayment_settle_and_write_off():
    with pytest.raises(LoanProblem) as err:
        engine.run(_terms(rate_bp=0), [Event(date(2026, 6, 1), 1_000_00), Event(date(2026, 6, 2), -1_000_01, 1, 2)], TODAY)
    assert err.value.code == "more_than_owed" and err.value.owed == 1_000_00

    r = engine.run(_terms(), [Event(date(2026, 6, 1), 1_000_00), Event(date(2026, 7, 1), -1_020_00, 1, 2)], date(2026, 9, 1))
    assert r.owed == 0 and r.settled_on == date(2026, 7, 1) and r.pending == 0

    r = engine.run(_terms(write_off_on=date(2026, 7, 1)), [Event(date(2026, 6, 1), 1_000_00)], date(2026, 12, 1))
    assert [(p.day, p.amount, p.auto) for p in r.postings] == [
        (date(2026, 7, 1), 20_00, AutoEntry.INTEREST), (date(2026, 7, 1), 1_020_00, AutoEntry.WRITE_OFF)]
    with pytest.raises(LoanProblem) as err:
        engine.run(_terms(write_off_on=date(2026, 7, 1)),
                   [Event(date(2026, 6, 1), 1_000_00), Event(date(2026, 8, 1), -10_00, 4, 5)], TODAY)
    assert err.value.code == "loan_closed"


# --- through the API ------------------------------------------------------------------


def _accounts(c):
    return {a["name"]: a for a in c.get("/api/accounts").json()}


def _months_ago(n):
    y, m = TODAY.year, TODAY.month - n
    while m < 1:
        y, m = y - 1, m + 12
    return date(y, m, min(TODAY.day, 28))


def _loan(c, direction="LENT", amount=5000, account="Canara Bank", on=TODAY, **over):
    body = {"direction": direction, "name": "Ravi", "amount": amount, "date": on.isoformat(),
            "account_id": _accounts(c)[account]["id"] if account else None, **over}
    return body


def _make(c, expect=201, **kw):
    res = c.post("/api/loans", json=_loan(c, **kw))
    assert res.status_code == expect, res.text
    return res.json()


def _pay(c, loan_id, amount, account="Cash", on=TODAY, kind="PAYMENT", expect=201):
    res = c.post(f"/api/loans/{loan_id}/payments",
                 json={"amount": amount, "account_id": _accounts(c)[account]["id"], "date": on.isoformat(), "kind": kind})
    assert res.status_code == expect, res.text
    return res.json()


def _entries(c, **params):
    return c.get("/api/transactions", params={"period": "all", **params}).json()["items"]


def _net_worth(c):
    return round(sum(a["balance"] for a in c.get("/api/accounts").json()), 2)


def test_lending_is_a_transfer_into_a_loan_account(client):
    before, totals, worth = _accounts(client), client.get("/api/summary").json(), _net_worth(client)
    loan = _make(client, due_date=TODAY.isoformat(), note="for fees")
    assert (loan["name"], loan["direction"], loan["balance"], loan["owed"], loan["closed"]) == ("Ravi", "LENT", 5000, 5000, False)
    acc = _accounts(client)
    assert acc["Ravi"]["type"] == "LOAN" and acc["Ravi"]["loan_direction"] == "LENT" and not acc["Ravi"]["is_owed"]
    assert acc["Canara Bank"]["balance"] == before["Canara Bank"]["balance"] - 5000
    assert _net_worth(client) == worth  # money moved, nothing was spent
    now = client.get("/api/summary").json()
    assert (now["income"], now["expense"]) == (totals["income"], totals["expense"])
    assert now["loans"] == {"lent": 5000, "borrowed": 0, "overdue_count": 0, "open_count": 1}
    moved = client.get("/api/transfers", params={"account_id": loan["id"], "period": "all"}).json()["items"]
    assert len(moved) == 1 and moved[0]["note"] == "Lent to Ravi" and moved[0]["loan_principal"] == 5000


def test_borrowed_interest_is_an_expense_on_the_loan(client):
    totals = client.get("/api/summary", params={"period": "all"}).json()
    loan = _make(client, direction="BORROWED", amount=10000, account="Cash", name="Meena",
                 on=_months_ago(2), rate=3, rate_period="MONTH")
    assert loan["interest_total"] == 600 and loan["balance"] == -10600 and loan["owed"] == 10600
    rows = [e for e in _entries(client) if e["account_id"] == loan["id"]]
    assert [(e["type"], e["amount"], e["auto"]) for e in rows] == [("EXPENSE", 300, "INTEREST")] * 2
    now = client.get("/api/summary", params={"period": "all"}).json()
    assert now["expense"] == totals["expense"] + 600
    # the app's rows can't be changed by hand, and no hand entry goes on a loan
    entry = rows[0]
    for res in (client.delete(f"/api/transactions/{entry['id']}"),
                client.put(f"/api/transactions/{entry['id']}", json={**entry, "amount": 1})):
        assert res.status_code == 409 and res.json()["code"] == "auto_entry"
    hand = {**{k: entry[k] for k in ("type", "category_id", "account_id")}, "amount": 5, "date": TODAY.isoformat()}
    assert client.post("/api/transactions", json=hand).json()["code"] == "loan_account"


def test_payment_split_statement_and_recalculation(client):
    loan = _make(client, amount=10000, on=_months_ago(2), rate=3)
    assert loan["interest_total"] == 600
    split = client.get(f"/api/loans/{loan['id']}/split", params={"amount": 4000}).json()
    assert split["interest"] == 600 + loan["interest_pending"] or split["interest"] >= 600
    cash = _accounts(client)["Cash"]["balance"]
    after = _pay(client, loan["id"], 4000)
    assert after["repaid_total"] == 4000 and after["interest_unpaid"] == 0
    assert _accounts(client)["Cash"]["balance"] == cash + 4000

    st = client.get(f"/api/accounts/{loan['id']}/statement").json()
    kinds = [r["kind"] for r in reversed(st["rows"])]
    assert kinds[0] == "TRANSFER_IN" and kinds[-1] == "TRANSFER_OUT" and kinds.count("INCOME") >= 2
    pay = st["rows"][0]
    assert pay["loan_interest"] + pay["loan_principal"] == 4000 and pay["balance"] == after["balance"]
    assert st["loan"]["id"] == loan["id"] and st["closing_balance"] == after["balance"]

    # delete the payment: interest is worked out again as if it never happened
    back = client.delete(f"/api/transfers/{pay['id']}")
    assert back.status_code == 204
    again = client.get(f"/api/loans/{loan['id']}").json()
    assert again["repaid_total"] == 0 and again["interest_total"] == loan["interest_total"]

    # a back-dated payment changes the interest after it
    early = _months_ago(1)
    _pay(client, loan["id"], 5000, on=early)
    later = client.get(f"/api/loans/{loan['id']}").json()
    # ₹5,000 clears the ₹300 interest first, ₹5,300 is left: 3% of it is ₹159
    assert later["interest_total"] == 300 + 159


def test_overpayment_is_refused_and_paying_in_full_settles(client):
    loan = _make(client, direction="BORROWED", amount=3000, account="Cash", name="Meena")
    res = _pay(client, loan["id"], 3001, expect=422)
    assert res["code"] == "more_than_owed" and res["owed"] == 3000
    done = _pay(client, loan["id"], 3000)
    assert done["closed"] and done["close_kind"] == "SETTLED" and done["owed"] == 0
    assert _accounts(client)["Meena"]["closed"]
    assert client.get("/api/loans").json()["totals"]["open_count"] == 0
    # more money on it opens it again
    more = _pay(client, loan["id"], 500, kind="TOPUP")
    assert not more["closed"] and more["owed"] == 500


def test_same_person_same_terms_asks_then_tops_up(client):
    first = _make(client, rate=2)
    asked = _make(client, expect=409, rate=2, amount=1000)
    assert asked["code"] == "same_loan" and asked["loan_account_id"] == first["id"]
    topped = _make(client, rate=2, amount=1000, loan_account_id=first["id"])
    assert topped["id"] == first["id"] and topped["given_total"] == 6000
    separate = _make(client, rate=2, amount=1000, new_loan=True)
    assert separate["name"] == "Ravi 2" and separate["id"] != first["id"]
    # other terms are another loan, no question asked
    assert _make(client, rate=3, amount=100)["name"] == "Ravi 3"
    # a picked loan must be of the same kind
    wrong = _make(client, expect=422, direction="BORROWED", amount=10, loan_account_id=first["id"])
    assert wrong["code"] == "direction_mismatch"
    match = client.get("/api/loans/match", params={"direction": "LENT", "name": "ravi", "rate": 2}).json()
    assert match["id"] == first["id"]


def test_existing_loan_without_money_moving(client):
    worth, cash = _net_worth(client), _accounts(client)["Cash"]["balance"]
    loan = _make(client, account=None, direction="BORROWED", name="SBI home loan", amount=200000, rate=9, rate_period="YEAR")
    assert loan["balance"] == -200000 and loan["opening"] == 200000
    assert _accounts(client)["Cash"]["balance"] == cash and _net_worth(client) == worth - 200000
    st = client.get(f"/api/accounts/{loan['id']}/statement").json()
    assert st["rows"][-1]["kind"] == "OPENING" and st["rows"][-1]["amount"] == -200000
    edited = client.put(f"/api/loans/{loan['id']}", json={"name": "SBI home loan", "opening": 150000, "rate": 9,
                                                          "rate_period": "YEAR"}).json()
    assert edited["balance"] == -150000


def test_changing_the_rate_works_interest_out_again(client):
    loan = _make(client, amount=10000, on=_months_ago(2), rate=3)
    body = {"name": "Ravi", "rate": 1, "rate_period": "MONTH", "interest_kind": "SIMPLE"}
    assert client.put(f"/api/loans/{loan['id']}", json=body).json()["interest_total"] == 200
    body["interest_kind"] = "COMPOUND"
    body["rate"] = 10
    assert client.put(f"/api/loans/{loan['id']}", json=body).json()["interest_total"] == 2100


def test_close_writes_off_and_reopen_undoes(client):
    totals = client.get("/api/summary", params={"period": "all"}).json()
    loan = _make(client, amount=2000)
    closed = client.post(f"/api/loans/{loan['id']}/close", json={"date": TODAY.isoformat()}).json()
    assert closed["closed"] and closed["close_kind"] == "WRITTEN_OFF" and closed["balance"] == 0
    now = client.get("/api/summary", params={"period": "all"}).json()
    assert now["expense"] == totals["expense"] + 2000
    assert _pay(client, loan["id"], 10, kind="TOPUP", expect=409)["code"] == "loan_closed"
    opened = client.post(f"/api/loans/{loan['id']}/reopen").json()
    assert not opened["closed"] and opened["balance"] == 2000
    assert client.get("/api/summary", params={"period": "all"}).json()["expense"] == totals["expense"]


def test_delete_a_loan_puts_balances_back(client):
    before = {k: v["balance"] for k, v in _accounts(client).items()}
    loan = _make(client, amount=10000, on=_months_ago(1), rate=2)
    _pay(client, loan["id"], 3000)
    assert client.delete(f"/api/loans/{loan['id']}").status_code == 204
    assert {k: v["balance"] for k, v in _accounts(client).items()} == before
    assert client.get("/api/loans").json()["items"] == []


def test_loans_are_changed_on_their_own_page(client):
    loan = _make(client)
    res = client.put(f"/api/accounts/{loan['id']}", json={"name": "Ravi", "type": "LOAN"})
    assert res.status_code == 409 and res.json()["code"] == "use_loans"
    # a bank loan added from Accounts is a borrowed loan without interest
    bank = client.post("/api/accounts", json={"name": "Car loan", "type": "LOAN", "opening": 50000}).json()
    assert bank["balance"] == -50000 and bank["loan_direction"] == "BORROWED" and bank["is_owed"]
    assert any(item["id"] == bank["id"] for item in client.get("/api/loans").json()["items"])


def test_daily_job_adds_nothing_twice(client):
    from app import scheduler

    loan = _make(client, amount=10000, on=_months_ago(3), rate=1)
    count = len([e for e in _entries(client) if e["account_id"] == loan["id"]])
    assert count == 3
    scheduler.run_once()
    scheduler.run_once()
    assert len([e for e in _entries(client) if e["account_id"] == loan["id"]]) == count


def _join(owner, other, role):
    invite = owner.post(f"/api/books/{owner.book_id}/invites", json={"role": role}).json()
    other.post("/api/invites/accept", json={"code": invite["code"]})
    return {"X-Book-Id": str(owner.book_id)}


def test_roles_and_isolation(client, other):
    loan = _make(client)
    assert other.get("/api/loans").json()["items"] == []
    assert other.get(f"/api/loans/{loan['id']}").status_code == 404

    h = _join(client, other, "VIEWER")
    assert len(other.get("/api/loans", headers=h).json()["items"]) == 1
    assert other.post("/api/loans", json=_loan(client, name="Kumar"), headers=h).status_code == 403
    pay = {"amount": 100, "account_id": _accounts(client)["Cash"]["id"], "date": TODAY.isoformat()}
    assert other.post(f"/api/loans/{loan['id']}/payments", json=pay, headers=h).status_code == 403

    client.patch(f"/api/books/{client.book_id}/members/{other.user_id}", json={"role": "MEMBER"})
    edit = {"name": "Ravi K"}
    assert other.put(f"/api/loans/{loan['id']}", json=edit, headers=h).json()["code"] == "not_your_entry"
    assert other.delete(f"/api/loans/{loan['id']}", headers=h).status_code == 403
    assert other.post(f"/api/loans/{loan['id']}/payments", json=pay, headers=h).status_code == 201
    theirs = other.post("/api/loans", json=_loan(client, name="Kumar"), headers=h)
    assert theirs.status_code == 201
    assert other.delete(f"/api/loans/{theirs.json()['id']}", headers=h).status_code == 204


def test_sample_data_reset_clears_loans(client):
    _make(client)
    assert client.post("/api/admin/reset").status_code == 200
    assert client.get("/api/loans").json()["items"] == []


def test_statement_for_a_bank_account(client):
    acc = _accounts(client)
    st = client.get(f"/api/accounts/{acc['Cash']['id']}/statement").json()
    assert st["closing_balance"] == acc["Cash"]["balance"]
    assert st["rows"][0]["balance"] == acc["Cash"]["balance"]
    month = client.get(f"/api/accounts/{acc['Cash']['id']}/statement", params={"period": "month"}).json()
    assert round(month["opening_balance"] + month["money_in"] - month["money_out"], 2) == month["closing_balance"]


def test_adding_to_a_written_off_loan_on_the_form_reopens_it(client):
    loan = _make(client, direction="BORROWED", amount=3000, name="Shobu")
    client.post(f"/api/loans/{loan['id']}/close", json={"date": TODAY.isoformat()})
    body = _loan(client, direction="BORROWED", amount=1000, name="Shobu", loan_account_id=loan["id"])
    res = client.post("/api/loans", json=body)
    assert res.status_code == 201, res.text
    out = res.json()
    assert not out["closed"] and out["close_kind"] is None and out["owed"] == 4000
    # still one Shobu, listed with the accounts
    assert [a["name"] for a in client.get("/api/accounts").json() if a["type"] == "LOAN"] == ["Shobu"]


def _category_key(book_session, category_id):
    from app.models import Category

    return book_session.get(Category, category_id).key


def test_loan_interest_and_write_offs_have_their_own_categories(client, book_session):
    paid = _make(client, direction="BORROWED", amount=10000, account="Cash", name="Meena", on=_months_ago(2), rate=3)
    got = _make(client, amount=10000, name="Ravi", on=_months_ago(2), rate=3)
    lost = _make(client, amount=2000, name="Kumar")
    client.post(f"/api/loans/{lost['id']}/close", json={"date": TODAY.isoformat()})
    keys = {(e["account_id"], _category_key(book_session, e["category_id"])) for e in _entries(client) if e["auto"]}
    assert keys == {(paid["id"], "interest_paid"), (got["id"], "interest"), (lost["id"], "other_expenses")}


def test_a_book_without_interest_paid_gets_it(client, book_session):
    from sqlalchemy import delete

    from app.models import Category

    book_session.execute(delete(Category).where(Category.key == "interest_paid"))
    book_session.commit()
    loan = _make(client, direction="BORROWED", amount=10000, account="Cash", name="Meena", on=_months_ago(1), rate=3)
    rows = [e for e in _entries(client) if e["account_id"] == loan["id"]]
    assert rows and {_category_key(book_session, e["category_id"]) for e in rows} == {"interest_paid"}


def test_interest_filed_elsewhere_is_moved_at_startup(client, book_session):
    from sqlalchemy import select, update

    from app import db as database
    from app.models import Category, Transaction

    loan = _make(client, direction="BORROWED", amount=10000, account="Cash", name="Meena", on=_months_ago(2), rate=3)
    food = book_session.scalar(select(Category.id).where(Category.key == "food_dining"))
    book_session.execute(update(Transaction).where(Transaction.account_id == loan["id"]).values(category_id=food))
    book_session.commit()
    database._refile_loan_rows()
    rows = [e for e in _entries(client) if e["account_id"] == loan["id"]]
    assert len(rows) == 2 and {_category_key(book_session, e["category_id"]) for e in rows} == {"interest_paid"}


def test_older_books_get_the_interest_paid_category(client, book_session):
    from sqlalchemy import delete, select

    from app import db as database
    from app.models import Category

    book_session.execute(delete(Category).where(Category.key == "interest_paid"))
    book_session.commit()
    database._add_new_categories()
    database._add_new_categories()  # a second start adds nothing more
    keys = [c["key"] for c in client.get("/api/meta").json()["categories"]]
    assert keys.count("interest_paid") == 1
