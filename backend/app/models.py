"""Tables: people (users, sessions, login codes), books and who is in them, and the
four tables of money data, each row of which belongs to one book.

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

from .db import Base, BookScoped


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


class LoanDirection(str, enum.Enum):
    LENT = "LENT"  # money given to someone, to come back
    BORROWED = "BORROWED"  # money taken from someone, to give back


class RatePeriod(str, enum.Enum):
    MONTH = "MONTH"  # "2% a month", how hand loans are spoken of
    YEAR = "YEAR"  # "12% a year"


class InterestKind(str, enum.Enum):
    SIMPLE = "SIMPLE"  # interest on the loan amount still owed only
    COMPOUND = "COMPOUND"  # interest on everything owed: loan amount + interest not yet paid


class CloseKind(str, enum.Enum):
    SETTLED = "SETTLED"  # paid back in full
    WRITTEN_OFF = "WRITTEN_OFF"  # closed with something still owed: lent -> expense, borrowed -> income


class AutoEntry(str, enum.Enum):
    """Entries the app writes itself (Transaction.auto). They are worked out again
    whenever the loan changes, so they can't be edited by hand."""

    INTEREST = "INTEREST"  # loan interest, or credit card interest (app/cards.py)
    WRITE_OFF = "WRITE_OFF"
    LATE_FEE = "LATE_FEE"  # credit card bill not paid by its due date (app/cards.py)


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


class Role(str, enum.Enum):
    """What a person may do in a book."""

    OWNER = "OWNER"  # everything: accounts, sharing, sample data, any entry
    MEMBER = "MEMBER"  # adds entries; edits and deletes only their own
    VIEWER = "VIEWER"  # reads only


def _enum(e: type[enum.Enum]) -> Enum:
    # Store the enum *value* ("CASH"), not the Python member name, and skip
    # the CHECK constraint so adding a value later needs no migration.
    return Enum(e, native_enum=False, values_callable=lambda x: [m.value for m in x], create_constraint=False, length=20)


# --- people and books ----------------------------------------------------------


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # A person signs in with a mobile number or an email address: one of the two is set,
    # and it is how they are found again (and invited). Nobody has both, for now.
    phone: Mapped[str | None] = mapped_column(String(20), unique=True)  # "+919876543210"
    email: Mapped[str | None] = mapped_column(String(254), index=True)  # always lower case; unique by ux_users_email
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    # The app language this person reads: "en" or "ta". Theirs in every book, on every device.
    lang: Mapped[str] = mapped_column(String(8), nullable=False, default="en", server_default="en")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Declared as an index (not `unique=True` on the column) so a database made before
    # emails came back gets it from db._add_missing_indexes().
    __table_args__ = (Index("ux_users_email", "email", unique=True),)


class OtpCode(Base):
    """A login code for a mobile number or an email address. Texted by Message Central:
    `verification_id` is its reference and the code itself never reaches this app.
    Emailed, or shown on screen (nothing set up): only the code's hash is stored."""

    __tablename__ = "otp_codes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    phone: Mapped[str | None] = mapped_column(String(20), index=True)
    email: Mapped[str | None] = mapped_column(String(254), index=True)
    code_hash: Mapped[str | None] = mapped_column(String(64))
    verification_id: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # wrong tries so far
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuthSession(Base):
    """A signed-in browser. The cookie holds a random token; only its hash is stored."""

    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    user: Mapped[User] = relationship()


class Book(Base):
    """One family's money notebook: its accounts, categories, entries and voice requests."""

    __tablename__ = "books"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)  # who created it
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    members: Mapped[list[BookMember]] = relationship(back_populates="book", cascade="all, delete-orphan")


class BookMember(Base):
    """A person in a book, with their role and their own settings for that book."""

    __tablename__ = "book_members"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    role: Mapped[Role] = mapped_column(_enum(Role), nullable=False)
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    # This person's settings in this book: {"auto_listen": bool, "read_aloud": bool}
    settings: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    book: Mapped[Book] = relationship(back_populates="members")
    user: Mapped[User] = relationship()

    __table_args__ = (Index("ux_book_members_book_user", "book_id", "user_id", unique=True),)


class Invite(Base):
    """An invitation to a book. With `phone` or `email` it is for that person, who signs
    in with that number or address and accepts it in the app. With neither, `code` is a
    family code several people can use until it expires or is cancelled."""

    __tablename__ = "invites"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), nullable=False, index=True)
    role: Mapped[Role] = mapped_column(_enum(Role), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20), index=True)
    email: Mapped[str | None] = mapped_column(String(254), index=True)
    code: Mapped[str] = mapped_column(String(16), nullable=False, unique=True)
    invited_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # A personal invite ends when it is accepted or declined; a family code only when cancelled.
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    uses: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # people who joined with it

    book: Mapped[Book] = relationship()
    inviter: Mapped[User] = relationship()


# --- money data: every row belongs to one book (BookScoped, see db.py) ---------


class Account(BookScoped, Base):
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
    # credit cards: interest a month on a bill not paid in full is `rate_bp` (350 = 3.5%),
    # a late fee when not even the minimum is paid by the due date, and the first bill
    # day those charges count from. See app/cards.py.
    late_fee_paise: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    charges_from: Mapped[date | None] = mapped_column(Date)
    # --- loan accounts only (type LOAN). A loan with a person or a bank is an account:
    # lent money is a positive balance (to come back), borrowed money a negative one.
    # Money given or received is a transfer; interest is an income (lent) or expense
    # (borrowed) entry on this account, written by app/loans.py. See that module.
    loan_direction: Mapped[LoanDirection | None] = mapped_column(_enum(LoanDirection))
    rate_bp: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 200 = 2% per rate_period
    rate_period: Mapped[RatePeriod | None] = mapped_column(_enum(RatePeriod))
    interest_kind: Mapped[InterestKind | None] = mapped_column(_enum(InterestKind))
    interest_day: Mapped[int | None] = mapped_column(Integer)  # day of the month interest is added; None: the start day
    start_date: Mapped[date | None] = mapped_column(Date)
    loan_due: Mapped[date | None] = mapped_column(Date)
    closed_on: Mapped[date | None] = mapped_column(Date)  # inactive from this day (any account type)
    close_kind: Mapped[CloseKind | None] = mapped_column(_enum(CloseKind))
    note: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    # Words the parser matches against the spoken sentence, e.g. ["cash", "கையில"].
    keywords: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    transactions: Mapped[list[Transaction]] = relationship(back_populates="account")
    creator: Mapped[User | None] = relationship()

    @property
    def is_owed(self) -> bool:
        """Credit cards and borrowed loans: the balance is money owed (zero or below)."""
        return self.type in OWED_TYPES and self.loan_direction != LoanDirection.LENT

    @property
    def is_loan(self) -> bool:
        return self.type == AccountType.LOAN

    @property
    def is_closed(self) -> bool:
        return self.closed_on is not None


# Unique account name within a book, ignoring case ("Cash" and "cash" are the same account).
Index("ux_accounts_book_name", Account.book_id, Account.name.collate("NOCASE"), unique=True)


class Category(BookScoped, Base):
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


# One of each system category per book; NULLs (user categories) don't clash.
Index("ux_categories_book_key", Category.book_id, Category.key, unique=True)


class Transaction(BookScoped, Base):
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
    # Set on entries the app writes itself (loan interest, a write-off); None for everything a person adds.
    auto: Mapped[AutoEntry | None] = mapped_column(_enum(AutoEntry))
    # Who added it (shown as "added by" in a shared book). Set when the row is saved.
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    account: Mapped[Account] = relationship(back_populates="transactions")
    category: Mapped[Category] = relationship(back_populates="transactions")
    creator: Mapped[User | None] = relationship()

    __table_args__ = (
        Index("ix_transactions_date", "date"),
        Index("ix_transactions_account_id", "account_id"),
        Index("ix_transactions_category_id", "category_id"),
    )


class AiRequest(BookScoped, Base):
    """One row per voice/text request to /api/ai. Shown as the usage log."""

    __tablename__ = "ai_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))  # who asked
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    mode: Mapped[RequestMode] = mapped_column(_enum(RequestMode), nullable=False)
    lang: Mapped[str] = mapped_column(String(8), nullable=False, default="en")  # en, ta, mixed
    action: Mapped[str | None] = mapped_column(String(16))  # create, fetch, unknown
    outcome: Mapped[RequestOutcome] = mapped_column(
        _enum(RequestOutcome), nullable=False, default=RequestOutcome.PENDING
    )
    followups: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    edited: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    engine: Mapped[str] = mapped_column(String(16), nullable=False, default="parser")  # gemini, gemini-backup, parser, tap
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


class Transfer(BookScoped, Base):
    """Money moved between two of the book's own accounts (bank to cash, bank to card).
    It changes both balances and is neither spending nor income."""

    __tablename__ = "transfers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    from_account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False, index=True)
    to_account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False, index=True)
    amount_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    note: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    creator: Mapped[User | None] = relationship()
