"""Changing and deleting saved entries by voice; the lowest / smallest questions."""

from app.ai.engine import ToolCall
from app.routers import ai as ai_route


def _ai(client, text, **extra):
    res = client.post("/api/ai", json={"text": text, "mode": "speech", "lang": "en", **extra})
    assert res.status_code == 200, res.text
    return res.json()


def _newest(client):
    """The entry added most recently (highest id), which "the last entry" means."""
    items = client.get("/api/transactions", params={"period": "all", "limit": 500}).json()["items"]
    return max(items, key=lambda t: t["id"])


def test_delete_the_last_entry_asks_then_deletes(client):
    saved = client.post("/api/transactions", json={"type": "EXPENSE", "amount": 75, "account_id": 1,
                                                   "category_id": 1, "date": "2026-11-20", "note": "Snacks"}).json()
    out = _ai(client, "delete the last entry")
    assert out["action"] == "confirm" and out["op"] == "delete" and out["target_id"] == saved["id"]
    assert out["speak_text"].startswith("Delete Food & dining seventy five rupees,")
    # "yes" on the frontend: DELETE with the request id closes the usage-log row as CONFIRMED
    assert client.delete(f"/api/transactions/{saved['id']}", params={"ai_request_id": out["request_id"]}).status_code == 204
    log = next(r for r in client.get("/api/ai-requests").json() if r["id"] == out["request_id"])
    assert log["action"] == "delete" and log["outcome"] == "CONFIRMED"


def test_edit_by_voice_then_correct_then_put(client, monkeypatch):
    target = _newest(client)

    class Edit:
        name = "gemini"

        def understand(self, text, ctx):
            if ctx.pending:  # the correction on the edit card
                return ToolCall("create_transaction", {"amount": 999})
            return ToolCall("change_transaction", {"action": "edit", "which": "last", "find": {},
                                                   "changes": {"amount": 600}})

    monkeypatch.setattr(ai_route, "get_understander", lambda: Edit())
    out = _ai(client, "change the last one to 600")
    assert out["op"] == "edit" and out["card"]["amount"] == 600 and out["original"]["amount"] == target["amount"]
    assert out["speak_text"].startswith("Change ") and "six hundred rupees" in out["speak_text"]

    again = _ai(client, "no make it 999", request_id=out["request_id"], pending=out["card"], op="edit",
                target_id=out["target_id"], original=out["original"])
    assert again["op"] == "edit" and again["card"]["amount"] == 999 and again["target_id"] == target["id"]

    body = {**again["card"], "source": again["source"], "ai_request_id": again["request_id"]}
    assert client.put(f"/api/transactions/{target['id']}", json=body).status_code == 200
    log = next(r for r in client.get("/api/ai-requests").json() if r["id"] == again["request_id"])
    assert log["action"] == "edit" and log["outcome"] == "EDITED"


def test_entry_not_found(client, monkeypatch):
    class Missing:
        name = "gemini"

        def understand(self, text, ctx):
            return ToolCall("change_transaction", {"action": "delete", "which": "match",
                                                   "find": {"amount": 123456}, "changes": {}})

    monkeypatch.setattr(ai_route, "get_understander", lambda: Missing())
    out = _ai(client, "delete the 123456 entry")
    assert out["action"] == "error" and out["speak_text"].startswith("I couldn't find that entry")


def test_lowest_category_and_smallest_expense(client):
    summary = client.get("/api/summary", params={"period": "month"}).json()
    low = _ai(client, "lowest spending category this month")["answer"]
    assert low["metric"] == "lowest_category" and low["category_id"] == summary["by_category"][-1]["id"]
    assert _ai(client, "what is the lesser expense of this month")["answer"]["metric"] == "lowest_category"
    small = _ai(client, "smallest single entry this month")["answer"]
    assert small["metric"] == "smallest_expense" and 0 < small["amount"] <= low["amount"]
