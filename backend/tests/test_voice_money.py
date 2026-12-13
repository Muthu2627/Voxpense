"""Voice for loans, payments, transfers, statements, books and sharing (POST /api/ai).

The reply plans the change (confirm + op "call"); "yes" is the app calling `call`. These
tests do the same: run the planned call through the API, then check the books.
"""

from datetime import date

from tests.test_loans import _accounts, _join, _make

TODAY = date.today()


def _ai(c, text, lang="en", headers=None):
    res = c.post("/api/ai", json={"text": text, "mode": "speech", "lang": lang}, headers=headers or {})
    assert res.status_code == 200, res.text
    return res.json()


def _yes(c, out, expect=(200, 201, 204)):
    """What the app does when the person says yes to a planned call."""
    assert out["action"] == "confirm" and out["op"] == "call", out
    call = out["call"]
    res = c.request(call["method"], "/api" + call["path"], json=call["body"])
    assert res.status_code in expect, res.text
    return res.json() if res.content else None


def _loan_named(c, name):
    return next(x for x in c.get("/api/loans").json()["items"] if x["name"] == name)


def test_lend_by_voice_then_more_then_payment(client):
    out = _ai(client, "lent 5000 to Suresh from Canara bank at 2% a month")
    assert "Lend five thousand rupees to Suresh from Canara Bank at 2% a month" in out["speak_text"]
    assert out["call"]["body"]["rate"] == 2 and out["call"]["body"]["direction"] == "LENT"
    _yes(client, out)
    suresh = _loan_named(client, "Suresh")
    assert suresh["owed"] == 5000

    # the same person again: the existing loan is used, no question about it
    out = _ai(client, "lent 2000 more to Suresh from cash")
    assert out["call"]["body"]["loan_account_id"] == suresh["id"]
    assert "Add two thousand rupees to Suresh's loan" in out["speak_text"]
    _yes(client, out)
    assert _loan_named(client, "Suresh")["owed"] == 7000

    out = _ai(client, "Suresh returned 3000 in cash")
    assert out["call"]["path"] == f"/loans/{suresh['id']}/payments"
    assert "Left after this: four thousand rupees" in out["speak_text"]
    _yes(client, out)
    assert _loan_named(client, "Suresh")["owed"] == 4000

    out = _ai(client, "how much does Suresh owe me")
    assert out["action"] == "info" and out["speak_text"] == "Suresh owes you four thousand rupees."
    assert out["links"][0]["to"] == f"/accounts/loans/{suresh['id']}"


def test_tamil_borrow_payment_and_question(client):
    out = _ai(client, "குமார் கிட்ட 20000 கடன் வாங்கினேன்", lang="ta")
    assert out["call"]["body"]["direction"] == "BORROWED" and out["call"]["body"]["name"] == "குமார்"
    assert "கடன் வாங்கி" in out["speak_text"]
    _yes(client, out)
    kumar = _loan_named(client, "குமார்")
    out = _ai(client, "குமாருக்கு 5000 திருப்பி கொடுத்தேன்", lang="ta")
    assert out["call"]["path"] == f"/loans/{kumar['id']}/payments"
    _yes(client, out)
    out = _ai(client, "குமாருக்கு நான் எவ்வளவு கொடுக்கணும்", lang="ta")
    assert out["action"] == "info" and "பதினைந்து ஆயிரம்" in out["speak_text"]


def test_payment_more_than_owed_is_not_offered(client):
    loan = _make(client, amount=1000)
    out = _ai(client, "Ravi returned 5000")
    assert out["action"] == "info" and "only one thousand rupees owed" in out["speak_text"]
    assert _loan_named(client, "Ravi")["id"] == loan["id"]


def test_close_reopen_delete_by_voice(client):
    loan = _make(client, amount=1000)
    out = _ai(client, "write off Ravi's loan")
    assert "will be written off as an expense" in out["speak_text"]
    _yes(client, out)
    assert _loan_named(client, "Ravi")["closed"]
    out = _ai(client, "reopen Ravi loan")
    _yes(client, out)
    assert not _loan_named(client, "Ravi")["closed"]
    out = _ai(client, "delete Ravi loan")
    assert "can't be undone" in out["speak_text"]
    _yes(client, out)
    assert all(x["id"] != loan["id"] for x in client.get("/api/loans").json()["items"])


def test_change_rate_by_voice(client):
    _make(client, amount=10000)
    out = _ai(client, "change Ravi loan interest to 1.5% a month")
    assert out["call"]["method"] == "PUT" and out["call"]["body"]["rate"] == 1.5
    _yes(client, out)
    assert _loan_named(client, "Ravi")["rate"] == 1.5


def test_missing_details_are_asked_for_by_voice(client):
    # (the turns after the question are in test_voice_money_followups.py)
    out = _ai(client, "lent money to Ravi")
    assert out["action"] == "ask" and out["missing"] == "amount"
    assert out["money"]["kind"] == "loan_new"
    assert out["money"]["args"]["direction"] == "LENT" and out["money"]["args"]["name"] == "Ravi"
    out = _ai(client, "new loan 5000")
    assert out["action"] == "ask" and out["missing"] == "loan_name" and out["money"]["args"]["amount"] == 5000


def test_loan_summaries(client):
    _make(client, amount=4000)
    _make(client, direction="BORROWED", amount=1500, name="Meena")
    assert _ai(client, "who owes me money")["speak_text"].startswith("Your open loans: Ravi")
    out = _ai(client, "how much do I owe")
    assert out["speak_text"] == "You owe one thousand five hundred rupees on 1 loans."
    out = _ai(client, "how many loans do I have")
    assert out["speak_text"] == "You have 2 open loans: 1 given and 1 taken."
    out = _ai(client, "how much interest did I pay on loans")
    assert out["speak_text"] == "You have paid zero rupees interest on loans."


def test_transfers_statement_net_worth(client):
    acc = _accounts(client)
    out = _ai(client, "withdrew 1000 from ATM")
    assert out["call"]["body"]["from_account_id"] == acc["Canara Bank"]["id"]
    assert out["call"]["body"]["to_account_id"] == acc["Cash"]["id"]
    _yes(client, out)
    assert _accounts(client)["Cash"]["balance"] == acc["Cash"]["balance"] + 1000
    out = _ai(client, "how much did I transfer this month")
    assert out["speak_text"].startswith("1 transfers this month")
    out = _ai(client, "show statement of canara bank")
    assert out["action"] == "info" and out["links"][0]["to"] == f"/accounts/{acc['Canara Bank']['id']}"
    out = _ai(client, "what is my net worth")
    assert out["speak_text"].startswith("Your net worth is")


def test_books_and_sharing(client):
    out = _ai(client, "which book am i in")
    assert out["action"] == "info" and "as an owner" in out["speak_text"]
    out = _ai(client, "create a new book")
    assert out["action"] == "control" and out["target"] == "/settings/books"
    out = _ai(client, "how do I share my book with my wife")
    assert out["target"] == "/settings/family"
    out = _ai(client, "who are the members in my book")
    assert out["speak_text"].startswith("1 people in")
    out = _ai(client, "what is my role")
    assert out["speak_text"].startswith("You're an owner of")
    book = client.post("/api/books", json={"name": "Amma book"}).json()
    out = _ai(client, "switch to amma book")
    assert out["intent"] == "switch_book", out


def test_viewer_cannot_plan_changes(client, other):
    _make(client, amount=1000)
    headers = _join(client, other, "VIEWER")
    out = _ai(other, "Ravi returned 500", headers=headers)
    assert out["action"] == "error" and out["error_code"] == "read_only"
    out = _ai(other, "how much does Ravi owe", headers=headers)
    assert out["action"] == "info"
    out = _ai(other, "how do I invite my son", headers=headers)
    assert "Only an owner can invite" in out["speak_text"]


def test_normal_entries_are_not_taken(client):
    for text in ("lunch 200 cash", "bought a book 300", "FD interest 500 received", "home rent 5000", "paid EMI 5000"):
        out = _ai(client, text)
        assert out.get("op") != "call" and out["action"] != "info", (text, out)
