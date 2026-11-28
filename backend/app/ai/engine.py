"""The seam between the backend and the understanding layer.

The backend (routers/ai.py) owns: logging, context from the database,
validation of ids, ledger maths, the unusual-amount check.
The understanding layer (Muthu) owns: turning a sentence into a ToolCall.
Both sides only share what is in this file.

    understander = get_understander()
    call = understander.understand("Lunch 200 cash", ctx)
    # -> ToolCall(tool="create_transaction", args={"type": "EXPENSE", "amount": 200, "account_id": 1, ...})

The three tools match section 3 of docs/Voxpense_Planning_Notes.md:
    create_transaction(type, amount, account_id, category_id, date, note)
    fetch_report(metric, period, account_id, category_id)
    ask_followup(missing)          # only used by Gemini when it is sure something is missing
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal, Protocol

ToolName = Literal["create_transaction", "fetch_report", "ask_followup"]


@dataclass
class AccountRef:
    id: int
    name_en: str
    name_ta: str | None
    type: str  # "CASH", "BANK", ...
    keywords: list[str]
    is_default: bool = False


@dataclass
class CategoryRef:
    id: int
    kind: str  # "EXPENSE" or "INCOME"
    name_en: str
    name_ta: str | None
    keywords: list[str]


@dataclass
class Context:
    """Everything the understander may need. Built by the route from the database."""

    today: date
    lang: str  # app language for replies: "en" or "ta"
    accounts: list[AccountRef]
    categories: list[CategoryRef]
    default_account_id: int | None
    # The partly filled card from an earlier "ask" turn, if any. When present,
    # the new text is the answer to a follow-up (or a correction to a card).
    pending: dict[str, Any] | None = None
    # Earlier turns: [{"role": "user"|"assistant", "text": "..."}]
    history: list[dict[str, str]] = field(default_factory=list)


@dataclass
class ToolCall:
    tool: ToolName
    args: dict[str, Any]


class Understander(Protocol):
    name: str  # "parser", "gemini", "gemma" - stored in the usage log

    def understand(self, text: str, ctx: Context) -> ToolCall | None:
        """Return a ToolCall, or None when the sentence was not understood."""


def get_understander() -> Understander:
    """Gemini when a key is set and the module is implemented, else the rule-based parser."""
    from ..config import settings

    if settings.gemini_key_set:
        try:
            from .gemini import GeminiUnderstander

            return GeminiUnderstander(settings.gemini_api_key)
        except NotImplementedError:
            pass  # Muthu's module is not in yet; keep the app working with the parser
    from .parser import RuleBasedParser

    return RuleBasedParser()
