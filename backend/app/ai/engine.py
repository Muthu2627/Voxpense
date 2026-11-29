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

# create_many: several entries in one sentence, args {"items": [create_transaction args, ...]}
# control: yes / no / undo / close / list_options said in words, args {"intent": ...}
# change_transaction: edit or delete a saved entry, args {"action", "which", "find", "changes"}
# chat: small talk ("how are you", "thank you", "what can you do"), args {"topic": ...}
# create_account: a new account, args {"name", "type", "opening"} (any may be missing)
# find_entries: read saved entries out, args {"which": "last"|"all", "period", "date", "category_id",
#               "account_id", "type"}
ToolName = Literal["create_transaction", "create_many", "fetch_report", "control", "change_transaction",
                   "ask_followup", "chat", "create_account", "find_entries"]


@dataclass
class AccountRef:
    id: int
    name: str
    type: str  # "CASH", "BANK", ...
    keywords: list[str]
    is_default: bool = False


@dataclass
class CategoryRef:
    id: int
    kind: str  # "EXPENSE" or "INCOME"
    name: str
    keywords: list[str]
    key: str | None = None  # system categories: "food_dining"; None for the user's own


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
    # Several draft cards from one sentence, when the user is answering about them.
    pending_items: list[dict[str, Any]] | None = None
    # Earlier turns: [{"role": "user"|"assistant", "text": "..."}]
    history: list[dict[str, str]] = field(default_factory=list)
    # The entry the last answer was about ({id, type, amount, category_id, ...}), so
    # "delete it" / "change it to 300" know which one.
    focus: dict[str, Any] | None = None
    # An account being added by voice: {"name", "type", "opening"}.
    new_account: dict[str, Any] | None = None


@dataclass
class ToolCall:
    tool: ToolName
    args: dict[str, Any]


class Understander(Protocol):
    name: str  # "parser", "gemini", "gemma" - stored in the usage log

    def understand(self, text: str, ctx: Context) -> ToolCall | None:
        """Return a ToolCall, or None when the sentence was not understood."""


class ChainUnderstander:
    """Try each understander in order; the first one that answers wins.

    An understander that raises (rate limit, timeout, outage) is skipped. One
    that answers None ("not understood") hands the sentence to the last step
    (the rule-based parser): in real use the AI gave up on answers like "Milk &
    dairy" that the parser understands. `name` is the engine that answered, so
    the route logs the right one.
    """

    def __init__(self, steps: list[Understander]) -> None:
        self.steps = steps
        self.name = steps[0].name

    def understand(self, text: str, ctx: Context) -> ToolCall | None:
        import logging

        last = self.steps[-1]
        for step in self.steps:
            try:
                call = step.understand(text, ctx)
            except Exception as exc:  # noqa: BLE001 - any failure: next engine
                logging.getLogger("voxpense.ai").warning("%s failed, trying the next engine: %s", step.name, exc)
                continue
            if call is None and step is not last:
                try:
                    fallback = last.understand(text, ctx)
                except Exception:  # noqa: BLE001
                    fallback = None
                if fallback is not None:
                    self.name = last.name
                    return fallback
            self.name = step.name
            return call
        self.name = self.steps[-1].name
        return None


def get_understander() -> Understander:
    """Gemini -> Gemma -> rule-based parser when a key is set; the parser alone otherwise."""
    from ..config import settings
    from .parser import RuleBasedParser

    if not settings.gemini_key_set:
        return RuleBasedParser()

    from .gemini import GeminiUnderstander

    key = settings.gemini_api_key
    return ChainUnderstander([
        # The API refuses deadlines under 10 s.
        GeminiUnderstander(key, settings.gemini_model, "gemini", timeout_ms=10000),
        GeminiUnderstander(key, settings.gemma_model, "gemma", timeout_ms=15000, system_instruction=False),
        RuleBasedParser(),
    ])
