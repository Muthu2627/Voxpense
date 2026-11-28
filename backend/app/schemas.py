"""Pydantic models: the JSON shapes the API accepts and returns.

The database stores paise; the API speaks rupees. Conversion lives here so no
route has to remember it:
    rupees(25000_00) -> 25000      rupees(199_50) -> 199.5
    paise(250)       -> 25000      paise(199.5)   -> 19950
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .models import AccountType, EntryKind


def rupees(paise_value: int) -> int | float:
    whole, rest = divmod(abs(paise_value), 100)
    sign = -1 if paise_value < 0 else 1
    return sign * whole if rest == 0 else sign * (whole + rest / 100)


def paise(rupee_value: float | int | str) -> int:
    return int((Decimal(str(rupee_value)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


class ApiModel(BaseModel):
    # from_attributes lets us build a schema straight from an ORM row.
    model_config = ConfigDict(from_attributes=True)


# --- reference data ----------------------------------------------------------


class CategoryOut(ApiModel):
    id: int
    kind: EntryKind
    name: str
    color: str
    keywords: list[str] = Field(default_factory=list)
    sort_order: int = 0


class AccountOut(ApiModel):
    id: int
    name: str
    type: AccountType
    opening: int | float  # rupees; negative for card/loan (amount owed)
    balance: int | float  # rupees today: opening + income - expense
    is_owed: bool  # True for CREDIT_CARD and LOAN: show the balance as "due"
    is_default: bool
    bill_day: int | None = None
    due_day: int | None = None
    autopay: bool = False
    keywords: list[str] = Field(default_factory=list)


class MetaOut(ApiModel):
    """Everything the UI needs on first load, in one call."""

    today: date
    accounts: list[AccountOut]
    categories: list[CategoryOut]
    default_account_id: int | None
    ai_engine: str  # "gemini" or "parser"
    gemini_key_set: bool


# --- account input -----------------------------------------------------------


class AccountIn(BaseModel):
    """Body of POST /api/accounts and PUT /api/accounts/{id}.

    `type` defaults to CASH, so a plain {"name": "Wallet"} makes a cash
    account; pass BANK, CREDIT_CARD, ... to create other kinds. On PUT a body
    without `type` keeps the account's current type.

    `opening` is what the user types: a plain positive number. For CREDIT_CARD
    and LOAN it means "amount owed", and the router stores it as a negative
    opening balance. Example: {"name": "SBI Savings", "type": "BANK", "opening": 15000}
    """

    name: str = Field(min_length=1, max_length=60)  # any language, stored as sent
    type: AccountType = AccountType.CASH
    opening: float = Field(default=0, ge=0, le=100_000_000)  # rupees, up to ₹10 crore
    is_default: bool = False
    bill_day: int | None = Field(default=None, ge=1, le=31)
    due_day: int | None = Field(default=None, ge=1, le=31)
    autopay: bool = False
    keywords: list[str] | None = None  # None -> derived from the name

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()


# --- transactions ------------------------------------------------------------

from datetime import datetime  # noqa: E402

from .models import EntrySource  # noqa: E402


class TransactionIn(BaseModel):
    """Body of POST /api/transactions and PUT /api/transactions/{id}.

    Example: {"type": "EXPENSE", "amount": 200, "account_id": 1, "category_id": 1,
              "date": "2026-11-28", "note": "Lunch", "source": "AI_SPEECH"}
    """

    type: EntryKind
    amount: float = Field(gt=0, le=10_000_000)  # rupees, up to ₹1 crore
    account_id: int
    category_id: int
    date: date
    note: str = Field(default="", max_length=200)
    source: EntrySource = EntrySource.FORM
    # Voice request that produced this card (from POST /api/ai). Marks it CONFIRMED/EDITED.
    ai_request_id: int | None = None

    @field_validator("note")
    @classmethod
    def _strip_note(cls, v: str) -> str:
        return v.strip()


class TransactionOut(ApiModel):
    id: int
    type: EntryKind
    amount: int | float  # rupees
    account_id: int
    category_id: int
    date: date
    note: str
    source: EntrySource
    ai_request_id: int | None = None
    created_at: datetime


class DateRange(BaseModel):
    from_: date | None = Field(default=None, alias="from")
    to: date | None = None
    model_config = ConfigDict(populate_by_name=True)


class Totals(BaseModel):
    income: int | float
    expense: int | float
    net: int | float  # income - expense


class TransactionListOut(BaseModel):
    range: DateRange
    totals: Totals  # over everything that matches the filters, not just this page
    count: int
    items: list[TransactionOut]


# --- summary (Home screen) ---------------------------------------------------


class SpendRow(BaseModel):
    """One row of the "Spending by category" / "Spending by account" tables."""

    id: int  # category_id or account_id
    amount: int | float  # rupees spent in the period
    share: float  # percent of the period's total spend, one decimal


class BalanceRow(BaseModel):
    account_id: int
    balance: int | float  # rupees today; negative for card/loan
    is_owed: bool


class SummaryOut(BaseModel):
    range: DateRange
    income: int | float
    expense: int | float
    left: int | float  # income - expense for the period
    by_category: list[SpendRow]
    by_account: list[SpendRow]
    balances: list[BalanceRow]  # all accounts, today (not limited to the period)
    recent: list[TransactionOut]  # the 8 newest entries, any period


# --- voice route (POST /api/ai) ----------------------------------------------

import datetime as _dt  # noqa: E402
from typing import Literal  # noqa: E402


class Card(BaseModel):
    """A transaction being built by voice. Fields are null until known."""

    type: EntryKind = EntryKind.EXPENSE
    amount: float | None = None
    account_id: int | None = None
    category_id: int | None = None
    date: _dt.date | None = None  # _dt: the field name 'date' shadows the type inside the class
    note: str = ""


class AiIn(BaseModel):
    """Body of POST /api/ai.

    First turn:   {"text": "Lunch 200", "mode": "speech", "lang": "en"}
    Follow-up:    {"text": "cash", "mode": "speech", "lang": "en", "request_id": 41, "pending": {...card so far...}}
    Correction:   same as a follow-up, with the full card from the confirm step in `pending`.
    """

    text: str = Field(min_length=1, max_length=500)
    mode: Literal["speech", "text"] = "speech"
    lang: Literal["en", "ta"] = "en"  # app language for the reply
    request_id: int | None = None  # continue the same usage-log row across follow-ups
    pending: Card | None = None
    history: list[dict[str, str]] = Field(default_factory=list)

    @field_validator("text")
    @classmethod
    def _strip_text(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("text is empty")
        return v


class Option(BaseModel):
    id: int
    label: str  # in the app language


class Answer(BaseModel):
    """A spoken answer to a question. `amount` comes from the ledger, never from the AI."""

    metric: Literal["total_expense", "total_income", "balance"]
    period: str | None = None
    range: DateRange | None = None
    amount: int | float
    account_id: int | None = None
    category_id: int | None = None
    breakdown: list[SpendRow] = Field(default_factory=list)  # top categories for total_expense


class AiOut(BaseModel):
    action: Literal["ask", "confirm", "answer", "error"]
    request_id: int
    engine: str  # "parser", "gemini", "gemma"
    speak_text: str  # read aloud by the phone; fixed template, never AI-written
    card: Card | None = None  # ask: card so far; confirm: the complete card
    missing: Literal["amount", "account", "category"] | None = None  # ask only
    options: list[Option] = Field(default_factory=list)  # ask account/category: big buttons
    unusual: bool = False  # confirm: amount > 10x the category's usual amount
    usual_amount: int | float | None = None
    answer: Answer | None = None  # answer only
    error_code: Literal["not_understood", "ai_busy"] | None = None  # error only


# --- usage log ---------------------------------------------------------------

from .models import RequestMode, RequestOutcome  # noqa: E402


class AiRequestOut(ApiModel):
    id: int
    at: datetime
    mode: RequestMode
    lang: str
    action: str | None
    outcome: RequestOutcome
    followups: int
    edited: bool
    engine: str
    latency_ms: int | None
    transaction_id: int | None


class AiRequestPatch(BaseModel):
    """What the frontend reports when a request ends without a save."""

    outcome: Literal["CANCELLED", "FAILED"]
    followups: int | None = Field(default=None, ge=0)
    edited: bool | None = None
