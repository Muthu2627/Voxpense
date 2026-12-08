"""Who is asking, and for which book.

    current_user   the signed-in person (401 `auth_required` otherwise)
    book_ctx       that person, the book this request is about, and their role in it.
                   It also points the request's database session at that book, so
                   every query in the route only sees that book (see db.py).
    owner_only / can_write
                   role checks for routes that change things

The book comes from the `X-Book-Id` header; without it, the person's first book.
A book they are not in is refused: it never falls back to another book.
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import auth
from .db import get_db, use_book
from .errors import ApiError
from .models import Book, BookMember, Role, User


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    session = auth.session_for(db, request.cookies.get(auth.COOKIE))
    if session is None:
        raise ApiError(401, "Sign in to continue.", "auth_required")
    return session.user


@dataclass
class BookCtx:
    user: User
    book: Book
    member: BookMember

    @property
    def role(self) -> Role:
        return self.member.role

    @property
    def is_owner(self) -> bool:
        return self.role == Role.OWNER

    @property
    def can_write(self) -> bool:
        return self.role in (Role.OWNER, Role.MEMBER)

    def may_change(self, created_by: int | None) -> bool:
        """An Owner may change any entry; a Member only the ones they added."""
        return self.is_owner or (self.role == Role.MEMBER and created_by == self.user.id)


def memberships(db: Session, user_id: int) -> list[BookMember]:
    """The books a person is in, oldest membership first."""
    return list(db.scalars(select(BookMember).where(BookMember.user_id == user_id).order_by(BookMember.id)).all())


def book_ctx(
    x_book_id: int | None = Header(default=None),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> BookCtx:
    mine = memberships(db, user.id)
    if x_book_id is None:
        member = mine[0] if mine else None
    else:
        member = next((m for m in mine if m.book_id == x_book_id), None)
    if member is None:
        raise ApiError(403, "You are not in this book.", "not_member")
    use_book(db, member.book_id, user.id)
    db.info["role"] = member.role  # for code deep in a route that only has the session (routers/ai.py)
    return BookCtx(user=user, book=member.book, member=member)


def can_write(ctx: BookCtx = Depends(book_ctx)) -> BookCtx:
    """Owner or Member: may add entries."""
    if not ctx.can_write:
        raise ApiError(403, "You can only view this book.", "forbidden")
    return ctx


def owner_only(ctx: BookCtx = Depends(book_ctx)) -> BookCtx:
    if not ctx.is_owner:
        raise ApiError(403, "Only an owner of this book can do that.", "forbidden")
    return ctx
