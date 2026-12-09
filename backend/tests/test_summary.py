from datetime import date, timedelta

from app.seed import EXPENSES

TODAY = date.today()


def test_summary_matches_transactions_totals(client):
    summary = client.get("/api/summary").json()
    entries = client.get("/api/transactions").json()
    assert summary["range"] == entries["range"]
    assert summary["income"] == entries["totals"]["income"]
    assert summary["expense"] == entries["totals"]["expense"]
    assert summary["left"] == entries["totals"]["net"]


def test_spend_tables_sum_to_expense_and_shares_to_100(client):
    s = client.get("/api/summary", params={"period": "all"}).json()
    for table in ("by_category", "by_account"):
        rows = s[table]
        assert sum(r["amount"] for r in rows) == s["expense"]
        assert abs(sum(r["share"] for r in rows) - 100) < 0.5
        assert [r["amount"] for r in rows] == sorted((r["amount"] for r in rows), reverse=True)
        assert all(r["amount"] > 0 for r in rows)


def test_by_category_only_counts_expenses(client):
    meta = client.get("/api/meta").json()
    income_ids = {c["id"] for c in meta["categories"] if c["kind"] == "INCOME"}
    s = client.get("/api/summary", params={"period": "all"}).json()
    assert not {r["id"] for r in s["by_category"]} & income_ids
    groceries = next(c["id"] for c in meta["categories"] if c["name"] == "Groceries")
    assert s["by_category"][0]["id"] == groceries  # biggest spend in the seed
    assert s["by_category"][0]["amount"] == sum(r for _, c, r, *_ in EXPENSES if c == "groceries")


def test_balances_match_accounts_endpoint(client):
    s = client.get("/api/summary").json()
    accounts = client.get("/api/accounts").json()
    assert s["balances"] == [
        {"account_id": a["id"], "balance": a["balance"], "is_owed": a["is_owed"],
         "due_date": a["due_date"], "overdue": a["overdue"]}
        for a in accounts
    ]


def test_recent_is_eight_newest_regardless_of_period(client):
    s = client.get("/api/summary", params={"period": "today"}).json()
    assert len(s["recent"]) == 8
    dates = [r["date"] for r in s["recent"]]
    assert dates == sorted(dates, reverse=True)
    assert s["recent"][0]["date"] == TODAY.isoformat()
    assert s["recent"][-1]["date"] < TODAY.isoformat()  # reaches past today


def test_period_today_and_custom(client):
    today = client.get("/api/summary", params={"period": "today"}).json()
    assert today["expense"] == sum(r for d, _, r, *_ in EXPENSES if d == 0)
    assert today["income"] == 0 and today["left"] == -today["expense"]

    start = (TODAY - timedelta(days=13)).isoformat()
    custom = client.get("/api/summary", params={"from": start, "to": TODAY.isoformat()}).json()
    assert custom["expense"] == sum(r for _, _, r, *_ in EXPENSES)


def test_empty_period_has_no_rows_and_zero_shares(client):
    far = (TODAY - timedelta(days=400)).isoformat()
    s = client.get("/api/summary", params={"from": far, "to": far}).json()
    assert s["expense"] == 0 and s["income"] == 0 and s["left"] == 0
    assert s["by_category"] == [] and s["by_account"] == []
    assert len(s["balances"]) == 3  # balances are not period-bound


def test_summary_reflects_a_new_entry(client):
    meta = client.get("/api/meta").json()
    cash = next(a["id"] for a in meta["accounts"] if a["name"] == "Cash")
    petrol = next(c["id"] for c in meta["categories"] if c["name"] == "Fuel")
    before = client.get("/api/summary", params={"period": "today"}).json()
    client.post("/api/transactions", json={"type": "EXPENSE", "amount": 500, "account_id": cash, "category_id": petrol,
                                           "date": TODAY.isoformat()})
    after = client.get("/api/summary", params={"period": "today"}).json()
    assert after["expense"] == before["expense"] + 500
    assert after["recent"][0]["amount"] == 500
    assert next(r for r in after["by_category"] if r["id"] == petrol)["amount"] == 500


def test_unknown_period_is_422(client):
    res = client.get("/api/summary", params={"period": "quarter"})
    assert res.status_code == 422 and res.json()["field"] == "period"


def test_median_amount_helper(client):
    import os

    os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
    from app import db as database
    from app.ledger import DEFAULT_USUAL_PAISE, median_amount_paise
    from app.models import Category

    with database.use_book(database.SessionLocal(), client.book_id, client.user_id) as session:
        ids = {c.name: c.id for c in session.query(Category).all()}
        assert median_amount_paise(session, ids["Milk & dairy"]) == 30_00
        assert median_amount_paise(session, ids["Salary"]) == DEFAULT_USUAL_PAISE  # no entries
