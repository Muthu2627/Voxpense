"""Loans and transfers built over several turns by voice, and Gemini's loan / transfer / book tools.

A detail that can't be guessed (who, how much, which loan, which account) is asked for;
the draft travels back as `money`. What has a default (the account, the date, no interest,
lent rather than borrowed) is filled in and said in the confirm.
"""

from datetime import date

from app.ai.engine import AccountRef, CategoryRef, ChainUnderstander, Context, ToolCall
from app.ai.gemini import TOOLS, ModelFailed, build_instruction, to_tool_call
from app.ai.money_talk import BookRef, LoanRef
from app.ai.parser import RuleBasedParser
from app.routers import ai_money
from tests.test_loans import _accounts, _make
from tests.test_voice_money import _ai, _loan_named, _yes

TODAY = date.today()


def _more(c, out, text, pick=None, lang="en"):
    """The next turn: what the app sends after an ask or a confirm about a loan or transfer."""
    body = {"text": text, "mode": "speech", "lang": lang, "request_id": out["request_id"], "money": out["money"]}
    if pick:
        body["pick"] = pick
    res = c.post("/api/ai", json=body)
    assert res.status_code == 200, res.text
    return res.json()


# --- a new loan ----------------------------------------------------------------------------


def test_new_loan_asks_who_then_how_much_then_confirms_the_defaults(client):
    out = _ai(client, "I gave a loan")
    assert out["action"] == "ask" and out["missing"] == "loan_name", out
    assert out["speak_text"] == "Who did you lend it to?"
    out = _more(client, out, "Suresh")
    assert out["action"] == "ask" and out["missing"] == "amount"
    assert out["speak_text"] == "How much did you lend Suresh?"
    out = _more(client, out, "2000")
    assert out["action"] == "confirm" and out["op"] == "call"
    # the account and the interest were never said: both defaults are read out
    assert out["speak_text"] == ("Lend two thousand rupees to Suresh from Cash (your default account), "
                                 "with no interest? Say yes to save.")
    body = out["call"]["body"]
    assert body["account_id"] == _accounts(client)["Cash"]["id"] and body["rate"] == 0 and body["date"] == TODAY.isoformat()
    _yes(client, out)
    assert _loan_named(client, "Suresh")["owed"] == 2000


def test_an_account_without_enough_money_is_not_offered(client):
    acc = _accounts(client)
    cash = acc["Cash"]["balance"]
    out = _ai(client, f"lent {cash + 500} to Suresh")  # no account said: Cash, which has less
    assert out["action"] == "ask" and out["missing"] == "account", out
    assert "Cash has only" in out["speak_text"] and out["speak_text"].endswith("Which account?")
    assert all(o["id"] != acc["Cash"]["id"] for o in out["options"])
    out = _more(client, out, "Canara Bank", pick={"field": "account", "id": acc["Canara Bank"]["id"]})
    assert out["action"] == "confirm" and out["call"]["body"]["account_id"] == acc["Canara Bank"]["id"]


def test_amount_missing_is_asked_not_sent_to_the_form(client):
    out = _ai(client, "lent money to Ravi")
    assert out["action"] == "ask" and out["missing"] == "amount"
    assert out["money"]["args"]["name"] == "Ravi" and out["money"]["args"]["direction"] == "LENT"
    out = _more(client, out, "2000 from canara bank")
    assert out["call"]["body"]["amount"] == 2000
    assert out["call"]["body"]["account_id"] == _accounts(client)["Canara Bank"]["id"]
    assert "from Canara Bank" in out["speak_text"] and "default account" not in out["speak_text"]


def test_lent_is_assumed_and_said_when_the_words_dont_tell(client):
    out = _ai(client, "new loan 3000")
    assert out["missing"] == "loan_name" and out["speak_text"] == "Who is the loan with?"
    out = _more(client, out, "Kumar")
    assert out["action"] == "confirm"
    assert out["speak_text"].startswith("I've taken this as money you lent; say 'I borrowed it' if you took it. Lend three")
    assert out["call"]["body"]["direction"] == "LENT"
    # the correction is merged into the same loan
    out = _more(client, out, "no, I borrowed it")
    assert out["call"]["body"]["direction"] == "BORROWED" and out["call"]["body"]["name"] == "Kumar"
    assert out["speak_text"].startswith("Borrow three thousand rupees from Kumar into Cash (your default account)")


def test_a_confirmed_loan_can_be_corrected_before_saving(client):
    out = _ai(client, "lent 4000 to Suresh")
    out = _more(client, out, "make it 3000 at 2 percent a month")
    body = out["call"]["body"]
    assert body["amount"] == 3000 and body["rate"] == 2 and body["name"] == "Suresh"
    assert "at 2% a month" in out["speak_text"] and "no interest" not in out["speak_text"]
    _yes(client, out)
    assert _loan_named(client, "Suresh")["owed"] == 3000


def test_tamil_new_loan_follow_up(client):
    out = _ai(client, "கடன் கொடுத்தேன்", lang="ta")
    assert out["action"] == "ask" and out["speak_text"] == "யாருக்குக் கடன் கொடுத்தீர்கள்?"
    out = _more(client, out, "குமார்", lang="ta")
    assert out["missing"] == "amount" and "குமார்" in out["speak_text"]
    out = _more(client, out, "2000", lang="ta")
    assert out["action"] == "confirm" and "இயல்புக் கணக்கு" in out["speak_text"] and "வட்டி இல்லாமல்" in out["speak_text"]


# --- payments, changes ---------------------------------------------------------------------


def test_payment_asks_how_much(client):
    _make(client, amount=4000)
    out = _ai(client, "Ravi paid me back")
    assert out["action"] == "ask" and out["missing"] == "amount"
    assert out["speak_text"] == "How much was paid back on Ravi's loan?"
    out = _more(client, out, "1500")
    assert out["call"]["path"].endswith("/payments") and out["call"]["body"]["amount"] == 1500
    assert "into Cash (your default account)" in out["speak_text"]
    _yes(client, out)
    assert _loan_named(client, "Ravi")["owed"] == 2500


def test_which_loan_is_asked_with_buttons(client):
    _make(client, amount=1000)
    _make(client, amount=2000, name="Suresh")
    out = _ai(client, "close the loan")
    assert out["action"] == "ask" and out["missing"] == "loan"
    assert [o["label"] for o in out["options"]] == ["Ravi", "Suresh"]
    picked = _more(client, out, "Suresh", pick={"field": "loan", "id": out["options"][1]["id"]})
    assert picked["action"] == "confirm" and picked["speak_text"].startswith("Close Suresh's loan?")
    said = _more(client, out, "Ravi")  # or the name said
    assert said["speak_text"].startswith("Close Ravi's loan?")


def test_edit_due_date_name_and_what_to_change(client):
    loan = _make(client, amount=10000)
    out = _ai(client, "change Ravi's loan")
    assert out["action"] == "ask" and out["missing"] == "loan_change"
    assert out["speak_text"].startswith("What should I change in Ravi's loan?")
    out = _more(client, out, "interest 3 percent a month")
    assert out["call"]["method"] == "PUT" and out["call"]["body"]["rate"] == 3
    assert out["speak_text"].startswith("Change Ravi's loan: interest 3% a month? All its interest is worked out again.")
    _yes(client, out)

    out = _ai(client, "rename Ravi's loan to Ravi Kumar")
    assert out["call"]["body"]["name"] == "Ravi Kumar" and out["call"]["body"]["rate"] == 3  # the rest is kept
    assert out["speak_text"].startswith("Change Ravi's loan: name Ravi Kumar?")
    _yes(client, out)
    assert client.get(f"/api/loans/{loan['id']}").json()["name"] == "Ravi Kumar"

    out = _ai(client, "set Ravi Kumar loan due date to 15 march")
    due = date.fromisoformat(out["call"]["body"]["due_date"])
    assert (due.month, due.day) == (3, 15) and due >= TODAY
    _yes(client, out)
    assert client.get(f"/api/loans/{loan['id']}").json()["due_date"] == due.isoformat()


# --- transfers -----------------------------------------------------------------------------


def test_transfer_asks_where_to_then_how_much(client):
    acc = _accounts(client)
    out = _ai(client, "transfer money")
    assert out["action"] == "ask" and out["missing"] == "to_account"
    assert {o["label"] for o in out["options"]} >= {"Cash", "Canara Bank"}
    out = _more(client, out, "Canara Bank", pick={"field": "to_account", "id": acc["Canara Bank"]["id"]})
    assert out["missing"] == "amount"
    assert out["speak_text"] == "How much should I move from Cash (your default account) to Canara Bank?"
    out = _more(client, out, "700")
    body = out["call"]["body"]
    assert (body["from_account_id"], body["to_account_id"], body["amount"]) == (acc["Cash"]["id"], acc["Canara Bank"]["id"], 700)
    assert out["speak_text"].startswith("Move seven hundred rupees from Cash (your default account) to Canara Bank?")
    _yes(client, out)


def test_transfer_to_the_default_account_asks_where_from(client):
    acc = _accounts(client)
    out = _ai(client, "transfer 500 to cash")
    assert out["missing"] == "from_account" and all(o["id"] != acc["Cash"]["id"] for o in out["options"])
    out = _more(client, out, "canara")
    assert out["call"]["body"]["from_account_id"] == acc["Canara Bank"]["id"]


# --- the draft is not trusted ----------------------------------------------------------------


def test_a_draft_from_the_app_cannot_name_another_method_or_field(client):
    res = client.post("/api/ai", json={"text": "5000", "money": {"kind": "terms", "args": {"rate": 1}}})
    assert res.status_code == 200 and res.json().get("op") != "call"
    res = client.post("/api/ai", json={"text": "Ravi", "money": {"kind": "loan_new", "args": {
        "amount": "lots", "account_id": 99999, "date": "2999-01-01", "path": "/x", "direction": "SIDEWAYS"}}})
    out = res.json()
    assert out["action"] == "ask" and out["money"]["args"] == {"name": "Ravi"}
    assert ai_money.clean("loan_new", {"amount": -5, "rate": 500, "name": " Ravi "}, TODAY) == {"name": "Ravi"}


# --- Gemini's tools --------------------------------------------------------------------------

CTX = Context(
    today=date(2026, 12, 10), lang="en",
    accounts=[AccountRef(1, "Cash", "CASH", ["cash"], True), AccountRef(2, "Canara Bank", "BANK", ["canara", "bank"])],
    categories=[CategoryRef(1, "EXPENSE", "Food & dining", ["lunch"])], default_account_id=1,
    loans=[LoanRef(7, "Ravi", "LENT")], books=[BookRef(1, "Home"), BookRef(2, "Amma book")], book_id=1,
)


def test_gemini_is_told_about_loans_books_and_the_draft():
    names = {t["name"] for t in TOOLS}
    assert {"loan", "transfer", "account_report", "book"} <= names
    text = build_instruction(CTX)
    assert '"name": "Ravi"' in text and '"direction": "LENT"' in text and "Amma book" in text
    CTX.money = {"kind": "loan_new", "args": {"amount": 5000}}
    try:
        assert "in the middle of this (loan_new)" in build_instruction(CTX)
    finally:
        CTX.money = None


def test_gemini_tool_calls_become_money_plans():
    call = to_tool_call("loan", {"action": "new", "name": "Suresh", "direction": "LENT", "amount": 5000, "rate": 2,
                                 "rate_period": "MONTH", "account_id": 2})
    assert call == ToolCall("money", {"kind": "loan_new", "args": {
        "amount": 5000.0, "account_id": 2, "name": "Suresh", "direction": "LENT", "rate": 2.0, "rate_period": "MONTH"}})
    assert to_tool_call("loan", {"action": "pay", "loan_id": 7, "amount": 2000}).args == {
        "kind": "loan_pay", "args": {"amount": 2000.0, "loan_id": 7}}
    assert to_tool_call("loan", {"action": "ask", "metric": "interest_paid", "period": "year"}).args == {
        "kind": "loans_summary", "args": {"period": "year", "metric": "interest_paid"}}
    assert to_tool_call("loan", {"action": "ask", "loan_id": 7}).args["kind"] == "loan_query"
    assert to_tool_call("loan", {"name": "Kumar"}).args == {"kind": "loan", "args": {"name": "Kumar"}}
    assert to_tool_call("transfer", {"amount": 1000, "from_account_id": 2, "to_account_id": 1}).args == {
        "kind": "transfer", "args": {"amount": 1000.0, "from_id": 2, "to_id": 1}}
    assert to_tool_call("transfer", {"action": "ask"}).args == {"kind": "transfer_query", "args": {"period": "month"}}
    assert to_tool_call("account_report", {"what": "statement", "account_id": 2}).args == {
        "kind": "statement", "args": {"account_id": 2}}
    assert to_tool_call("book", {"action": "switch", "book_id": 2}).args == {"kind": "book_switch", "args": {"book_id": 2}}
    assert to_tool_call("book", {"action": "change_member"}).args == {"kind": "book_manage", "args": {"screen": "family"}}
    assert to_tool_call("book", {"action": "fly"}) is None


def test_details_alone_are_laid_over_the_draft_or_made_into_a_plan():
    draft = {"kind": "loan_new", "args": {"amount": 5000, "direction": "LENT"}}
    plan = ai_money.plan_of({"kind": "loan", "args": {"name": "Kumar"}}, draft)
    assert (plan.kind, plan.args) == ("loan_new", {"amount": 5000, "direction": "LENT", "name": "Kumar"})
    # a different request replaces the draft
    assert ai_money.plan_of({"kind": "net_worth", "args": {}}, draft).kind == "net_worth"
    assert ai_money.plan_of({"kind": "loan", "args": {"loan_id": 7}}, None).kind == "loan_query"
    assert ai_money.plan_of({"kind": "loan", "args": {"amount": 100}}, None).kind == "loan_new"
    assert ai_money.plan_of({"kind": "_terms", "args": {}}, None) is None


class _Fails:
    name = "gemini"

    def understand(self, text, ctx):
        raise ModelFailed("429 RESOURCE_EXHAUSTED")


def test_when_gemini_fails_the_parser_rules_take_the_loan_sentence():
    chain = ChainUnderstander([_Fails(), RuleBasedParser()])
    call = chain.understand("Ravi returned 2000", CTX)
    assert chain.name == "parser" and call.tool == "money"
    assert call.args["kind"] == "loan_pay" and call.args["args"]["loan_id"] == 7 and call.args["args"]["amount"] == 2000
    # an everyday entry is still an entry
    assert chain.understand("lunch 200 cash", CTX).tool == "create_transaction"


def test_gemini_plan_is_answered_from_the_ledger(client, monkeypatch):
    """With a key, Gemini's call is used as is: here it names a loan the rules would not."""
    loan = _make(client, amount=4000)

    class Gemini:
        name = "gemini"

        def understand(self, text, ctx):
            assert any(l.id == loan["id"] for l in ctx.loans)  # the route hands the loans in
            return to_tool_call("loan", {"action": "pay", "loan_id": loan["id"], "amount": 1000, "account_id": ctx.accounts[0].id})

    monkeypatch.setattr("app.routers.ai.get_understander", lambda: Gemini())
    out = _ai(client, "that fellow gave me a thousand")
    assert out["engine"] == "gemini" and out["call"]["path"] == f"/loans/{loan['id']}/payments"
    assert "Left after this: three thousand rupees" in out["speak_text"]
