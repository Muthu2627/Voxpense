"""Signing in with an email code, and staying signed in.

Login code (OTP): six digits, valid for 10 minutes, five wrong tries, stored only as
a hash. A new code can be asked for after 30 seconds, at most ten times an hour
per email address.

Session: once the code is right the browser gets a cookie with a random token. Only
the token's hash is stored, so reading the database does not let anyone sign in.
The session lasts SESSION_DAYS (90) from its last use.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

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


def clean_email(email: str) -> str:
    return email.strip().lower()


def _hash(*parts: str) -> str:
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()


# --- login codes -------------------------------------------------------------


def new_code(db: Session, email: str) -> str:
    """Make a login code for this email and return it (to be emailed or shown)."""
    latest = db.scalar(select(OtpCode).where(OtpCode.email == email).order_by(OtpCode.id.desc()).limit(1))
    if latest is not None:
        wait = RESEND_SECONDS - (now() - aware(latest.created_at)).total_seconds()
        if wait > 0:
            raise ApiError(429, f"Wait {int(wait) + 1} seconds before asking for another code.", "otp_wait", wait=int(wait) + 1)
    hour_ago = now() - timedelta(hours=1)
    recent = db.scalars(
        select(OtpCode.created_at).where(OtpCode.email == email, OtpCode.created_at > hour_ago).order_by(OtpCode.id)
    ).all()
    if len(recent) >= CODES_PER_HOUR:
        # Room opens up when the oldest code of the hour is an hour old.
        minutes = max(1, int((aware(recent[0]) + timedelta(hours=1) - now()).total_seconds() // 60) + 1)
        raise ApiError(
            429,
            f"Too many codes were asked for this email. Try again in {minutes} minutes.",
            "otp_limit",
            minutes=minutes,
        )

    code = f"{secrets.randbelow(1_000_000):06d}"
    db.add(OtpCode(email=email, code_hash=_hash(email, code), expires_at=now() + timedelta(minutes=CODE_MINUTES)))
    db.commit()
    return code


def check_code(db: Session, email: str, code: str) -> None:
    """Raise unless `code` is the latest unused code for this email. A right code is used up."""
    row = db.scalar(
        select(OtpCode).where(OtpCode.email == email, OtpCode.used_at.is_(None)).order_by(OtpCode.id.desc()).limit(1)
    )
    if row is None:
        raise ApiError(400, "Ask for a code first.", "otp_invalid", field="code")
    if aware(row.expires_at) < now():
        raise ApiError(400, "That code has expired. Ask for a new one.", "otp_expired", field="code")
    if row.attempts >= CODE_TRIES:
        raise ApiError(429, "Too many wrong tries. Ask for a new code.", "otp_too_many", field="code")
    if not secrets.compare_digest(row.code_hash, _hash(email, code.strip())):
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
