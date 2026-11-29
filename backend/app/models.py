"""The four tables of the prototype. One default book, no users.

Money is stored as integer paise (₹1 = 100 paise) so sums are exact.
The API layer (schemas.py) converts to and from rupees.
"""

from __future__ import annotations

import enum
from datetime import date, datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# --- enums (stored as plain strings in SQLite) -------------------------------


class AccountType(str, enum.Enum):
    CASH = "CASH"
    BANK = "BANK"
    DEBIT_CARD = "DEBIT_CARD"
    UPI = "UPI"
    CREDIT_CARD = "CREDIT_CARD"
    LOAN = "LOAN"
    INVESTMENT = "INVESTMENT"
    OTHER = "OTHER"


# Balances of these account types are money owed, shown as "due" in the UI.
OWED_TYPES = {AccountType.CREDIT_CARD, AccountType.LOAN}


class EntryKind(str, enum.Enum):
    EXPENSE = "EXPENSE"
    INCOME = "INCOME"


class EntrySource(str, enum.Enum):
    AI_SPEECH = "AI_SPEECH"  # spoken into the voice panel
    AI_TEXT = "AI_TEXT"  # typed into the voice panel (e.g. via Wispr Flow)
    FORM = "FORM"  # the manual add form


class RequestMode(str, enum.Enum):
    SPEECH = "SPEECH"
    TEXT = "TEXT"


class RequestOutcome(str, enum.Enum):
    PENDING = "PENDING"  # /api/ai answered, user has not decided yet
    CONFIRMED = "CONFIRMED"  # saved as understood
    EDITED = "EDITED"  # saved after the user corrected the card
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"  # not understood twice; offered the form
    ANSWERED = "ANSWERED"  # a question, answered aloud
    UNDONE = "UNDONE"  # saved, then removed within the undo window


def _enum(e: type[enum.Enum]) -> Enum:
    # Store the enum *value* ("CASH"), not the Python member name, and skip
    # the CHECK constraint so adding a value later needs no migration.
    return Enum(e, native_enum=False, values_callable=lambda x: [m.value for m in x], create_constraint=False, length=20)


# --- tables ------------------------------------------------------------------


class Account(Base):
    __tablename__ = "accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(60), nullable=False)  # stored exactly as the request sent it
    type: Mapped[AccountType] = mapped_column(_enum(AccountType), nullable=False)
    # Negative for CREDIT_CARD / LOAN: the amount owed when the book started.
    opening_paise: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    bill_day: Mapped[int | None] = mapped_column(Integer)  # credit cards only
    due_day: Mapped[int | None] = mapped_column(Integer)
    autopay: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Words the parser matches against the spoken sentence, e.g. ["cash", "கையில"].
    keywords: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    transactions: Mapped[list[Transaction]] = relationship(back_populates="account")

    @property
    def is_owed(self) -> bool:
        return self.type in OWED_TYPES


# Unique account name, ignoring case ("Cash" and "cash" are the same account).
Index("ux_accounts_name_lower", Account.name.collate("NOCASE"), unique=True)


class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[EntryKind] = mapped_column(_enum(EntryKind), nullable=False)
    name: Mapped[str] = mapped_column(String(60), nullable=False)  # stored exactly as the request sent it
    # Stable id of a category the app created ("food_dining"): its name is shown in the
    # app language (app/i18n.py, frontend i18n files) and it picks the icon. NULL for a
    # category the user created, whose `name` is shown as typed. Renaming a system
    # category should clear it, so the user's own name wins.
    key: Mapped[str | None] = mapped_column(String(40))
    color: Mapped[str] = mapped_column(String(20), nullable=False, default="--c1")  # CSS token
    keywords: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    transactions: Mapped[list[Transaction]] = relationship(back_populates="category")


Index("ux_categories_key", Category.key, unique=True)  # NULLs (user categories) don't clash


class Transaction(Base):
    __tablename__ = "transactions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    type: Mapped[EntryKind] = mapped_column(_enum(EntryKind), nullable=False)
    amount_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    note: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    source: Mapped[EntrySource] = mapped_column(_enum(EntrySource), nullable=False, default=EntrySource.FORM)
    # The voice request that produced this entry, if any (for the usage log).
    ai_request_id: Mapped[int | None] = mapped_column(ForeignKey("ai_requests.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    account: Mapped[Account] = relationship(back_populates="transactions")
    category: Mapped[Category] = relationship(back_populates="transactions")

    __table_args__ = (
        Index("ix_transactions_date", "date"),
        Index("ix_transactions_account_id", "account_id"),
        Index("ix_transactions_category_id", "category_id"),
    )


class AiRequest(Base):
    """One row per voice/text request to /api/ai. Shown as the usage log."""

    __tablename__ = "ai_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    mode: Mapped[RequestMode] = mapped_column(_enum(RequestMode), nullable=False)
    lang: Mapped[str] = mapped_column(String(8), nullable=False, default="en")  # en, ta, mixed
    action: Mapped[str | None] = mapped_column(String(16))  # create, fetch, unknown
    outcome: Mapped[RequestOutcome] = mapped_column(
        _enum(RequestOutcome), nullable=False, default=RequestOutcome.PENDING
    )
    followups: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    edited: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    engine: Mapped[str] = mapped_column(String(16), nullable=False, default="parser")  # gemini, gemma, parser
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    # What the user said or typed, one line per turn, exactly as it arrived. Kept for
    # requests that went wrong (not understood, unfinished, cancelled, corrected), so the
    # phrases can be fixed later; dropped once a request ends well unless LOG_AI_TEXT=true.
    text: Mapped[str | None] = mapped_column(Text)
    reply: Mapped[str | None] = mapped_column(Text)  # the assistant's last reply
    misses: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # turns not understood

    def add_turn(self, said: str) -> None:
        """Remember one thing the user said or typed (see `text`)."""
        from .config import settings

        if not (settings.log_missed_text or settings.log_ai_text):
            return
        self.text = "\n".join([self.text, said]) if self.text else said
        self.text = self.text[-2000:]

    def ended_well(self) -> None:
        """Saved or answered as understood: the words are no longer needed (privacy),
        unless LOG_AI_TEXT=true or something went wrong on the way."""
        from .config import settings

        if not settings.log_ai_text and not self.misses and not self.edited:
            self.text = None
    transaction_id: Mapped[int | None] = mapped_column(Integer)  # set when the card is saved
