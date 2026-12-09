"""Transfers between accounts: balances move, totals don't."""

from datetime import date

from tests.test_roles import _join

TODAY = date.today().isoformat()


def _accounts(c, headers=None):
    return {a["name"]: a for a in c.get("/api/accounts", headers=headers).json()}


def _body(c, frm="Canara Bank", to="Cash", amount=2000, **over):
    acc = _accounts(c)
    return {"amount": amount, "from_account_id": acc[frm]["id"], "to_account_id": acc[to]["id"], "date": TODAY, **over}


def test_transfer_moves_both_balances_and_no_totals(client):
    before, totals = _accounts(client), client.get("/api/summary").json()
    made = client.post("/api/transfers", json=_body(client, note=" ATM "))
    assert made.status_code == 201, made.text
    assert made.json()["note"] == "ATM" and made.json()["created_by"]["id"] == client.user_id
    after, now = _accounts(client), client.get("/api/summary").json()
    assert after["Canara Bank"]["balance"] == before["Canara Bank"]["balance"] - 2000
    assert after["Cash"]["balance"] == before["Cash"]["balance"] + 2000
    assert (now["income"], now["expense"]) == (totals["income"], totals["expense"])
    assert client.get("/api/transactions", params={"period": "all"}).json()["count"] == \
        client.get("/api/transactions", params={"period": "all"}).json()["count"]

    listed = client.get("/api/transfers", params={"period": "all"}).json()
    assert listed["count"] == 1 and listed["items"][0]["id"] == made.json()["id"]
    cash_id = after["Cash"]["id"]
    assert client.get("/api/transfers", params={"period": "all", "account_id": cash_id}).json()["count"] == 1
    assert client.get("/api/transfers", params={"period": "all", "account_id": after["HDFC Card"]["id"]}).json()["count"] == 0


def test_edit_and_delete_put_balances_back(client):
    before = _accounts(client)
    tid = client.post("/api/transfers", json=_body(client)).json()["id"]
    assert client.put(f"/api/transfers/{tid}", json=_body(client, amount=500)).status_code == 200
    assert _accounts(client)["Cash"]["balance"] == before["Cash"]["balance"] + 500
    assert client.get(f"/api/transfers/{tid}").json()["amount"] == 500
    assert client.delete(f"/api/transfers/{tid}").status_code == 204
    after = _accounts(client)
    assert after["Cash"]["balance"] == before["Cash"]["balance"]
    assert after["Canara Bank"]["balance"] == before["Canara Bank"]["balance"]


def test_same_account_and_unknown_account_are_refused(client):
    res = client.post("/api/transfers", json=_body(client, to="Canara Bank"))
    assert res.status_code == 422 and res.json()["code"] == "same_account"
    bad = {**_body(client), "to_account_id": 9999}
    res = client.post("/api/transfers", json=bad)
    assert res.status_code == 422 and res.json()["code"] == "unknown_account" and res.json()["field"] == "to_account_id"


def test_cannot_take_an_account_below_zero(client):
    have = _accounts(client)["Cash"]["balance"]
    res = client.post("/api/transfers", json=_body(client, frm="Cash", to="Canara Bank", amount=have + 1))
    assert res.status_code == 422 and res.json()["code"] == "not_enough_balance"
    assert client.post("/api/transfers", json=_body(client, frm="Cash", to="Canara Bank", amount=have)).status_code == 201


def test_paying_a_card_reduces_what_is_due_but_not_past_zero(client):
    due = -_accounts(client)["HDFC Card"]["balance"]
    assert due > 0
    res = client.post("/api/transfers", json=_body(client, to="HDFC Card", amount=due + 1))
    assert res.status_code == 422 and res.json()["code"] == "more_than_due"
    assert client.post("/api/transfers", json=_body(client, to="HDFC Card", amount=due)).status_code == 201
    assert _accounts(client)["HDFC Card"]["balance"] == 0


def test_account_with_a_transfer_cannot_be_deleted(client):
    client.post("/api/accounts", json={"name": "Wallet", "type": "CASH"})
    client.post("/api/transfers", json=_body(client, to="Wallet", amount=100))
    wallet = _accounts(client)["Wallet"]["id"]
    res = client.delete(f"/api/accounts/{wallet}")
    assert res.status_code == 409 and res.json()["code"] == "account_in_use" and res.json()["entry_count"] == 1


def test_roles(client, other):
    mine = client.post("/api/transfers", json=_body(client)).json()["id"]
    h = _join(client, other, "VIEWER")
    assert other.get("/api/transfers", params={"period": "all"}, headers=h).json()["count"] == 1
    assert other.post("/api/transfers", json=_body(client), headers=h).status_code == 403
    client.patch(f"/api/books/{client.book_id}/members/{other.user_id}", json={"role": "MEMBER"})
    theirs = other.post("/api/transfers", json=_body(client, amount=10), headers=h)
    assert theirs.status_code == 201
    res = other.put(f"/api/transfers/{mine}", json=_body(client, amount=1), headers=h)
    assert res.status_code == 403 and res.json()["code"] == "not_your_entry"
    assert other.delete(f"/api/transfers/{mine}", headers=h).status_code == 403
    assert other.delete(f"/api/transfers/{theirs.json()['id']}", headers=h).status_code == 204
    assert client.delete(f"/api/transfers/{theirs.json()['id']}").status_code == 404


def test_another_book_sees_nothing(client, other):
    tid = client.post("/api/transfers", json=_body(client)).json()["id"]
    assert other.get("/api/transfers", params={"period": "all"}).json()["count"] == 0
    assert other.get(f"/api/transfers/{tid}").status_code == 404
    res = other.post("/api/transfers", json=_body(client))  # this book's account ids
    assert res.status_code == 422 and res.json()["code"] == "unknown_account"
