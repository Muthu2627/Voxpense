"""Yes/no said in words, "list the choices", more questions, several entries at once."""

from app.ai.engine import ToolCall
from app.routers import ai as ai_route


def _ids(client):
    meta = client.get("/api/meta").json()
    return {a["name"]: a["id"] for a in meta["accounts"]}, {c["name"]: c["id"] for c in meta["categories"]}


def _ai(client, text, **extra):
    body = {"text": text, "mode": "speech", "lang": "en", **extra}
    res = client.post("/api/ai", json=body)
    assert res.status_code == 200, res.text
    return res.json()


def test_tamil_yes_and_no_on_a_card_come_back_as_control(client):
    card = _ai(client, "Lunch 200 cash", lang="ta")
    assert card["action"] == "confirm"
    for said, intent in [("சரி", "confirm"), ("சரி சேமி", "confirm"), ("ok save it", "confirm"),
                         ("வேண்டாம்", "cancel"), ("அழி", "undo")]:
        out = _ai(client, said, lang="ta", request_id=card["request_id"], pending=card["card"])
        assert out["action"] == "control" and out["intent"] == intent, said
        assert out["card"] == card["card"]  # the card is kept, not dropped


def test_list_reads_the_choices(client):
    first = _ai(client, "Paid 500 from bank")
    assert first["missing"] == "category"
    out = _ai(client, "list", request_id=first["request_id"], pending=first["card"])
    assert out["action"] == "ask" and out["missing"] == "category"
    assert "Food & dining" in out["speak_text"] and "Fuel" in out["speak_text"]


def test_overall_balance_adds_every_account(client):
    meta = client.get("/api/meta").json()
    total = sum(a["balance"] for a in meta["accounts"])
    out = _ai(client, "what is my overall balance")
    assert out["action"] == "answer" and out["answer"]["metric"] == "total_balance"
    assert out["answer"]["amount"] == total and len(out["answer"]["breakdown"]) == len(meta["accounts"])


def test_highest_spending_category(client):
    summary = client.get("/api/summary", params={"period": "month"}).json()
    out = _ai(client, "what is the highest spending category this month")
    assert out["answer"]["metric"] == "top_category"
    assert out["answer"]["category_id"] == summary["by_category"][0]["id"]
    assert out["speak_text"].startswith("This month you spent the most on")


def test_saved_count_and_biggest(client):
    assert _ai(client, "how much did I save this month")["answer"]["metric"] == "left"
    assert _ai(client, "how many entries this week")["answer"]["metric"] == "count"
    big = _ai(client, "biggest expense this month")["answer"]
    assert big["metric"] == "largest_expense" and big["amount"] > 0 and big["date"]


def test_several_entries_ask_per_card_then_confirm_together(client, monkeypatch):
    acc, cat = _ids(client)

    class TwoEntries:
        name = "gemini"

        def understand(self, text, ctx):
            return ToolCall("create_many", {"items": [
                {"type": "EXPENSE", "amount": 200, "category_id": cat["Food & dining"], "account_id": acc["Cash"]},
                {"type": "EXPENSE", "amount": 500, "account_id": acc["HDFC Card"]},
            ]})

    monkeypatch.setattr(ai_route, "get_understander", lambda: TwoEntries())
    first = _ai(client, "lunch 200 cash, petrol 500")
    assert first["action"] == "ask" and first["item_index"] == 1 and first["missing"] == "category"
    assert len(first["cards"]) == 2 and first["speak_text"].startswith("For five hundred rupees")

    out = _ai(client, "Fuel", request_id=first["request_id"], pending_items=first["cards"],
              item_index=first["item_index"], pick={"field": "category", "id": cat["Fuel"]})
    assert out["action"] == "confirm" and len(out["cards"]) == 2
    assert out["cards"][1]["category_id"] == cat["Fuel"] and out["cards"][1]["account_id"] == acc["HDFC Card"]
    assert out["speak_text"].startswith("2 entries.")



def test_income_with_an_expense_category_is_saved_as_other_income(client, monkeypatch):
    acc, cat = _ids(client)

    class GotForFood:
        name = "gemini"

        def understand(self, text, ctx):
            return ToolCall("create_transaction", {"type": "INCOME", "amount": 500,
                                                   "category_id": cat["Food & dining"], "account_id": acc["Cash"]})

    monkeypatch.setattr(ai_route, "get_understander", lambda: GotForFood())
    out = _ai(client, "got 500 for food in cash")
    assert out["action"] == "confirm" and out["card"]["type"] == "INCOME"
    assert out["card"]["category_id"] == cat["Other income"] and out["card"]["category_said"] == "Food & dining"
    assert out["speak_text"].startswith("There is no income category called Food & dining, so I'll use Other income.")


def test_unknown_account_goes_to_the_default_and_says_why(client, monkeypatch):
    acc, cat = _ids(client)

    class SbiCard:
        name = "gemini"

        def understand(self, text, ctx):
            return ToolCall("create_transaction", {"type": "EXPENSE", "amount": 300, "category_id": cat["Fuel"],
                                                   "account_said": "SBI card"})

    monkeypatch.setattr(ai_route, "get_understander", lambda: SbiCard())
    out = _ai(client, "petrol 300 sbi card")
    assert out["card"]["account_id"] == acc["Cash"] and out["card"]["account_said"] == "SBI card"
    assert "There is no account called SBI card, so I'll use your default account." in out["speak_text"]


def test_app_actions(client):
    out = _ai(client, "open the form")
    assert out["action"] == "control" and out["intent"] == "open" and out["target"] == "add"
    assert out["speak_text"] == "Opening the form."
    out = _ai(client, "show my history")
    assert out["intent"] == "open" and out["target"] == "history"
    out = _ai(client, "change language to tamil")
    assert out["intent"] == "set_language" and out["target"] == "ta" and out["speak_text"] == "இனி தமிழில் பேசுகிறேன்."
