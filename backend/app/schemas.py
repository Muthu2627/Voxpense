"""Pydantic models: the JSON shapes the API accepts and returns.

The database stores paise; the API speaks rupees. Conversion lives here so no
route has to remember it:
    rupees(25000_00) -> 25000      rupees(199_50) -> 199.5
    paise(250)       -> 25000      paise(199.5)   -> 19950
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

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
    name: str  # as typed; for a system category, its English name
    key: str | None = None  # system categories only: show the app-language name for this key
    color: str
    keywords: list[str] = Field(default_factory=list)
    sort_order: int = 0


class CardBillOut(ApiModel):
    """A credit card's current bill: what was owed on the bill day, the minimum to pay by
    the due date, and what has been paid since (rupees)."""

    date: date
    due_date: date
    next_bill: date
    amount: int | float
    min_due: int | float
    paid: int | float
    unpaid: int | float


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
    # Credit card with a due day: the date to show ("Due on 25 Dec"), and whether it has passed unpaid.
    due_date: date | None = None
    overdue: bool = False
    # Credit card charges (app/cards.py): interest a month on a bill not paid in full, the
    # late fee, the first bill they count from, and the current bill.
    card_rate: float = 0
    late_fee: int | float = 0
    charges_from: date | None = None
    bill: CardBillOut | None = None
    keywords: list[str] = Field(default_factory=list)
    # Loan accounts (type LOAN): LENT (balance above zero, to get) or BORROWED (below zero, to give).
    loan_direction: str | None = None
    # Closed accounts (a settled or written-off loan) stay for their history but are not offered as choices.
    closed: bool = False
    closed_on: date | None = None


class MetaOut(ApiModel):
    """Everything the UI needs on first load, in one call."""

    today: date
    accounts: list[AccountOut]
    categories: list[CategoryOut]
    default_account_id: int | None
    ai_engine: str  # "gemini" or "parser"
    gemini_key_set: bool
    stt_available: bool = False  # POST /api/stt works (for browsers without their own recogniser)
    tts_available: bool = False  # POST /api/tts works (Gemini's voice, for devices without a voice)
    book: dict | None = None  # {id, name, role, member_count}: the book this data is from
    user: dict | None = None  # {id, name}: who is signed in
    settings: dict | None = None  # the caller's own settings in this book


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
    # credit cards: % a month on a bill not paid in full (banks: ~3-3.75), and the late
    # fee in rupees when not even the minimum is paid by the due date. 0 = none.
    card_rate: float = Field(default=0, ge=0, le=10)
    late_fee: float = Field(default=0, ge=0, le=10_000)
    keywords: list[str] | None = None  # None -> derived from the name
    # Voice request that asked for this account (POST only): marked CONFIRMED, like a saved entry.
    ai_request_id: int | None = None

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


class PersonOut(ApiModel):
    """Someone in the book, as shown next to what they added."""

    id: int
    name: str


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
    auto: str | None = None  # "INTEREST" / "WRITE_OFF": written by the app for a loan, not editable
    created_at: datetime
    created_by: PersonOut | None = None  # who added it; shown in a shared book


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
    due_date: date | None = None  # credit card: see AccountOut
    overdue: bool = False


class LoanTotals(BaseModel):
    lent: int | float = 0  # still to come back, with interest due today
    borrowed: int | float = 0  # still to give back, with interest due today
    overdue_count: int = 0
    open_count: int = 0


class SummaryOut(BaseModel):
    range: DateRange
    income: int | float
    expense: int | float
    left: int | float  # income - expense for the period
    by_category: list[SpendRow]
    by_account: list[SpendRow]
    balances: list[BalanceRow]  # all accounts, today (not limited to the period)
    recent: list[TransactionOut]  # the 8 newest entries, any period
    loans: LoanTotals = Field(default_factory=LoanTotals)  # loans with people, today


# --- transfers ---------------------------------------------------------------


class TransferIn(BaseModel):
    """Body of POST /api/transfers and PUT /api/transfers/{id}.

    Example: {"amount": 2000, "from_account_id": 2, "to_account_id": 1, "date": "2026-12-09", "note": "ATM"}
    """

    amount: float = Field(gt=0, le=10_000_000)
    from_account_id: int
    to_account_id: int
    date: date
    note: str = Field(default="", max_length=200)

    @field_validator("note")
    @classmethod
    def _strip_note(cls, v: str) -> str:
        return v.strip()


class TransferOut(ApiModel):
    id: int
    amount: int | float
    from_account_id: int
    to_account_id: int
    date: date
    note: str
    created_at: datetime
    created_by: PersonOut | None = None
    # A transfer to or from a loan account: how much of it was interest and how much loan amount.
    loan_interest: int | float | None = None
    loan_principal: int | float | None = None


class TransferListOut(BaseModel):
    range: DateRange
    count: int
    items: list[TransferOut]


# --- loan accounts -------------------------------------------------------------

from .models import CloseKind, InterestKind, LoanDirection, RatePeriod  # noqa: E402


class _LoanTerms(BaseModel):
    rate: float = Field(default=0, ge=0, le=100)  # percent per rate_period; 0 = no interest
    rate_period: RatePeriod = RatePeriod.MONTH
    interest_kind: InterestKind = InterestKind.SIMPLE
    interest_day: int | None = Field(default=None, ge=1, le=31)  # None: the day the loan started
    due_date: date | None = None
    note: str = Field(default="", max_length=200)


class LoanIn(_LoanTerms):
    """Body of POST /api/loans: a new loan, or more money on an existing one (a top-up).

    - `account_id`: the cash / bank account the money left (lent) or came into (borrowed).
      null: the loan already exists and no money moves now (only the amount owed is recorded).
    - `loan_account_id`: add this to that loan (a top-up). Its terms stay as they are.
    - Without it, an open loan with the same person, direction and terms is found and the
      call is refused with 409 `same_loan` (its id in `loan_account_id`), so the screen can
      ask "add to it?". Send `new_loan: true` to make a separate loan anyway.

    Example: {"direction": "LENT", "name": "Ravi", "amount": 50000, "account_id": 2,
              "date": "2026-06-01", "rate": 2, "rate_period": "MONTH", "interest_kind": "SIMPLE"}
    """

    direction: LoanDirection
    name: str = Field(min_length=1, max_length=60)  # the person, or the loan's name ("SBI home loan")
    amount: float = Field(gt=0, le=100_000_000)
    date: date
    account_id: int | None = None
    loan_account_id: int | None = None
    new_loan: bool = False

    @field_validator("name", "note")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()


class LoanEditIn(_LoanTerms):
    """Body of PUT /api/loans/{id}. Every interest row is worked out again with the new terms.
    `opening` and `start_date` change only a loan entered without moving money."""

    name: str = Field(min_length=1, max_length=60)
    opening: float | None = Field(default=None, gt=0, le=100_000_000)
    start_date: date | None = None

    @field_validator("name", "note")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()


class PaymentIn(BaseModel):
    """Body of POST /api/loans/{id}/payments: money paid back (PAYMENT) or more money
    given / borrowed on the same loan (TOPUP). Saved as a transfer; change or delete it
    with PUT / DELETE /api/transfers/{transfer_id}."""

    amount: float = Field(gt=0, le=100_000_000)
    account_id: int
    date: date
    kind: Literal["PAYMENT", "TOPUP"] = "PAYMENT"
    note: str = Field(default="", max_length=200)


class CloseIn(BaseModel):
    """Body of POST /api/loans/{id}/close: close the loan on `date`, writing off what is
    still owed then (lent: an expense, borrowed: an income)."""

    date: date


class SplitOut(BaseModel):
    """How a payment of `amount` on `date` would be used."""

    amount: int | float
    interest: int | float  # clears interest added up to that date
    principal: int | float  # reduces the loan amount
    owed_before: int | float  # everything owed on that date, before this payment
    left_after: int | float


class LoanOut(BaseModel):
    id: int  # the loan account's id
    name: str
    direction: LoanDirection
    balance: int | float  # the account balance: above zero lent, below zero borrowed
    owed: int | float  # what is owed today as a positive amount (loan + interest added)
    principal: int | float  # the loan amount part of it
    interest_unpaid: int | float  # interest added and not paid
    interest_pending: int | float  # interest since the last interest day, added on the next one
    total_due: int | float  # owed + interest_pending: to settle today
    interest_total: int | float  # all interest added so far
    given_total: int | float  # everything lent (or borrowed), the first amount and top-ups
    repaid_total: int | float  # everything paid back
    rate: float
    rate_period: RatePeriod
    interest_kind: InterestKind
    interest_day: int | None = None
    start_date: date | None = None
    due_date: date | None = None
    note: str = ""
    opening: int | float = 0  # owed when the loan was entered without moving money
    overdue: bool = False
    days_overdue: int = 0
    closed: bool = False
    close_kind: CloseKind | None = None
    closed_on: date | None = None
    payment_count: int = 0
    created_by: PersonOut | None = None


class LoanListOut(BaseModel):
    totals: LoanTotals
    items: list[LoanOut]


class StatementRow(BaseModel):
    """One line of an account statement, oldest effect first in the running balance."""

    kind: Literal["OPENING", "INCOME", "EXPENSE", "TRANSFER_IN", "TRANSFER_OUT"]
    id: int | None = None  # entry id (INCOME / EXPENSE) or transfer id; None for OPENING
    date: date
    amount: int | float  # effect on this account: above zero in, below zero out
    balance: int | float  # this account's balance after the line
    note: str = ""
    category_id: int | None = None
    other_account_id: int | None = None  # the other side of a transfer
    auto: str | None = None
    loan_interest: int | float | None = None  # a loan payment's split
    loan_principal: int | float | None = None
    created_by: PersonOut | None = None


class StatementOut(BaseModel):
    account: AccountOut
    range: DateRange
    opening_balance: int | float  # before the first line shown
    closing_balance: int | float  # after the last line shown
    money_in: int | float
    money_out: int | float
    rows: list[StatementRow]  # newest first
    loan: LoanOut | None = None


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
    # How the server filled a detail the user didn't give (or gave wrongly), so the
    # confirm sentence can say so and the user can correct it:
    account_default: bool = False  # no account said: the default account was used
    account_said: str | None = None  # an account said that doesn't exist (default used instead)
    category_said: str | None = None  # a category said that doesn't exist for this type ("Other" used)


class NewAccount(BaseModel):
    """An account being added by voice ("add a bank account called SBI with 5000")."""

    name: str | None = Field(default=None, max_length=60)
    type: AccountType = AccountType.BANK
    opening: float = Field(default=0, ge=0, le=100_000_000)  # for a card or loan: the amount owed


class EntryRow(BaseModel):
    """One saved entry, read out in an answer ("what was my last entry?")."""

    id: int
    type: EntryKind
    amount: float
    account_id: int
    category_id: int | None
    date: _dt.date
    note: str = ""
    created_by: str | None = None  # the name of who added it


class Pick(BaseModel):
    # account / category: for an entry's card. loan / to_account / from_account: for a loan
    # payment or transfer being built by voice (`money`).
    field: Literal["account", "category", "loan", "to_account", "from_account"]
    id: int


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
    # The user tapped one of the option buttons of an "ask": the id is used as is,
    # no understanding needed. `text` then holds the button's label for the chat.
    pick: Pick | None = None
    # Several entries said in one sentence ("lunch 200 cash, petrol 500 card"): the
    # cards so far, sent back like `pending`. `item_index` says which card an `ask`
    # was about (0-based), so the answer goes to that card.
    pending_items: list[Card] | None = None
    item_index: int | None = None
    # Changing or deleting a saved entry by voice: sent back with `pending` while the
    # user corrects the new values ("make it 300 instead").
    op: Literal["create", "edit", "delete"] = "create"
    target_id: int | None = None
    original: Card | None = None
    # Adding an account by voice: the draft so far, sent back like `pending`.
    new_account: NewAccount | None = None
    # The entry the last answer was about ("what was my last entry?"): "delete it" or
    # "change it to 300" then act on it.
    focus_id: int | None = None
    # A loan, payment or transfer being built by voice: the draft from the last reply
    # ({"kind": "loan_new", "args": {...}}), sent back with the answer or the correction.
    money: dict | None = None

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


Metric = Literal["total_expense", "total_income", "balance", "total_balance", "left", "top_category",
                 "lowest_category", "largest_expense", "smallest_expense", "count", "top_income_category",
                 "lowest_income_category", "largest_income", "smallest_income", "entries"]


class Answer(BaseModel):
    """A spoken answer to a question. `amount` comes from the ledger, never from the AI.

    total_expense / total_income  money spent / received in the period
    balance          one account's balance today (negative = owed on a card or loan)
    total_balance    all accounts together today; `breakdown` per account (id = account_id)
    left             income minus spending in the period
    top_category     the category with the most spending; `category_id` and `amount`
    lowest_category  the category with the least spending (of those with any)
    largest_expense  the single biggest expense; `amount`, `category_id`, `date`, `note`
    smallest_expense the single smallest expense
    count            how many entries in the period (`count`)
    top_income_category / lowest_income_category  the income category that brought the most / least
    largest_income / smallest_income              the single biggest / smallest income entry
    """

    metric: Metric
    period: str | None = None
    range: DateRange | None = None
    amount: int | float
    account_id: int | None = None
    category_id: int | None = None
    breakdown: list[SpendRow] = Field(default_factory=list)  # top categories, or accounts for total_balance
    date: _dt.date | None = None  # largest_expense
    note: str | None = None  # largest_expense
    count: int | None = None  # count
    entries: list[EntryRow] = Field(default_factory=list)  # entries: the entries found (newest first)


class VoiceLink(BaseModel):
    """A button under a voice answer: open a screen (`to`), or switch to a book (`book_id`)."""

    label: str
    to: str | None = None
    book_id: int | None = None


class VoiceCall(BaseModel):
    """What "yes" does for a loan, payment, transfer or loan change planned by voice: the app
    calls this API route with this body, then says `done_text`. `open` (with {id} for the
    id the call returns) is offered as a button afterwards."""

    method: Literal["POST", "PUT", "DELETE"]
    path: str  # under /api, e.g. "/loans/7/payments"
    body: dict | None = None
    done_text: str
    open: str | None = None


class AiOut(BaseModel):
    # control: the user said yes / no / undo / close / "what are the options" in words the
    # app's quick list missed; the AI recognised it. The frontend acts on `intent`.
    # chat: small talk ("how are you", "thank you", "what can you do"); `intent` is the topic.
    # A card in progress is sent back unchanged in `card` / `cards`.
    # info: a spoken answer or guidance about loans, transfers, books or sharing, with `links`.
    action: Literal["ask", "confirm", "answer", "error", "control", "chat", "info"]
    request_id: int
    engine: str  # "parser", "gemini", "gemini-backup", "tap"
    speak_text: str  # read aloud by the phone. A fixed template, except answers: see `wording`
    card: Card | None = None  # ask: card so far; confirm: the complete card
    # ask only. loan_name / loan / to_account / from_account / loan_change: about `money`
    missing: Literal["amount", "account", "category", "account_name", "loan_name", "loan", "to_account",
                     "from_account", "loan_change"] | None = None
    options: list[Option] = Field(default_factory=list)  # ask account/category: big buttons
    unusual: bool = False  # confirm: amount > 10x the category's usual amount
    usual_amount: int | float | None = None
    answer: Answer | None = None  # answer only
    # answer only: "ai" when Gemini worded speak_text from the computed facts (numbers checked),
    # "template" when the fixed sentence was used (no key, AI_WORDING off, too slow, or rejected).
    wording: Literal["ai", "template"] | None = None
    # error only. balance: a change was refused because it would break the account's balance rule
    # read_only / owner_only / not_your_entry: the person's role in the book does not allow it
    error_code: Literal["not_understood", "ai_busy", "balance", "read_only", "owner_only", "not_your_entry"] | None = None
    # control only. open: go to `target` (add | history | home | accounts | settings), with `card`
    # to prefill the form; set_language: switch the app to `target` (en | ta).
    intent: Literal["confirm", "cancel", "undo", "close", "list_options", "open", "set_language",
                    "greeting", "how_are_you", "thanks", "who_are_you", "help", "bye", "praise", "sorry",
                    "date", "switch_book"] | None = None
    target: str | None = None
    # Several entries at once: every card (confirm), or the cards so far (ask, with
    # item_index = the card the question is about). Empty for a single entry.
    cards: list[Card] = Field(default_factory=list)
    item_index: int | None = None
    # confirm only: what "yes" does. create = POST the card(s); edit = PUT `card` on
    # `target_id` (keeping `source`); delete = DELETE `target_id`. `original` is the
    # entry as saved, to show what changes and to undo.
    op: Literal["create", "edit", "delete", "add_account", "call"] = "create"
    target_id: int | None = None
    original: Card | None = None
    source: str | None = None
    new_account: NewAccount | None = None  # add_account (confirm) or its draft (ask account_name)
    focus_id: int | None = None  # answer: the one entry it was about, for "delete it" / "change it"
    call: VoiceCall | None = None  # confirm with op "call": what "yes" does
    links: list[VoiceLink] = Field(default_factory=list)  # info: buttons to open a screen or switch book
    prefill: dict | None = None  # control open: values for the form being opened
    # ask, or confirm with op "call": the loan, payment or transfer so far. Send it back as
    # `money` with what the person says next (an answer, or a correction like "from bank").
    money: dict | None = None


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
    text: str | None = None  # the user's words, one line per turn (requests that went wrong)
    reply: str | None = None  # the assistant's last reply
    misses: int = 0


class AiRequestPatch(BaseModel):
    """What the frontend reports when a request ends without a save, or when a
    voice edit or delete is taken back (UNDONE; a new entry undone is reported by
    DELETE /api/transactions/{id}?reason=undo instead)."""

    outcome: Literal["CANCELLED", "FAILED", "UNDONE"]
    followups: int | None = Field(default=None, ge=0)
    edited: bool | None = None


# --- people, books and sharing -------------------------------------------------

from .models import Role  # noqa: E402

from .auth import Login, clean_email, clean_phone  # noqa: E402


def _phone(v):
    """Any way of writing an Indian mobile -> "+919876543210"; a bad one is a 422 on `phone`."""
    if isinstance(v, str):
        return clean_phone(v)  # raises ValueError with the message to show
    return v


def _email(v):
    """Trimmed, lower case; a bad one is a 422 on `email`."""
    if isinstance(v, str):
        return clean_email(v)
    return v


class LoginIn(BaseModel):
    """Who: exactly one of `phone` (an Indian mobile, any usual spelling) or `email`."""

    phone: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=254)

    @field_validator("phone", mode="before")
    @classmethod
    def _clean_phone(cls, v):
        return _phone(v) if isinstance(v, str) and v.strip() else None

    @field_validator("email", mode="before")
    @classmethod
    def _clean_email(cls, v):
        return _email(v) if isinstance(v, str) and v.strip() else None

    @model_validator(mode="after")
    def _one_of_them(self):
        if bool(self.phone) == bool(self.email):
            raise ValueError("Give a mobile number or an email address, not both.")
        return self

    @property
    def login(self) -> Login:
        return Login(phone=self.phone) if self.phone else Login(email=self.email)


class OtpRequestIn(LoginIn):
    pass


class OtpRequestOut(BaseModel):
    """`delivery` says where the code went. "screen": nothing is set up on this
    server to send it, so the code is in `code` and the login screen shows it."""

    delivery: Literal["sms", "email", "screen"]
    is_new: bool  # no account with this login yet: the next step also asks for a name
    code: str | None = None
    resend_in: int = 30  # seconds before another code can be asked for this login


class MethodsOut(BaseModel):
    """GET /api/auth/methods: which ways of signing in this server offers (auth.methods())."""

    phone: Literal["sms", "screen", "off"]
    email: Literal["email", "screen", "off"]
    default: Literal["phone", "email"]


class BookSettings(BaseModel):
    """A person's own settings inside one book."""

    auto_listen: bool = False
    read_aloud: bool = True


class BookSettingsPatch(BaseModel):
    # Sent by the device with its other choices. Used once, at sign-up, as the new
    # person's language; it is not a book setting (PATCH /api/auth/me changes it).
    lang: Literal["en", "ta"] | None = None
    auto_listen: bool | None = None
    read_aloud: bool | None = None


class OtpVerifyIn(OtpRequestIn):
    code: str = Field(min_length=4, max_length=8)
    name: str | None = Field(default=None, max_length=60)  # needed the first time
    settings: BookSettingsPatch | None = None  # the device's choices, for the first book


class UserOut(ApiModel):
    id: int
    phone: str | None  # "+919876543210", or None for someone who signs in by email
    email: str | None
    name: str
    lang: Literal["en", "ta"] = "en"  # the app language, the same in every book


class BookOut(BaseModel):
    id: int
    name: str
    role: Role  # the caller's role in it
    member_count: int
    settings: BookSettings  # the caller's settings in it


class InviteOut(BaseModel):
    id: int
    book_id: int
    book_name: str
    role: Role
    phone: str | None  # for one person, by number...
    email: str | None  # ...or by email; neither: a family code anyone with it can use
    code: str
    invited_by: str
    expires_at: datetime
    uses: int = 0


class MeOut(BaseModel):
    user: UserOut
    books: list[BookOut]
    invites: list[InviteOut]  # invitations addressed to this person's number or email
    max_books: int


class ProfileIn(BaseModel):
    """What a person changes about themself; send only what changes."""

    name: str | None = Field(default=None, min_length=1, max_length=60)
    lang: Literal["en", "ta"] | None = None

    @field_validator("name", mode="before")
    @classmethod
    def _trim(cls, v):
        return v.strip() if isinstance(v, str) else v


class BookIn(ProfileIn):
    settings: BookSettingsPatch | None = None


class MemberOut(BaseModel):
    user_id: int
    name: str
    phone: str | None
    email: str | None
    role: Role
    is_you: bool = False


class MemberPatch(BaseModel):
    role: Role


class InviteIn(BaseModel):
    """For one person: `phone` or `email` (not both). Neither: a family code."""

    role: Role
    phone: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=254)

    @field_validator("phone", mode="before")
    @classmethod
    def _clean_phone(cls, v):
        return _phone(v) if isinstance(v, str) and v.strip() else None

    @field_validator("email", mode="before")
    @classmethod
    def _clean_email(cls, v):
        return _email(v) if isinstance(v, str) and v.strip() else None

    @model_validator(mode="after")
    def _not_both(self):
        if self.phone and self.email:
            raise ValueError("Give a mobile number or an email address, not both.")
        return self

    @property
    def login(self) -> Login | None:
        if self.phone:
            return Login(phone=self.phone)
        return Login(email=self.email) if self.email else None


class InviteAcceptIn(BaseModel):
    code: str = Field(min_length=4, max_length=16)
    settings: BookSettingsPatch | None = None


class InviteAnswerIn(BaseModel):
    settings: BookSettingsPatch | None = None


class InvitePreview(BaseModel):
    """What a code leads to, shown before joining."""

    book_name: str
    role: Role
    invited_by: str
    already_member: bool
