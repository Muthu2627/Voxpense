"""Books: creating one, the three-book limit, a person's settings in a book.

A person can be in at most MAX_BOOKS books, counting the ones they created and the
ones they joined. A new book starts with a Cash account and the standard categories.
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import db as database
from .errors import ApiError
from .models import Book, BookMember, Role, User
from .seed import clear_book, ensure_baseline

MAX_BOOKS = 3

# A person's own settings inside a book, with the values a new membership starts from.
DEFAULT_SETTINGS = {"lang": "en", "auto_listen": False, "read_aloud": True}


def clean_settings(values: dict | None, base: dict | None = None) -> dict:
    """Known keys only, with the right types; unknown or wrong values are dropped."""
    out = dict(DEFAULT_SETTINGS, **(base or {}))
    for key, value in (values or {}).items():
        if key == "lang" and value in ("en", "ta"):
            out[key] = value
        elif key in ("auto_listen", "read_aloud") and isinstance(value, bool):
            out[key] = value
    return out


def book_count(db: Session, user_id: int) -> int:
    return db.scalar(select(func.count(BookMember.id)).where(BookMember.user_id == user_id)) or 0


def assert_room(db: Session, user_id: int) -> None:
    if book_count(db, user_id) >= MAX_BOOKS:
        raise ApiError(
            409, f"You can be in at most {MAX_BOOKS} books. Leave or delete one first.", "book_limit", limit=MAX_BOOKS
        )


def create_book(db: Session, user: User, name: str, settings: dict | None = None) -> Book:
    """A new book owned by `user`, with the baseline (Cash + categories)."""
    assert_room(db, user.id)
    book = Book(name=name.strip()[:60] or "My book", owner_id=user.id)
    book.members.append(BookMember(user_id=user.id, role=Role.OWNER, settings=clean_settings(settings)))
    db.add(book)
    db.commit()
    # The baseline rows belong to the new book: write them through a session pointed at it.
    with database.SessionLocal() as scoped:
        database.use_book(scoped, book.id, user.id)
        ensure_baseline(scoped)
    return book


def join_book(db: Session, user: User, book_id: int, role: Role, settings: dict | None = None) -> BookMember:
    if db.scalar(select(BookMember.id).where(BookMember.book_id == book_id, BookMember.user_id == user.id)):
        raise ApiError(409, "You are already in this book.", "already_member")
    assert_room(db, user.id)
    member = BookMember(book_id=book_id, user_id=user.id, role=role, settings=clean_settings(settings))
    db.add(member)
    db.commit()
    return member


def delete_book(db: Session, book: Book) -> None:
    """Remove a book with everything in it."""
    with database.SessionLocal() as scoped:
        database.use_book(scoped, book.id)
        clear_book(scoped)
        scoped.commit()
    db.delete(book)  # members go with it (cascade); invites by the foreign key
    db.commit()
