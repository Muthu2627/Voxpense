"""Gemini understander and the Gemini -> Gemma -> parser chain, without network calls."""

from datetime import date

from app.ai.engine import AccountRef, CategoryRef, ChainUnderstander, Context, ToolCall
from app.ai.gemini import ModelFailed, build_instruction, parse_json_reply, to_tool_call
from app.ai.parser import RuleBasedParser

CTX = Context(
    today=date(2026, 11, 29),
    lang="en",
    accounts=[AccountRef(1, "Cash", "CASH", ["cash"], True)],
    categories=[CategoryRef(1, "EXPENSE", "Food & dining", ["lunch"])],
    default_account_id=1,
)


class Fails:
    name = "gemini"

    def understand(self, text, ctx):
        raise ModelFailed("429 RESOURCE_EXHAUSTED")


class Answers:
    def __init__(self, name, call):
        self.name, self.call = name, call

    def understand(self, text, ctx):
        return self.call


def test_chain_skips_a_failing_model_and_logs_the_one_that_answered():
    chain = ChainUnderstander([Fails(), Answers("gemma", ToolCall("create_transaction", {"amount": 200}))])
    assert chain.understand("lunch 200", CTX).args == {"amount": 200}
    assert chain.name == "gemma"


def test_chain_falls_back_to_the_parser_when_both_models_fail():
    chain = ChainUnderstander([Fails(), Fails(), RuleBasedParser()])
    call = chain.understand("lunch 200 cash", CTX)
    assert chain.name == "parser"
    assert call.tool == "create_transaction" and call.args["amount"] == 200 and call.args["account_id"] == 1


def test_not_understood_by_the_ai_goes_to_the_parser():
    # the parser gets a try (real phrases like "Milk & dairy" were lost when the AI gave up)
    chain = ChainUnderstander([Answers("gemini", None), Answers("parser", ToolCall("fetch_report", {}))])
    assert chain.understand("asdf", CTX).tool == "fetch_report" and chain.name == "parser"
    # neither understands: nothing, logged as the AI's answer
    chain = ChainUnderstander([Answers("gemini", None), Answers("parser", None)])
    assert chain.understand("asdf", CTX) is None and chain.name == "gemini"


def test_tool_args_are_cleaned():
    call = to_tool_call("create_transaction", {"type": "EXPENSE", "amount": "250", "account_id": 1.0,
                                               "category_id": "x", "date": "yesterday", "note": "Bus"})
    assert call.args == {"type": "EXPENSE", "amount": 250.0, "account_id": 1, "note": "Bus"}
    assert to_tool_call("create_transaction", {}) is None
    assert to_tool_call("not_understood", {"reason": "noise"}) is None
    report = to_tool_call("fetch_report", {"metric": "profit", "period": "decade"})
    assert report.args == {"metric": "total_expense", "period": "month", "account_id": None, "category_id": None}


def test_json_reply_from_a_model_without_tool_calls():
    call = parse_json_reply('Sure: {"tool": "fetch_report", "args": {"metric": "balance", "account_id": 1}}')
    assert call.tool == "fetch_report" and call.args["metric"] == "balance" and call.args["account_id"] == 1
    try:
        parse_json_reply("I think it is lunch")
    except ModelFailed:
        pass
    else:
        raise AssertionError("expected ModelFailed")


def test_instruction_has_ids_date_and_draft():
    ctx = Context(**{**CTX.__dict__, "pending": {"type": "EXPENSE", "amount": 200, "account_id": None,
                                                  "category_id": 1, "date": "2026-11-29", "note": "Lunch"}})
    text = build_instruction(ctx)
    assert "2026-11-29" in text and '"id": 1' in text and "Food & dining" in text
    assert "draft entry" in text and "Still missing: account_id" in text
