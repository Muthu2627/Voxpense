"""Signing in with a code sent to a mobile number (the default) or an email address,
and staying signed in.

A `Login` is the one thing a person signs in with: a phone ("+919876543210") or an
email (lower case). Login code (OTP): six digits, five wrong tries, at most ten codes
an hour per login.
  - Phone, SMS set up (otp.py, Message Central): Message Central makes, texts and
    checks the code; this app keeps only its verification id. A new code after 60 s.
  - Email, SMTP set up (mailer.py): the code is made here, emailed, and stored only as
    a hash, valid for 10 minutes. A new code after 30 s.
  - Not set up: made here as for email, and shown on the login screen instead.

Session: once the code is right the browser gets a cookie with a random token. Only
the token's hash is stored, so reading the database does not let anyone sign in.
The session lasts SESSION_DAYS (90) from its last use.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import mailer, otp
from .config import settings
from .errors import ApiError
from .models import AuthSession, OtpCode, User

COOKIE = "vox_session"
CODE_MINUTES = 10
CODE_TRIES = 5
RESEND_SECONDS = 30
CODES_PER_HOUR = 10


def now() -> datetime:
    return datetime.now(timezone.utc)


def aware(value: datetime) -> datetime:
    """SQLite hands datetimes back without a timezone; they were stored as UTC."""
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


COUNTRY = "91"  # a number typed without a country code is Indian
_MOBILE = re.compile(r"^[6-9]\d{9}$")  # Indian mobiles: ten digits, the first 6-9


def clean_phone(raw: str) -> str:
    """"98765 43210", "098765-43210", "+91 98765 43210", "0091 98765 43210" -> "+919876543210".
    Raises ValueError (pydantic turns it into a 422 on the `phone` field). Indian mobiles
    only for now: a number with another country code is refused with a clear message."""
    digits = re.sub(r"[\s().\-]", "", raw or "")
    if digits.startswith("00"):
        digits = "+" + digits[2:]
    if digits.startswith("+"):
        digits = digits[1:]
        if not digits.startswith(COUNTRY):
            raise ValueError("Only Indian mobile numbers (+91) can sign in for now.")
        digits = digits[len(COUNTRY) :]
    elif digits.isdigit():
        digits = digits.lstrip("0")
        if len(digits) == 12 and digits.startswith(COUNTRY):
            digits = digits[len(COUNTRY) :]
    if not _MOBILE.match(digits):
        raise ValueError("Enter a 10-digit mobile number, like 98765 43210.")
    return f"+{COUNTRY}{digits}"


def pretty_phone(phone: str) -> str:
    """"+919876543210" -> "+91 98765 43210", for messages."""
    if phone.startswith(f"+{COUNTRY}") and len(phone) == 13:
        return f"+{COUNTRY} {phone[3:8]} {phone[8:]}"
    return phone


def clean_email(email: str) -> str:
    """Trimmed and lower case. Raises ValueError (a 422 on the `email` field) when it is not one."""
    value = (email or "").strip().lower()
    if not _EMAIL.match(value):
        raise ValueError("Enter an email address, like name@example.com.")
    return value


_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _hash(*parts: str) -> str:
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()


# --- who is signing in ---------------------------------------------------------


@dataclass(frozen=True)
class Login:
    """What a person signs in with: exactly one of `phone` ("+919876543210") or `email`."""

    phone: str | None = None
    email: str | None = None

    @property
    def value(self) -> str:
        return self.phone or self.email or ""

    @property
    def pretty(self) -> str:
        return pretty_phone(self.phone) if self.phone else (self.email or "")

    def where(self, model):
        """SQL condition matching this login on a model with `phone` and `email` columns
        (User, OtpCode, Invite). Never `column == None`, which would match family codes."""
        return model.phone == self.phone if self.phone else model.email == self.email

    def fields(self) -> dict:
        """Keyword arguments to create a row for this login."""
        return {"phone": self.phone} if self.phone else {"email": self.email}


def login_of(user: User) -> Login:
    return Login(phone=user.phone) if user.phone else Login(email=user.email)


# --- which ways in are set up --------------------------------------------------


def methods() -> dict:
    """How each way of signing in works on this server, for the login screen:
    {"phone": "sms"|"screen"|"off", "email": "email"|"screen"|"off", "default": "phone"|"email"}.
    "screen" means the code is shown on the login screen (nothing set up, see config.py)."""
    phone = "sms" if otp.sender() is not None else "screen" if settings.otp_on_screen else "off"
    email = "email" if settings.email_enabled else "screen" if settings.otp_on_screen else "off"
    return {"phone": phone, "email": email, "default": "email" if phone == "off" and email != "off" else "phone"}


def delivery_for(login: Login) -> str:
    """"sms", "email" or "screen": how a code for this login goes out. Raises 503 when
    that way in is not set up on this server."""
    way = methods()["phone" if login.phone else "email"]
    if way == "off":
        what = "mobile number" if login.phone else "email"
        raise ApiError(503, f"Signing in by {what} is not set up on this server.", "method_unavailable", field="phone" if login.phone else "email")
    return way


# --- login codes -------------------------------------------------------------


def resend_seconds(login: Login) -> int:
    """How long to wait before asking for another code for the same login."""
    return otp.RESEND_SECONDS if login.phone and otp.sender() is not None else RESEND_SECONDS


class SendError(RuntimeError):
    """The code could not be sent (SMS or email)."""


def new_code(db: Session, login: Login) -> str | None:
    """Make a login code for this login and send it. Returns None when it was texted or
    emailed, or the code itself when it is to be shown on screen.
    Raises SendError when it could not be sent (nothing is stored then)."""
    latest = db.scalar(select(OtpCode).where(login.where(OtpCode)).order_by(OtpCode.id.desc()).limit(1))
    if latest is not None:
        wait = resend_seconds(login) - (now() - aware(latest.created_at)).total_seconds()
        if wait > 0:
            raise ApiError(429, f"Wait {int(wait) + 1} seconds before asking for another code.", "otp_wait", wait=int(wait) + 1)
    hour_ago = now() - timedelta(hours=1)
    recent = db.scalars(
        select(OtpCode.created_at).where(login.where(OtpCode), OtpCode.created_at > hour_ago).order_by(OtpCode.id)
    ).all()
    if len(recent) >= CODES_PER_HOUR:
        # Room opens up when the oldest code of the hour is an hour old.
        minutes = max(1, int((aware(recent[0]) + timedelta(hours=1) - now()).total_seconds() // 60) + 1)
        raise ApiError(
            429,
            f"Too many codes were asked for this {'number' if login.phone else 'email'}. Try again in {minutes} minutes.",
            "otp_limit",
            minutes=minutes,
        )

    expires = now() + timedelta(minutes=CODE_MINUTES)
    way = delivery_for(login)
    if way == "sms":
        try:
            verification_id = otp.sender().send(login.phone)
        except otp.SendError as exc:
            raise SendError(str(exc)) from exc
        db.add(OtpCode(**login.fields(), verification_id=verification_id, expires_at=expires))
        db.commit()
        return None
    code = f"{secrets.randbelow(1_000_000):06d}"
    if way == "email" and not mailer.send_login_code(login.email, code):
        raise SendError("the email could not be sent")
    db.add(OtpCode(**login.fields(), code_hash=_hash(login.value, code), expires_at=expires))
    db.commit()
    return None if way == "email" else code


def check_code(db: Session, login: Login, code: str) -> None:
    """Raise unless `code` is the latest unused code for this login. A right code is used up."""
    row = db.scalar(
        select(OtpCode).where(login.where(OtpCode), OtpCode.used_at.is_(None)).order_by(OtpCode.id.desc()).limit(1)
    )
    if row is None:
        raise ApiError(400, "Ask for a code first.", "otp_invalid", field="code")
    if aware(row.expires_at) < now():
        raise ApiError(400, "That code has expired. Ask for a new one.", "otp_expired", field="code")
    if row.attempts >= CODE_TRIES:
        raise ApiError(429, "Too many wrong tries. Ask for a new code.", "otp_too_many", field="code")
    code = code.strip()
    if row.verification_id:
        # Message Central sent the code, so Message Central checks it.
        sender = otp.sender()
        try:
            result = sender.validate(row.verification_id, code) if sender is not None else "expired"
        except otp.SendError as exc:
            raise ApiError(503, "The code could not be checked. Please try again in a minute.", "sms_failed") from exc
        if result == "expired":
            raise ApiError(400, "That code has expired. Ask for a new one.", "otp_expired", field="code")
        if result == "used":
            raise ApiError(400, "Ask for a code first.", "otp_invalid", field="code")
        if result == "too_many":
            row.attempts = CODE_TRIES
            db.commit()
            raise ApiError(429, "Too many wrong tries. Ask for a new code.", "otp_too_many", field="code")
        right = result == "ok"
    else:
        right = secrets.compare_digest(row.code_hash or "", _hash(login.value, code))
    if not right:
        row.attempts += 1
        db.commit()
        raise ApiError(400, "That code is not right.", "otp_invalid", field="code", tries_left=CODE_TRIES - row.attempts)
    row.used_at = now()
    db.commit()


# --- sessions ----------------------------------------------------------------


def start_session(db: Session, user: User, response: Response) -> None:
    """Sign this browser in: store a session and set its cookie."""
    token = secrets.token_urlsafe(32)
    lifetime = timedelta(days=settings.session_days)
    db.add(AuthSession(token_hash=_hash(token), user_id=user.id, expires_at=now() + lifetime))
    user.last_login_at = now()
    db.commit()
    response.set_cookie(
        COOKIE,
        token,
        max_age=int(lifetime.total_seconds()),
        httponly=True,  # scripts on the page cannot read it
        samesite="lax",
        secure=settings.secure_cookies,
        path="/",
    )


def session_for(db: Session, token: str | None) -> AuthSession | None:
    """The live session for a cookie token, or None. Using it keeps it alive."""
    if not token:
        return None
    row = db.scalar(select(AuthSession).where(AuthSession.token_hash == _hash(token)))
    if row is None:
        return None
    if aware(row.expires_at) < now():
        db.delete(row)
        db.commit()
        return None
    # Slide the expiry at most once a day, so reading pages doesn't write to the database.
    if now() - aware(row.last_seen_at) > timedelta(days=1):
        row.last_seen_at = now()
        row.expires_at = now() + timedelta(days=settings.session_days)
        db.commit()
    return row


def end_session(db: Session, token: str | None, response: Response) -> None:
    if token:
        row = db.scalar(select(AuthSession).where(AuthSession.token_hash == _hash(token)))
        if row is not None:
            db.delete(row)
            db.commit()
    response.delete_cookie(COOKIE, path="/")
