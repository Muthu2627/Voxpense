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
    name: str  # as typed; for a system category, its English name
    key: str | None = None  # system categories only: show the app-language name for this key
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
    # Credit card with a due day: the date to show ("Due on 25 Dec"), and whether it has passed unpaid.
    due_date: date | None = None
    overdue: bool = False
    keywords: list[str] = Field(default_factory=list)


class MetaOut(ApiModel):
    """Everything the UI needs on first load, in one call."""

    today: date
    accounts: list[AccountOut]
    categories: list[CategoryOut]
    default_account_id: int | None
    ai_engine: str  # "gemini" or "parser"
    gemini_key_set: bool
    stt_available: bool = False  # POST /api/stt works (for browsers without their own recogniser)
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
    autopay: bool = False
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


class TransferListOut(BaseModel):
    range: DateRange
    count: int
    items: list[TransferOut]


# --- loans with people -------------------------------------------------------

from .models import LoanDirection, RatePeriod  # noqa: E402


class LoanIn(BaseModel):
    """Body of POST /api/loans and PUT /api/loans/{id}.

    `rate` is simple interest in percent per `rate_period`; 0 means no interest.
    Example: {"direction": "LENT", "person": "Ravi", "amount": 50000, "account_id": 2,
              "date": "2026-06-01", "due_date": "2026-12-01", "rate": 2, "rate_period": "MONTH"}
    """

    direction: LoanDirection
    person: str = Field(min_length=1, max_length=60)
    amount: float = Field(gt=0, le=10_000_000)
    account_id: int
    date: date
    due_date: date | None = None
    rate: float = Field(default=0, ge=0, le=100)
    rate_period: RatePeriod = RatePeriod.MONTH
    note: str = Field(default="", max_length=200)

    @field_validator("person", "note")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()


class RepaymentIn(BaseModel):
    """Body of POST /api/loans/{id}/repayments and PUT .../repayments/{rid}."""

    amount: float = Field(gt=0, le=10_000_000)
    account_id: int
    date: date


class RepaymentOut(BaseModel):
    id: int
    date: date
    amount: int | float
    account_id: int
    principal: int | float  # the part that reduced the loan
    interest: int | float  # the part that paid interest
    is_latest: bool = False  # only the latest repayment can be changed or deleted
    created_by: PersonOut | None = None


class SplitOut(BaseModel):
    """How a repayment of `amount` on `date` would be used."""

    amount: int | float
    interest: int | float
    principal: int | float
    left_after: int | float  # loan amount still owed afterwards
    total_due: int | float  # owed on that date before this repayment (loan + interest)


class LoanOut(BaseModel):
    id: int
    direction: LoanDirection
    person: str
    amount: int | float  # the loan amount
    account_id: int
    date: date
    due_date: date | None = None
    rate: float  # percent per rate_period; 0 = no interest
    rate_period: RatePeriod
    note: str
    closed: bool
    created_by: PersonOut | None = None
    # worked out today
    principal_left: int | float
    interest_due: int | float  # interest so far that is not paid yet
    total_due: int | float  # principal_left + interest_due
    interest_total: int | float  # all interest so far, paid or not
    repaid: int | float  # everything paid back so far
    overdue: bool
    days_overdue: int = 0
    repayment_count: int = 0
    repayments: list[RepaymentOut] | None = None  # only on GET /api/loans/{id}


class LoanListOut(BaseModel):
    totals: LoanTotals
    items: list[LoanOut]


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
    field: Literal["account", "category"]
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


class AiOut(BaseModel):
    # control: the user said yes / no / undo / close / "what are the options" in words the
    # app's quick list missed; the AI recognised it. The frontend acts on `intent`.
    # chat: small talk ("how are you", "thank you", "what can you do"); `intent` is the topic.
    # A card in progress is sent back unchanged in `card` / `cards`.
    action: Literal["ask", "confirm", "answer", "error", "control", "chat"]
    request_id: int
    engine: str  # "parser", "gemini", "gemma"
    speak_text: str  # read aloud by the phone; fixed template, never AI-written
    card: Card | None = None  # ask: card so far; confirm: the complete card
    missing: Literal["amount", "account", "category", "account_name"] | None = None  # ask only
    options: list[Option] = Field(default_factory=list)  # ask account/category: big buttons
    unusual: bool = False  # confirm: amount > 10x the category's usual amount
    usual_amount: int | float | None = None
    answer: Answer | None = None  # answer only
    # error only. balance: a change was refused because it would break the account's balance rule
    # read_only / owner_only / not_your_entry: the person's role in the book does not allow it
    error_code: Literal["not_understood", "ai_busy", "balance", "read_only", "owner_only", "not_your_entry"] | None = None
    # control only. open: go to `target` (add | history | home | accounts | settings), with `card`
    # to prefill the form; set_language: switch the app to `target` (en | ta).
    intent: Literal["confirm", "cancel", "undo", "close", "list_options", "open", "set_language",
                    "greeting", "how_are_you", "thanks", "who_are_you", "help", "bye", "praise", "sorry",
                    "date"] | None = None
    target: str | None = None
    # Several entries at once: every card (confirm), or the cards so far (ask, with
    # item_index = the card the question is about). Empty for a single entry.
    cards: list[Card] = Field(default_factory=list)
    item_index: int | None = None
    # confirm only: what "yes" does. create = POST the card(s); edit = PUT `card` on
    # `target_id` (keeping `source`); delete = DELETE `target_id`. `original` is the
    # entry as saved, to show what changes and to undo.
    op: Literal["create", "edit", "delete", "add_account"] = "create"
    target_id: int | None = None
    original: Card | None = None
    source: str | None = None
    new_account: NewAccount | None = None  # add_account (confirm) or its draft (ask account_name)
    focus_id: int | None = None  # answer: the one entry it was about, for "delete it" / "change it"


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

_EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class OtpRequestIn(BaseModel):
    email: str = Field(max_length=254, pattern=_EMAIL)

    @field_validator("email", mode="before")
    @classmethod
    def _trim(cls, v):
        return v.strip() if isinstance(v, str) else v


class OtpRequestOut(BaseModel):
    """`delivery` says where the code went. "screen": email is not set up on this
    server, so the code is in `code` and the login screen shows it."""

    delivery: Literal["email", "screen"]
    is_new: bool  # no account with this email yet: the next step also asks for a name
    code: str | None = None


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
    email: str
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
    email: str | None  # None: a family code anyone with it can use
    code: str
    invited_by: str
    expires_at: datetime
    uses: int = 0


class MeOut(BaseModel):
    user: UserOut
    books: list[BookOut]
    invites: list[InviteOut]  # invitations addressed to this person's email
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
    email: str
    role: Role
    is_you: bool = False


class MemberPatch(BaseModel):
    role: Role


class InviteIn(BaseModel):
    role: Role
    email: str | None = Field(default=None, max_length=254, pattern=_EMAIL)

    @field_validator("email", mode="before")
    @classmethod
    def _trim(cls, v):
        return (v.strip() or None) if isinstance(v, str) else v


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
