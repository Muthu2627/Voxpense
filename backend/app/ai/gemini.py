"""Gemini function-calling understander. OWNER: Muthu.

Contract (see engine.py): understand(text, ctx) -> ToolCall | None.

Plan from the notes: send the sentence, today's date and the account and
category lists (ids, names, keywords) with three tool declarations
(create_transaction, fetch_report, ask_followup); return the first function
call as a ToolCall. On HTTP 429 fall back to Gemma; if that fails too, raise
AiBusy so the route answers "AI is busy, please use the form".

Until this is implemented, engine.get_understander() falls back to the parser
even when GEMINI_API_KEY is set.
"""

from __future__ import annotations

from .engine import Context, ToolCall


class AiBusy(Exception):
    """Both Gemini and Gemma refused (rate limit or outage)."""


class GeminiUnderstander:
    name = "gemini"

    def __init__(self, api_key: str) -> None:
        raise NotImplementedError("Gemini understander not implemented yet (Muthu).")

    def understand(self, text: str, ctx: Context) -> ToolCall | None:  # pragma: no cover
        raise NotImplementedError
