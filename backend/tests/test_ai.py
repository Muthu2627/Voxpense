from datetime import date, timedelta

TODAY = date.today()


def _ids(client):
    meta = client.get("/api/meta").json()
    acc = {a["name"]: a["id"] for a in meta["accounts"]}
    cat = {c["name"]: c["id"] for c in meta["categories"]}
    return acc, cat


def _ai(client, text, **extra):
    body = {"text": text, "mode": "speech", "lang": "en"}
    body.update(extra)
    res = client.post("/api/ai", json=body)
    assert res.status_code == 200, res.text
    return res.json()


def _log(client, request_id):
    return next(r for r in client.get("/api/ai-requests").json() if r["id"] == request_id)


# --- one sentence, complete card ---------------------------------------------


def test_complete_sentence_gives_confirm_card(client):
    acc, cat = _ids(client)
    out = _ai(client, "Lunch 200 rupees, paid in cash")
    assert out["action"] == "confirm" and out["engine"] == "parser"
    assert out["card"] == {"type": "EXPENSE", "amount": 200, "account_id": acc["Cash"], "category_id": cat["Food & dining"],
                           "date": TODAY.isoformat(), "note": "Lunch", "account_default": False,
                           "account_said": None, "category_said": None}
    assert "two hundred rupees" in out["speak_text"].lower() and "Food & dining" in out["speak_text"] and "Cash" in out["speak_text"]
    assert out["unusual"] is False and out["usual_amount"] == 180  # median of seeded Food entries
    log = _log(client, out["request_id"])
    assert log["mode"] == "SPEECH" and log["lang"] == "en" and log["action"] == "create"
    assert log["outcome"] == "PENDING" and log["followups"] == 0 and log["engine"] == "parser"


def test_income_sentence(client):
    acc, cat = _ids(client)
    out = _ai(client, "Got pension 25000 in Canara bank")
    assert out["action"] == "confirm"
    assert out["card"]["type"] == "INCOME" and out["card"]["category_id"] == cat["Pension"]
    assert out["card"]["account_id"] == acc["Canara Bank"]
    assert "received" in out["speak_text"]


def test_yesterday_and_number_words(client):
    acc, cat = _ids(client)
    out = _ai(client, "Yesterday I gave two fifty for the bus from cash")
    assert out["card"]["amount"] == 250 and out["card"]["category_id"] == cat["Travel"]
    assert out["card"]["date"] == (TODAY - timedelta(days=1)).isoformat()
    assert "yesterday" in out["speak_text"]


def test_tamil_reply_uses_tamil_template_and_names(client):
    out = _ai(client, "காய்கறி 150 ரூபாய், கையில கொடுத்தேன்", lang="ta")
    assert out["action"] == "confirm"
    # Tamil template, amount in Tamil words, the system category in Tamil;
    # the account is spoken as the user named it.
    assert "நூற்று ஐம்பது ரூபாய்" in out["speak_text"] and "சரியா?" in out["speak_text"]
    assert "காய்கறி & பழங்கள்" in out["speak_text"] and "Cash" in out["speak_text"]
    assert _log(client, out["request_id"])["lang"] == "ta"


def test_tamil_options_use_tamil_category_names(client):
    out = _ai(client, "200 cash", lang="ta")
    assert out["action"] == "ask" and out["missing"] == "category"
    labels = [o["label"] for o in out["options"]]
    assert "உணவு" in labels and "மளிகை" in labels and "Food & dining" not in labels


def test_a_users_own_category_is_spoken_as_typed(client):
    from app import db as database
    from app.models import Category, EntryKind

    with database.use_book(database.SessionLocal(), client.book_id, client.user_id) as session:
        session.add(Category(kind=EntryKind.EXPENSE, name="Kids tuition", keywords=["tuition class"]))
        session.commit()
    out = _ai(client, "tuition class 800 cash", lang="ta")
    assert out["action"] == "confirm" and "Kids tuition" in out["speak_text"]


# --- follow-ups and corrections ----------------------------------------------


def test_no_account_said_uses_the_default_and_says_so(client):
    acc, cat = _ids(client)
    first = _ai(client, "Lunch 200")
    # No "Which account?": the default account is on the card, and the confirm says it is the default.
    assert first["action"] == "confirm" and first["card"]["account_id"] == acc["Cash"]
    assert first["card"]["account_default"] is True and "Cash (your default account)" in first["speak_text"]

    # "No, from the card" on the confirm step changes it, and the default note goes away.
    second = _ai(client, "hdfc card", request_id=first["request_id"], pending=first["card"])
    assert second["action"] == "confirm" and second["request_id"] == first["request_id"]
    assert second["card"]["account_id"] == acc["HDFC Card"] and second["card"]["account_default"] is False
    assert "default" not in second["speak_text"]
    log = _log(client, first["request_id"])
    assert log["followups"] == 1 and log["edited"] is True


def test_missing_category_offers_only_matching_kind(client):
    _, cat = _ids(client)
    out = _ai(client, "Paid 500 from bank")
    assert out["action"] == "ask" and out["missing"] == "category"
    offered = {o["id"] for o in out["options"]}
    assert cat["Food & dining"] in offered and cat["Pension"] not in offered


def test_missing_amount_is_asked_first(client):
    out = _ai(client, "petrol on the card")
    assert out["action"] == "ask" and out["missing"] == "amount" and out["options"] == []
    assert out["speak_text"] == "How much was it?"


def test_correction_after_confirm_marks_edited(client):
    acc, cat = _ids(client)
    first = _ai(client, "Lunch 200 rupees, paid in cash")
    fixed = _ai(client, "make it 250", request_id=first["request_id"], pending=first["card"])
    assert fixed["action"] == "confirm" and fixed["card"]["amount"] == 250
    assert fixed["card"]["account_id"] == acc["Cash"]  # unchanged fields kept
    assert _log(client, first["request_id"])["edited"] is True

    moved = _ai(client, "change to bank", request_id=first["request_id"], pending=fixed["card"])
    assert moved["card"]["account_id"] == acc["Canara Bank"] and moved["card"]["amount"] == 250


def test_unusual_amount_adds_a_check(client):
    out = _ai(client, "milk 3000 cash")
    assert out["action"] == "confirm" and out["unusual"] is True and out["usual_amount"] == 30
    assert out["speak_text"].startswith("That's three thousand rupees. Is that right?")


# --- questions ---------------------------------------------------------------


def test_question_total_expense_matches_summary(client):
    out = _ai(client, "How much did we spend this month?")
    summary = client.get("/api/summary", params={"period": "month"}).json()
    assert out["action"] == "answer"
    assert out["answer"]["metric"] == "total_expense" and out["answer"]["period"] == "month"
    assert out["answer"]["amount"] == summary["expense"]
    assert out["answer"]["breakdown"] == summary["by_category"][:5]
    assert "You spent" in out["speak_text"] and "this month" in out["speak_text"]
    assert _log(client, out["request_id"])["outcome"] == "ANSWERED"


def test_question_balance_matches_accounts(client):
    acc, _ = _ids(client)
    balances = {a["id"]: a["balance"] for a in client.get("/api/accounts").json()}
    out = _ai(client, "What is my cash balance?")
    assert out["answer"]["metric"] == "balance" and out["answer"]["account_id"] == acc["Cash"]
    assert out["answer"]["amount"] == balances[acc["Cash"]]
    assert "Cash balance is" in out["speak_text"]

    owed = _ai(client, "what is the card balance")
    assert owed["answer"]["amount"] == balances[acc["HDFC Card"]] < 0
    assert owed["speak_text"].startswith("You owe")


def test_question_in_tamil(client):
    out = _ai(client, "இந்த மாதம் எவ்வளவு செலவு?", lang="ta")
    summary = client.get("/api/summary").json()
    assert out["action"] == "answer" and out["answer"]["amount"] == summary["expense"]
    assert out["speak_text"].startswith("இந்த மாதம்") and "ரூபாய்" in out["speak_text"]


def test_question_last_week_by_category(client):
    _, cat = _ids(client)
    out = _ai(client, "How much did I spend on milk last week?")
    tx = client.get("/api/transactions", params={"period": "prevWeek", "category_id": cat["Milk & dairy"]}).json()
    assert out["answer"]["period"] == "prevWeek" and out["answer"]["category_id"] == cat["Milk & dairy"]
    assert out["answer"]["amount"] == tx["totals"]["expense"]
    assert "on Milk & dairy last week" in out["speak_text"]


# --- not understood, validation, log ----------------------------------------


def test_not_understood(client):
    out = _ai(client, "play some music")
    assert out["action"] == "error" and out["error_code"] == "not_understood"
    assert out["speak_text"].startswith("Sorry")
    log = _log(client, out["request_id"])
    assert log["action"] == "unknown" and log["outcome"] == "PENDING"


def test_bad_input(client):
    assert client.post("/api/ai", json={"text": "   "}).status_code == 422
    assert client.post("/api/ai", json={"text": "x", "lang": "hi"}).status_code == 422
    assert client.post("/api/ai", json={"text": "x", "mode": "video"}).status_code == 422


def test_patch_request_outcome(client):
    out = _ai(client, "Lunch 200 rupees, paid in cash")
    res = client.patch(f"/api/ai-requests/{out['request_id']}", json={"outcome": "CANCELLED"})
    assert res.status_code == 200 and res.json()["outcome"] == "CANCELLED"
    assert client.patch("/api/ai-requests/999", json={"outcome": "FAILED"}).status_code == 404
    assert client.patch(f"/api/ai-requests/{out['request_id']}", json={"outcome": "SAVED"}).status_code == 422


def test_log_is_newest_first_and_limited(client):
    ids = [_ai(client, f"Lunch {n} cash")["request_id"] for n in (10, 20, 30)]
    log = client.get("/api/ai-requests", params={"limit": 2}).json()
    assert [r["id"] for r in log] == ids[::-1][:2]


# --- the whole loop ----------------------------------------------------------


def test_full_loop_speak_confirm_save_undo(client):
    acc, _ = _ids(client)
    before = {a["id"]: a["balance"] for a in client.get("/api/accounts").json()}

    out = _ai(client, "Lunch 200 rupees, paid in cash")
    card = out["card"]
    saved = client.post("/api/transactions", json={**card, "source": "AI_SPEECH", "ai_request_id": out["request_id"]})
    assert saved.status_code == 201, saved.text
    assert _log(client, out["request_id"])["outcome"] == "CONFIRMED"
    assert _log(client, out["request_id"])["transaction_id"] == saved.json()["id"]
    after = {a["id"]: a["balance"] for a in client.get("/api/accounts").json()}
    assert after[acc["Cash"]] == before[acc["Cash"]] - 200

    assert client.delete(f"/api/transactions/{saved.json()['id']}", params={"reason": "undo"}).status_code == 204
    assert _log(client, out["request_id"])["outcome"] == "UNDONE"
    restored = {a["id"]: a["balance"] for a in client.get("/api/accounts").json()}
    assert restored == before


def test_health_and_meta_report_parser(client):
    assert client.get("/api/health").json()["ai_engine"] == "parser"
    assert client.get("/api/meta").json()["ai_engine"] == "parser"


# --- tapping an option button ------------------------------------------------


def test_tapped_option_fills_the_card_without_understanding(client):
    acc, cat = _ids(client)
    first = _ai(client, "Paid 500 from bank")
    assert first["action"] == "ask" and first["missing"] == "category"
    out = _ai(client, "Fuel", request_id=first["request_id"], pending=first["card"],
              pick={"field": "category", "id": cat["Fuel"]})
    assert out["action"] == "confirm" and out["engine"] == "tap"
    assert out["card"]["account_id"] == acc["Canara Bank"] and out["card"]["category_id"] == cat["Fuel"]
    assert _log(client, out["request_id"])["followups"] == 1


def test_tapped_option_with_an_unknown_id_asks_again(client):
    first = _ai(client, "Paid 500 from bank")
    out = _ai(client, "?", request_id=first["request_id"], pending=first["card"], pick={"field": "category", "id": 999})
    assert out["action"] == "ask" and out["missing"] == "category"


def test_usage_log_accepts_undone_for_a_voice_edit_taken_back(client):
    out = _ai(client, "Lunch 200 cash")
    res = client.patch(f"/api/ai-requests/{out['request_id']}", json={"outcome": "UNDONE"})
    assert res.status_code == 200 and res.json()["outcome"] == "UNDONE"
    assert client.patch(f"/api/ai-requests/{out['request_id']}", json={"outcome": "CONFIRMED"}).status_code == 422


def test_tamil_ways_of_saying_save_are_a_yes():
    from app.ai.parser import control_intent

    for said in ("சேமிச்சிடு", "சேமிச்சுடு", "சேமித்துவிடு", "சேமிக்கவும்", "சரி சேமிச்சிடு", "save", "Save it.", "சேவ் பண்ணு"):
        assert control_intent(said) == "confirm", said
    for said in ("சேவ் பண்ணாத", "dont save", "வேண்டாம்"):
        assert control_intent(said) == "cancel", said
