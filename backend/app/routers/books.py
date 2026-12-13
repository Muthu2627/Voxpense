"""Books, the people in them, invitations, and a person's settings in a book.

    GET/POST   /api/books                         my books; create one (at most 3 in total)
    PATCH/DELETE /api/books/{id}                  rename / delete (owner)
    GET        /api/books/{id}/members            who is in it
    PATCH/DELETE /api/books/{id}/members/{user}   change a role / remove (owner); DELETE yourself = leave
    GET/POST   /api/books/{id}/invites            open invitations; invite (owner)
    DELETE     /api/books/{id}/invites/{invite}   cancel one (owner)
    GET        /api/invites/{code}                what a code leads to
    POST       /api/invites/accept {code}         join with a family code
    POST       /api/invites/{id}/accept|decline   answer an invitation addressed to my number or email
    GET/PATCH  /api/settings                      my settings in the current book

Roles: an Owner does everything; a Member adds entries and changes only their own;
a Viewer only reads. A book always keeps at least one Owner.
"""

from __future__ import annotations

import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import auth, books, mailer
from ..config import settings
from ..db import get_db
from ..deps import BookCtx, book_ctx, current_user
from ..errors import ApiError
from ..models import Book, BookMember, Invite, Role, User
from ..schemas import (
    BookIn,
    BookSettings,
    BookSettingsPatch,
    InviteAcceptIn,
    InviteAnswerIn,
    InviteIn,
    InviteOut,
    InvitePreview,
    MemberOut,
    MemberPatch,
    MeOut,
    ProfileIn,
)
from .auth import invite_out, me_out

router = APIRouter(prefix="/api", tags=["books"])

INVITE_DAYS = 7
# Letters and digits that are not mistaken for each other when read out or typed.
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


# --- helpers -----------------------------------------------------------------


def _membership(db: Session, book_id: int, user_id: int) -> BookMember:
    member = db.scalar(select(BookMember).where(BookMember.book_id == book_id, BookMember.user_id == user_id))
    if member is None:
        raise ApiError(403, "You are not in this book.", "not_member")
    return member


def _as_owner(db: Session, book_id: int, user: User) -> BookMember:
    member = _membership(db, book_id, user.id)
    if member.role != Role.OWNER:
        raise ApiError(403, "Only an owner of this book can do that.", "forbidden")
    return member


def _owner_count(db: Session, book_id: int) -> int:
    return (
        db.scalar(select(func.count(BookMember.id)).where(BookMember.book_id == book_id, BookMember.role == Role.OWNER))
        or 0
    )


def _open_invite(db: Session, *conditions) -> Invite:
    invite = db.scalar(select(Invite).where(*conditions))
    if invite is None or invite.closed_at is not None:
        raise ApiError(404, "This invitation is not valid any more.", "invite_invalid")
    if auth.aware(invite.expires_at) < auth.now():
        raise ApiError(410, "This invitation has expired. Ask for a new one.", "invite_expired")
    return invite


def _new_code(db: Session) -> str:
    while True:
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
        if db.scalar(select(Invite.id).where(Invite.code == code)) is None:
            return code


def _device(settings: BookSettingsPatch | None) -> dict | None:
    return settings.model_dump(exclude_none=True) if settings else None


# --- books -------------------------------------------------------------------


@router.get("/books", response_model=MeOut)
def list_books(user: User = Depends(current_user), db: Session = Depends(get_db)) -> MeOut:
    return me_out(db, user)


@router.post("/books", response_model=MeOut, status_code=201)
def create_book(body: BookIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> MeOut:
    books.create_book(db, user, body.name, _device(body.settings))
    return me_out(db, user)


@router.patch("/books/{book_id}", response_model=MeOut)
def rename_book(book_id: int, body: ProfileIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> MeOut:
    member = _as_owner(db, book_id, user)
    member.book.name = body.name
    db.commit()
    return me_out(db, user)


@router.delete("/books/{book_id}", response_model=MeOut)
def delete_book(book_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> MeOut:
    member = _as_owner(db, book_id, user)
    if books.book_count(db, user.id) <= 1:
        raise ApiError(409, "This is your only book. Create another one before deleting it.", "last_book")
    books.delete_book(db, member.book)
    return me_out(db, user)


# --- members -----------------------------------------------------------------


@router.get("/books/{book_id}/members", response_model=list[MemberOut])
def list_members(book_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[MemberOut]:
    _membership(db, book_id, user.id)
    rows = db.scalars(select(BookMember).where(BookMember.book_id == book_id).order_by(BookMember.id)).all()
    return [
        MemberOut(user_id=m.user_id, name=m.user.name, phone=m.user.phone, email=m.user.email, role=m.role, is_you=m.user_id == user.id)
        for m in rows
    ]


@router.patch("/books/{book_id}/members/{user_id}", response_model=list[MemberOut])
def change_role(
    book_id: int, user_id: int, body: MemberPatch, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> list[MemberOut]:
    _as_owner(db, book_id, user)
    target = db.scalar(select(BookMember).where(BookMember.book_id == book_id, BookMember.user_id == user_id))
    if target is None:
        raise ApiError(404, "That person is not in this book.", "not_found")
    if target.role == Role.OWNER and body.role != Role.OWNER and _owner_count(db, book_id) <= 1:
        raise ApiError(409, "A book needs at least one owner. Make someone else an owner first.", "last_owner")
    target.role = body.role
    db.commit()
    return list_members(book_id, user, db)


@router.delete("/books/{book_id}/members/{user_id}", response_model=MeOut)
def remove_member(book_id: int, user_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> MeOut:
    """An owner removes someone; anyone removes themselves (leaves the book)."""
    mine = _membership(db, book_id, user.id)
    if user_id != user.id and mine.role != Role.OWNER:
        raise ApiError(403, "Only an owner of this book can do that.", "forbidden")
    target = db.scalar(select(BookMember).where(BookMember.book_id == book_id, BookMember.user_id == user_id))
    if target is None:
        raise ApiError(404, "That person is not in this book.", "not_found")
    if target.role == Role.OWNER and _owner_count(db, book_id) <= 1:
        raise ApiError(409, "A book needs at least one owner. Make someone else an owner first.", "last_owner")
    if user_id == user.id and books.book_count(db, user.id) <= 1:
        raise ApiError(409, "This is your only book. Create or join another one before leaving it.", "last_book")
    db.delete(target)
    db.commit()
    return me_out(db, user)


# --- invitations -------------------------------------------------------------


@router.get("/books/{book_id}/invites", response_model=list[InviteOut])
def list_invites(book_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[InviteOut]:
    _as_owner(db, book_id, user)
    rows = db.scalars(
        select(Invite)
        .where(Invite.book_id == book_id, Invite.closed_at.is_(None), Invite.expires_at > auth.now())
        .order_by(Invite.id.desc())
    ).all()
    return [invite_out(i) for i in rows]


def _join_link(request: Request, code: str) -> str:
    """The link in an invitation email, or "" when the app's address isn't known.

    APP_URL is the address. On a developer's machine, where it is usually not set, the
    address the inviter's browser is on is used. Never on a public server: there the
    browser's word is not trusted to choose where an email from Voxpense points.
    """
    base = settings.app_url
    if not base and settings.app_env != "production":
        origin = request.headers.get("origin", "").rstrip("/")
        if origin.startswith(("http://", "https://")):
            base = origin
    return f"{base}/join/{code}" if base else ""


@router.post("/books/{book_id}/invites", response_model=InviteOut, status_code=201)
def invite(
    book_id: int, body: InviteIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> InviteOut:
    member = _as_owner(db, book_id, user)
    login = body.login  # phone "+91..." / email lower case, or None for a family code (schemas.InviteIn)
    if login:
        field = "phone" if login.phone else "email"
        already = db.scalar(
            select(BookMember.id).join(User, User.id == BookMember.user_id).where(BookMember.book_id == book_id, login.where(User))
        )
        if already is not None:
            raise ApiError(409, "That person is already in this book.", "already_member", field=field)
        # One open invitation per person per book: a new one replaces the old.
        for old in db.scalars(select(Invite).where(Invite.book_id == book_id, login.where(Invite), Invite.closed_at.is_(None))):
            old.closed_at = auth.now()
    row = Invite(
        book_id=book_id,
        role=body.role,
        **(login.fields() if login else {}),
        code=_new_code(db),
        invited_by=user.id,
        expires_at=auth.now() + timedelta(days=INVITE_DAYS),
    )
    db.add(row)
    db.commit()
    # An email invitation is emailed when email is set up (with a link to the app when its
    # address is known). Nothing is texted for a number (Message Central only sends codes):
    # the owner tells the person, who signs in with that number and finds the invitation
    # waiting (GET /api/auth/me -> invites).
    if login and login.email:
        mailer.send_invite(login.email, user.name, member.book.name, body.role.value, row.code, _join_link(request, row.code))
    return invite_out(row)


@router.delete("/books/{book_id}/invites/{invite_id}", status_code=204)
def cancel_invite(book_id: int, invite_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> Response:
    _as_owner(db, book_id, user)
    row = db.scalar(select(Invite).where(Invite.id == invite_id, Invite.book_id == book_id))
    if row is None:
        raise ApiError(404, "This invitation is not valid any more.", "invite_invalid")
    row.closed_at = auth.now()
    db.commit()
    return Response(status_code=204)


def _personal(row: Invite) -> bool:
    """For one person (by number or email), as opposed to a family code."""
    return bool(row.phone or row.email)


def _is_for(row: Invite, user: User) -> bool:
    if row.phone:
        return row.phone == user.phone
    if row.email:
        return row.email == user.email
    return True  # a family code is for anyone who has it


def _join(db: Session, user: User, row: Invite, settings: BookSettingsPatch | None) -> MeOut:
    if not _is_for(row, user):
        raise ApiError(403, "This invitation is for another mobile number or email.", "invite_invalid")
    books.join_book(db, user, row.book_id, row.role, _device(settings))
    row.uses += 1
    if _personal(row):  # for one person: used up. A family code stays open for the next person.
        row.closed_at = auth.now()
    db.commit()
    return me_out(db, user)


@router.post("/invites/accept", response_model=MeOut)
def accept_code(body: InviteAcceptIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> MeOut:
    row = _open_invite(db, Invite.code == body.code.strip().upper())
    return _join(db, user, row, body.settings)


@router.get("/invites/{code}", response_model=InvitePreview)
def preview_invite(code: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> InvitePreview:
    row = _open_invite(db, Invite.code == code.strip().upper())
    member = db.scalar(select(BookMember.id).where(BookMember.book_id == row.book_id, BookMember.user_id == user.id))
    return InvitePreview(
        book_name=row.book.name, role=row.role, invited_by=row.inviter.name, already_member=member is not None
    )


@router.post("/invites/{invite_id}/accept", response_model=MeOut)
def accept_invite(
    invite_id: int, body: InviteAnswerIn | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> MeOut:
    row = _open_invite(db, Invite.id == invite_id, auth.login_of(user).where(Invite))
    return _join(db, user, row, body.settings if body else None)


@router.post("/invites/{invite_id}/decline", response_model=MeOut)
def decline_invite(invite_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> MeOut:
    row = _open_invite(db, Invite.id == invite_id, auth.login_of(user).where(Invite))
    row.closed_at = auth.now()
    db.commit()
    return me_out(db, user)


# --- my settings in the current book -----------------------------------------


@router.get("/settings", response_model=BookSettings)
def get_settings(ctx: BookCtx = Depends(book_ctx)) -> BookSettings:
    return BookSettings(**books.clean_settings(ctx.member.settings))


@router.patch("/settings", response_model=BookSettings)
def update_settings(body: BookSettingsPatch, ctx: BookCtx = Depends(book_ctx), db: Session = Depends(get_db)) -> BookSettings:
    ctx.member.settings = books.clean_settings(body.model_dump(exclude_none=True), ctx.member.settings)
    db.commit()
    return BookSettings(**ctx.member.settings)
