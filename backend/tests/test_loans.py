"""Loans with people: interest, repayments, overdue, and what the totals count."""

from datetime import date, timedelta

from app import loans as loan_math
from app.models import Loan, LoanDirection, LoanRepayment, RatePeriod
from tests.test_roles import _join

TODAY = date.today()


def _accounts(c):
    return {a["name"]: a for a in c.get("/api/accounts").json()}


def _loan(c, direction="LENT", amount=5000, account="Canara Bank", days_ago=0, **over):
    return {"direction": direction, "person": "Ravi", "amount": amount, "account_id": _accounts(c)[account]["id"],
            "date": (TODAY - timedelta(days=days_ago)).isoformat(), **over}


def _repay(c, loan_id, amount, account="Cash", on=TODAY, expect=201):
    res = c.post(f"/api/loans/{loan_id}/repayments",
                 json={"amount": amount, "account_id": _accounts(c)[account]["id"], "date": on.isoformat()})
    assert res.status_code == expect, res.text
    return res.json()


# --- the maths ---------------------------------------------------------------


def _plain(**kw):
    base = dict(direction=LoanDirection.LENT, person_name="R", principal_paise=50_000_00, start_date=date(2026, 6, 1),
                account_id=1, rate_bp=200, rate_period=RatePeriod.MONTH, due_date=None)
    return Loan(**{**base, **kw})


def test_worked_example_from_the_notes():
    # ₹50,000 at 2% a month for 6 months = ₹6,000 simple interest, ₹56,000 due
    now = loan_math.state(_plain(), date(2026, 12, 1), [])
    assert (now.interest_due, now.total_due) == (6_000_00, 56_000_00)


def test_leftover_days_and_yearly_rate():
    assert loan_math.state(_plain(), date(2026, 7, 16), []).interest_due == 1_500_00  # 1 month + 15/30
    yearly = _plain(rate_bp=1200, rate_period=RatePeriod.YEAR)
    assert loan_math.state(yearly, date(2027, 6, 1), []).interest_due == 6_000_00  # 365 days
    assert loan_math.state(_plain(rate_bp=0), date(2030, 1, 1), []).interest_due == 0


def test_interest_first_then_interest_runs_on_what_is_left():
    loan = _plain()
    interest, principal, _ = loan_math.split(loan, 21_000_00, date(2026, 7, 1), [])
    assert (interest, principal) == (1_000_00, 20_000_00)
    paid = [LoanRepayment(date=date(2026, 7, 1), amount_paise=21_000_00, principal_paise=principal, interest_paise=interest)]
    now = loan_math.state(loan, date(2026, 8, 1), paid)
    assert (now.principal_left, now.interest_due, now.repaid) == (30_000_00, 600_00, 21_000_00)
    # a payment smaller than the interest leaves interest unpaid, which does not earn interest
    small = [LoanRepayment(date=date(2026, 7, 1), amount_paise=400_00, principal_paise=0, interest_paise=400_00)]
    assert loan_math.state(loan, date(2026, 8, 1), small).interest_due == 1_600_00


def test_overdue_needs_a_passed_date_and_money_owed():
    loan = _plain(rate_bp=0, due_date=date(2026, 7, 1))
    assert not loan_math.state(loan, date(2026, 7, 1), []).overdue
    late = loan_math.state(loan, date(2026, 7, 4), [])
    assert late.overdue and late.days_overdue == 3
    done = [LoanRepayment(date=date(2026, 6, 20), amount_paise=50_000_00, principal_paise=50_000_00, interest_paise=0)]
    assert not loan_math.state(loan, date(2026, 7, 4), done).overdue


# --- through the API ---------------------------------------------------------


def test_lending_moves_the_balance_but_is_not_spending(client):
    before, totals = _accounts(client), client.get("/api/summary").json()
    made = client.post("/api/loans", json=_loan(client, due_date=TODAY.isoformat(), note="for fees"))
    assert made.status_code == 201, made.text
    loan = made.json()
    assert (loan["principal_left"], loan["total_due"], loan["overdue"], loan["closed"]) == (5000, 5000, False, False)
    assert _accounts(client)["Canara Bank"]["balance"] == before["Canara Bank"]["balance"] - 5000
    now = client.get("/api/summary").json()
    assert (now["income"], now["expense"]) == (totals["income"], totals["expense"])
    assert now["loans"] == {"lent": 5000, "borrowed": 0, "overdue_count": 0, "open_count": 1}


def test_borrowing_adds_money_and_repaying_takes_it(client):
    before = _accounts(client)["Cash"]["balance"]
    loan = client.post("/api/loans", json=_loan(client, "BORROWED", 3000, "Cash", person="Meena")).json()
    assert _accounts(client)["Cash"]["balance"] == before + 3000
    after = _repay(client, loan["id"], 3000)
    assert after["closed"] and after["total_due"] == 0 and after["repaid"] == 3000
    assert _accounts(client)["Cash"]["balance"] == before
    assert client.get("/api/loans").json()["totals"]["open_count"] == 0


def test_repayment_with_interest_counts_only_the_interest_as_income(client):
    totals = client.get("/api/summary", params={"period": "all"}).json()
    cash = _accounts(client)["Cash"]["balance"]
    loan = client.post("/api/loans", json=_loan(client, amount=10000, days_ago=60, rate=3, rate_period="MONTH")).json()
    assert loan["interest_due"] > 0 and loan["total_due"] == 10000 + loan["interest_due"]
    due = loan["interest_due"]

    split = client.get(f"/api/loans/{loan['id']}/split", params={"amount": 4000}).json()
    assert split == {"amount": 4000, "interest": due, "principal": 4000 - due, "left_after": 6000 + due,
                     "total_due": 10000 + due}
    after = _repay(client, loan["id"], 4000)
    rep = after["repayments"][0]
    assert (rep["interest"], rep["principal"], rep["is_latest"]) == (due, 4000 - due, True)
    assert after["principal_left"] == 6000 + due and after["interest_due"] == 0

    assert _accounts(client)["Cash"]["balance"] == cash + 4000
    now = client.get("/api/summary", params={"period": "all"}).json()
    assert now["income"] == totals["income"] + due and now["expense"] == totals["expense"]

    # the interest entry belongs to the repayment
    entry = next(e for e in client.get("/api/transactions", params={"period": "all"}).json()["items"]
                 if e["note"] == "Interest: Ravi")
    assert entry["type"] == "INCOME" and entry["amount"] == due
    for res in (client.delete(f"/api/transactions/{entry['id']}"),
                client.put(f"/api/transactions/{entry['id']}", json={**entry, "amount": 1})):
        assert res.status_code == 409 and res.json()["code"] == "loan_interest"

    # deleting the repayment takes the interest entry with it
    back = client.delete(f"/api/loans/{loan['id']}/repayments/{rep['id']}").json()
    assert back["repaid"] == 0 and back["interest_due"] == due
    assert client.get("/api/summary", params={"period": "all"}).json()["income"] == totals["income"]
    assert _accounts(client)["Cash"]["balance"] == cash


def test_interest_paid_on_borrowed_money_is_an_expense(client):
    totals = client.get("/api/summary", params={"period": "all"}).json()
    loan = client.post("/api/loans", json=_loan(client, "BORROWED", 10000, days_ago=30, rate=12, rate_period="YEAR")).json()
    due = loan["interest_due"]
    assert due > 0
    _repay(client, loan["id"], 1000, account="Canara Bank")
    now = client.get("/api/summary", params={"period": "all"}).json()
    assert now["expense"] == totals["expense"] + due and now["income"] == totals["income"]


def test_more_than_owed_is_refused_and_full_payment_closes(client):
    loan = client.post("/api/loans", json=_loan(client)).json()
    res = client.post(f"/api/loans/{loan['id']}/repayments",
                      json={"amount": 5001, "account_id": loan["account_id"], "date": TODAY.isoformat()})
    assert res.status_code == 422 and res.json()["code"] == "more_than_outstanding" and res.json()["total_due"] == 5000
    _repay(client, loan["id"], 2000)
    closed = _repay(client, loan["id"], 3000)
    assert closed["closed"] and [r["is_latest"] for r in closed["repayments"]] == [True, False]
    listed = client.get("/api/loans").json()
    assert listed["items"][0]["closed"] and listed["totals"]["lent"] == 0

    first = closed["repayments"][1]["id"]
    res = client.delete(f"/api/loans/{loan['id']}/repayments/{first}")
    assert res.status_code == 409 and res.json()["code"] == "not_latest"
    reopened = client.delete(f"/api/loans/{loan['id']}/repayments/{closed['repayments'][0]['id']}").json()
    assert not reopened["closed"] and reopened["principal_left"] == 3000


def test_edit_the_latest_repayment(client):
    loan = client.post("/api/loans", json=_loan(client)).json()
    rep = _repay(client, loan["id"], 2000)["repayments"][0]
    res = client.put(f"/api/loans/{loan['id']}/repayments/{rep['id']}",
                     json={"amount": 5000, "account_id": rep["account_id"], "date": TODAY.isoformat()})
    assert res.status_code == 200 and res.json()["closed"] and res.json()["repaid"] == 5000


def test_loan_is_fixed_once_it_has_repayments(client):
    body = _loan(client)
    loan = client.post("/api/loans", json=body).json()
    assert client.put(f"/api/loans/{loan['id']}", json={**body, "amount": 6000}).json()["amount"] == 6000
    _repay(client, loan["id"], 100)
    res = client.put(f"/api/loans/{loan['id']}", json={**body, "amount": 7000})
    assert res.status_code == 409 and res.json()["code"] == "loan_has_repayments"
    ok = client.put(f"/api/loans/{loan['id']}", json={**body, "amount": 6000, "person": "Ravi K", "note": "x"})
    assert ok.status_code == 200 and ok.json()["person"] == "Ravi K"


def test_dates_and_balance_are_checked(client):
    tomorrow = (TODAY + timedelta(days=1)).isoformat()
    assert client.post("/api/loans", json={**_loan(client), "date": tomorrow}).json()["code"] == "future_date"
    res = client.post("/api/loans", json=_loan(client, due_date=(TODAY - timedelta(days=1)).isoformat()))
    assert res.json()["code"] == "due_before_start" and res.json()["field"] == "due_date"
    have = _accounts(client)["Cash"]["balance"]
    assert client.post("/api/loans", json=_loan(client, amount=have + 1, account="Cash")).json()["code"] == "not_enough_balance"
    loan = client.post("/api/loans", json=_loan(client, days_ago=5)).json()
    _repay(client, loan["id"], 100, on=TODAY - timedelta(days=2))
    _repay(client, loan["id"], 100, on=TODAY - timedelta(days=3), expect=422)


def test_overdue_shows_in_the_list_and_summary(client):
    due = (TODAY - timedelta(days=3)).isoformat()
    loan = client.post("/api/loans", json=_loan(client, days_ago=10, due_date=due)).json()
    assert loan["overdue"] and loan["days_overdue"] == 3
    assert client.get("/api/summary").json()["loans"]["overdue_count"] == 1


def test_delete_a_loan_with_repayments(client):
    before = _accounts(client)
    totals = client.get("/api/summary", params={"period": "all"}).json()
    loan = client.post("/api/loans", json=_loan(client, days_ago=40, rate=2)).json()
    _repay(client, loan["id"], 1000)
    acc = _accounts(client)["Canara Bank"]["id"]
    assert client.delete(f"/api/accounts/{acc}").json()["code"] == "account_in_use"
    assert client.delete(f"/api/loans/{loan['id']}").status_code == 204
    after = _accounts(client)
    assert {k: v["balance"] for k, v in after.items()} == {k: v["balance"] for k, v in before.items()}
    assert client.get("/api/summary", params={"period": "all"}).json()["income"] == totals["income"]
    assert client.get("/api/loans").json()["items"] == []


def test_roles_and_isolation(client, other):
    loan = client.post("/api/loans", json=_loan(client)).json()
    assert other.get("/api/loans").json()["items"] == []
    assert other.get(f"/api/loans/{loan['id']}").status_code == 404

    h = _join(client, other, "VIEWER")
    assert len(other.get("/api/loans", headers=h).json()["items"]) == 1
    assert other.post("/api/loans", json=_loan(client), headers=h).status_code == 403
    repay = {"amount": 100, "account_id": loan["account_id"], "date": TODAY.isoformat()}
    assert other.post(f"/api/loans/{loan['id']}/repayments", json=repay, headers=h).status_code == 403

    client.patch(f"/api/books/{client.book_id}/members/{other.user_id}", json={"role": "MEMBER"})
    assert other.put(f"/api/loans/{loan['id']}", json=_loan(client), headers=h).json()["code"] == "not_your_entry"
    assert other.delete(f"/api/loans/{loan['id']}", headers=h).status_code == 403
    added = other.post(f"/api/loans/{loan['id']}/repayments", json=repay, headers=h)
    assert added.status_code == 201 and added.json()["repayments"][0]["created_by"]["id"] == other.user_id
    theirs = other.post("/api/loans", json=_loan(client, person="Kumar"), headers=h)
    assert theirs.status_code == 201
    assert other.delete(f"/api/loans/{theirs.json()['id']}", headers=h).status_code == 204


def test_sample_data_reset_clears_loans_and_transfers(client):
    client.post("/api/loans", json=_loan(client))
    acc = _accounts(client)
    client.post("/api/transfers", json={"amount": 10, "from_account_id": acc["Cash"]["id"],
                                        "to_account_id": acc["Canara Bank"]["id"], "date": TODAY.isoformat()})
    assert client.post("/api/admin/reset").status_code == 200
    assert client.get("/api/loans").json()["items"] == []
    assert client.get("/api/transfers", params={"period": "all"}).json()["count"] == 0
