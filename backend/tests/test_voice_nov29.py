"""Income questions, small talk, adding an account, reading entries out (then changing or
deleting them), the log of phrases that went wrong, server speech-to-text, and the
parser's score on the labelled sentences (tests/corpus)."""

from app.ai.parser import RuleBasedParser


def _ai(client, text, **extra):
    body = {"text": text, "mode": "speech", "lang": "en", **extra}
    res = client.post("/api/ai", json=body)
    assert res.status_code == 200, res.text
    return res.json()


def _log(client, request_id):
    return next(r for r in client.get("/api/ai-requests", params={"limit": 500}).json() if r["id"] == request_id)


# --- income questions --------------------------------------------------------------


def test_highest_and_lowest_income(client):
    top = _ai(client, "what is my highest income this month")
    assert top["action"] == "answer" and top["answer"]["metric"] == "top_income_category"
    assert top["answer"]["amount"] > 0 and "most of your income came from" in top["speak_text"]
    low = _ai(client, "lowest income this month")["answer"]
    assert low["metric"] == "lowest_income_category" and 0 < low["amount"] <= top["answer"]["amount"]
    big = _ai(client, "biggest income entry this month")["answer"]
    assert big["metric"] == "largest_income" and big["date"]
    ta = _ai(client, "இந்த மாசம் அதிக வருமானம் எதுல இருந்து வந்தது", lang="ta")
    assert ta["answer"]["metric"] == "top_income_category" and "அதிக வருமானம்" in ta["speak_text"]


# --- small talk ---------------------------------------------------------------------


def test_small_talk_gets_a_friendly_reply(client):
    for said, topic in [("how are you", "how_are_you"), ("thank you", "thanks"), ("what can you do", "help"),
                        ("who are you", "who_are_you"), ("bye", "bye")]:
        out = _ai(client, said)
        assert out["action"] == "chat" and out["intent"] == topic, said
    ta = _ai(client, "எப்படி இருக்கீங்க", lang="ta")
    assert ta["action"] == "chat" and "நல்லா இருக்கேன்" in ta["speak_text"]


def test_small_talk_keeps_a_waiting_card(client):
    card = _ai(client, "Lunch 200 cash")
    out = _ai(client, "thank you", request_id=card["request_id"], pending=card["card"])
    assert out["action"] == "chat" and out["card"] == card["card"]
    assert "Shall I save the entry" in out["speak_text"]


# --- adding an account -------------------------------------------------------------------


def test_add_account_by_voice(client):
    out = _ai(client, "add a new bank account called SBI Savings with 5000")
    assert out["action"] == "confirm" and out["op"] == "add_account"
    assert out["new_account"] == {"name": "SBI Savings", "type": "BANK", "opening": 5000.0}
    assert "Shall I add it" in out["speak_text"]
    # a correction on the card
    out2 = _ai(client, "make it 6000", request_id=out["request_id"], new_account=out["new_account"])
    assert out2["new_account"]["opening"] == 6000.0


def test_add_account_asks_for_the_name(client):
    out = _ai(client, "open a new account")
    assert out["action"] == "ask" and out["missing"] == "account_name"
    out2 = _ai(client, "Indian Bank", request_id=out["request_id"], new_account=out["new_account"])
    assert out2["action"] == "confirm" and out2["new_account"]["name"] == "Indian Bank"
    taken = _ai(client, "add a new account called Cash")
    assert taken["action"] == "ask" and "already have an account called Cash" in taken["speak_text"]


# --- reading entries out, then changing or deleting one -------------------------------------


def test_last_entry_then_delete_it(client):
    out = _ai(client, "what was my last entry")
    assert out["action"] == "answer" and out["answer"]["metric"] == "entries" and out["focus_id"]
    assert out["speak_text"].startswith("Your last entry:")
    gone = _ai(client, "delete it", focus_id=out["focus_id"])
    assert gone["action"] == "confirm" and gone["op"] == "delete" and gone["target_id"] == out["focus_id"]


def test_entry_then_change_it(client):
    out = _ai(client, "when did I last buy milk")
    assert out["answer"]["entries"][0]["category_id"] == 4 and out["focus_id"]
    edit = _ai(client, "change it to 75", focus_id=out["focus_id"])
    assert edit["op"] == "edit" and edit["target_id"] == out["focus_id"] and edit["card"]["amount"] == 75
    ta = _ai(client, "அதை 80 ஆக மாத்து", lang="ta", focus_id=out["focus_id"])
    assert ta["op"] == "edit" and ta["card"]["amount"] == 80


def test_list_entries_for_a_day(client):
    out = _ai(client, "read yesterday's entries")
    assert out["answer"]["metric"] == "entries" and out["answer"]["period"] == "yesterday"


# --- the words of requests that went wrong are kept ------------------------------------------


def test_missed_phrases_are_kept_as_said(client):
    out = _ai(client, "play some music please")
    row = _log(client, out["request_id"])
    assert row["text"] == "play some music please" and row["misses"] == 1 and row["outcome"] == "PENDING"
    # a request that went fine forgets the words (privacy)
    card = _ai(client, "Lunch 200 cash")
    client.post("/api/transactions", json={**{k: card["card"][k] for k in ("type", "amount", "account_id",
                                                                          "category_id", "date")},
                                           "source": "AI_SPEECH", "ai_request_id": card["request_id"]})
    assert _log(client, card["request_id"])["text"] is None


# --- speech to text on the server ---------------------------------------------------------------


def test_stt_without_a_key_says_so(client):
    res = client.post("/api/stt?lang=ta", content=b"RIFF0000WAVE", headers={"Content-Type": "audio/wav"})
    assert res.status_code == 503 and res.json()["code"] == "stt_unavailable"
    assert client.get("/api/meta").json()["stt_available"] is False


# --- the parser on the labelled sentences ----------------------------------------------------------


def test_parser_understands_most_labelled_sentences(client):
    from tests.corpus.score import Book, score

    book = Book(client.book_id, client.user_id)
    for lang in ("en", "ta"):
        res = score(lang, book=book, understander=RuleBasedParser())
        assert res["total"] >= 900 and res["rate"] >= 0.9, (lang, res["rate"])
        held = score(lang, book=book, understander=RuleBasedParser(), holdout=True, variants=False)
        assert held["rate"] >= 0.8, (lang, held["rate"])


# --- balances: no cash / bank below zero, no card above zero ----------------------------------


def _accounts(client):
    return {a["name"]: a for a in client.get("/api/meta").json()["accounts"]}


def _entry(client, account_id, amount, kind="EXPENSE", category_id=1):
    body = {"type": kind, "amount": amount, "account_id": account_id, "category_id": category_id,
            "date": "2026-11-29"}
    return client.post("/api/transactions", json=body)


def test_expense_cannot_take_cash_below_zero(client):
    cash = _accounts(client)["Cash"]
    res = _entry(client, cash["id"], cash["balance"] + 1)
    assert res.status_code == 422 and res.json()["code"] == "not_enough_balance"
    assert _entry(client, cash["id"], cash["balance"]).status_code == 201  # down to exactly zero is fine


def test_income_cannot_take_a_card_above_zero(client):
    card = _accounts(client)["HDFC Card"]
    assert card["is_owed"] and card["balance"] < 0
    res = _entry(client, card["id"], -card["balance"] + 1, kind="INCOME", category_id=28)
    assert res.status_code == 422 and res.json()["code"] == "more_than_due"
    assert _entry(client, card["id"], -card["balance"], kind="INCOME", category_id=28).status_code == 201


def test_edit_is_checked_too(client):
    cash = _accounts(client)["Cash"]
    row = _entry(client, cash["id"], 10).json()
    body = {"type": "EXPENSE", "amount": cash["balance"] + 1, "account_id": cash["id"], "category_id": 1,
            "date": "2026-11-29"}
    res = client.put(f"/api/transactions/{row['id']}", json=body)
    assert res.status_code == 422 and res.json()["code"] == "not_enough_balance"


def test_voice_asks_for_another_account_when_cash_is_short(client):
    cash = _accounts(client)["Cash"]
    out = _ai(client, f"petrol {int(cash['balance']) + 500} cash")
    assert out["action"] == "ask" and out["missing"] == "account"
    assert "Cash has only" in out["speak_text"] and cash["id"] not in [o["id"] for o in out["options"]]
    fixed = _ai(client, "from bank", request_id=out["request_id"], pending=out["card"])
    assert fixed["action"] == "confirm" and fixed["card"]["account_id"] == _accounts(client)["Canara Bank"]["id"]
    ta = _ai(client, f"பெட்ரோல் {int(cash['balance']) + 500} கையில", lang="ta")
    assert ta["action"] == "ask" and "மட்டுமே உள்ளது" in ta["speak_text"]


# --- review fixes, 30 Nov ----------------------------------------------------------------------


def test_account_added_by_voice_closes_its_request(client):
    out = _ai(client, "add a new bank account called Kotak Savings with 1000")
    res = client.post("/api/accounts", json={**out["new_account"], "ai_request_id": out["request_id"]})
    assert res.status_code == 201
    row = _log(client, out["request_id"])
    assert row["outcome"] == "CONFIRMED" and row["text"] is None  # went well: the words are dropped


def test_first_income_in_a_category_is_not_flagged_unusual(client):
    out = _ai(client, "got salary 30000 in bank")  # the sample book has no salary entries yet
    assert out["action"] == "confirm" and out["unusual"] is False
    assert not out["speak_text"].startswith("That's")


# --- real phrases from the usage log, 30 Nov ---------------------------------------------------

REAL = [  # (said while a card is open?, said, tool, expected args subset)
    (True, "food and dining", "create_transaction", {"category_id": 1}),
    (True, "Milk & dairy", "create_transaction", {"category_id": 4}),
    (False, "எது வேணாலும் க்ளோஸ் பண்ணிக்கணும்", "control", {"intent": "close"}),
    (False, "ஓகே க்ளோஸ்", "control", {"intent": "close"}),
    (True, "சேறு கரெக்ட்தான்", "control", {"intent": "confirm"}),
    (False, "இன்னைக்கு மொட்ட செலவு", "fetch_report", {"metric": "total_expense", "period": "today"}),
    (False, "புதுசா ஒரு அக்கவுண்ட் கிரியேட் பண்ணு", "create_account", {}),
    (False, "14ஆம் தேதி பண்ண செலவு எல்லாத்தையும் சொல்லு", "find_entries", {"which": "all"}),
    (False, "நம்பர் 7-ஆ தேதிக்கு 500 ரூபாய் வரவு போட்டுக்கோ", "create_transaction", {"amount": 500.0, "type": "INCOME"}),
    (False, "how much i spend from twelve november to twenty november", "fetch_report", {"period": "custom"}),
    (False, "12 முதல் 20 வரை எவ்வளவு செலவு", "fetch_report", {"period": "custom"}),
    (False, "14ஆம் தேதி பால் 30", "create_transaction", {"amount": 30.0, "category_id": 4}),
]


def test_real_phrases_from_the_usage_log(client):
    from tests.corpus.score import OPEN_CARD, Book

    book = Book(client.book_id, client.user_id)
    parser = RuleBasedParser()
    for pending, said, tool, expected in REAL:
        call = parser.understand(said, book.context("ta", OPEN_CARD if pending else None))
        assert call is not None and call.tool == tool, (said, call)
        for key, value in expected.items():
            assert call.args.get(key) == value, (said, key, call.args)


def test_a_date_range_is_answered_and_said(client):
    out = _ai(client, "how much did I spend from 12 november to 20 november")
    assert out["action"] == "answer" and out["answer"]["period"] == "custom"
    assert out["answer"]["range"]["from"].endswith("-11-12") and out["answer"]["range"]["to"].endswith("-11-20")
    assert "from 12 November to 20 November" in out["speak_text"]


def test_when_the_ai_gives_up_the_parser_tries(client):
    from datetime import date

    from app.ai.engine import ChainUnderstander, Context

    class GivesUp:
        name = "gemini"

        def understand(self, text, ctx):
            return None

    chain = ChainUnderstander([GivesUp(), RuleBasedParser()])
    ctx = Context(today=date.today(), lang="en", accounts=[], categories=[], default_account_id=None)
    assert chain.understand("how are you", ctx).tool == "chat" and chain.name == "parser"
