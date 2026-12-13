"""Signing up and in with a code sent to a mobile number (the default) or an email
address, and "who am I".

    GET  /api/auth/methods                                -> which ways in this server offers
    POST /api/auth/request-otp   {phone | email}          -> a code is texted / emailed (or shown, see below)
    POST /api/auth/verify        {phone | email, code, name?}  -> signs this browser in (cookie)
    GET  /api/auth/me                                     -> the person, their books, invites for them
    PATCH /api/auth/me           {name}
    POST /api/auth/logout

There is no separate sign-up: the first time a number or address is verified, the
account is created (the name is asked for then) together with the person's first book.

When neither SMS nor email is set up on the server (see config.py), the code cannot
be sent, so request-otp returns it and the login screen shows it. That keeps a fresh
copy usable with no keys; a public server sets at least one, which turns this off.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import auth, books
from ..db import get_db
from ..deps import current_user, memberships
from ..errors import ApiError
from ..models import BookMember, Invite, User
from ..schemas import (
    BookOut,
    BookSettings,
    InviteOut,
    MeOut,
    MethodsOut,
    OtpRequestIn,
    OtpRequestOut,
    OtpVerifyIn,
    ProfileIn,
    UserOut,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])
log = logging.getLogger("voxpense.auth")


def invite_out(invite: Invite) -> InviteOut:
    return InviteOut(
        id=invite.id,
        book_id=invite.book_id,
        book_name=invite.book.name,
        role=invite.role,
        phone=invite.phone,
        email=invite.email,
        code=invite.code,
        invited_by=invite.inviter.name,
        expires_at=invite.expires_at,
        uses=invite.uses,
    )


def me_out(db: Session, user: User) -> MeOut:
    mine = memberships(db, user.id)
    counts = dict(
        db.execute(
            select(BookMember.book_id, func.count(BookMember.id))
            .where(BookMember.book_id.in_([m.book_id for m in mine]))
            .group_by(BookMember.book_id)
        ).all()
    )
    in_books = {m.book_id for m in mine}
    invites = db.scalars(
        select(Invite)
        .where(auth.login_of(user).where(Invite), Invite.closed_at.is_(None), Invite.expires_at > auth.now())
        .order_by(Invite.id.desc())
    ).all()
    return MeOut(
        user=UserOut.model_validate(user),
        books=[
            BookOut(
                id=m.book_id,
                name=m.book.name,
                role=m.role,
                member_count=counts.get(m.book_id, 1),
                settings=BookSettings(**books.clean_settings(m.settings)),
            )
            for m in mine
        ],
        invites=[invite_out(i) for i in invites if i.book_id not in in_books],
        max_books=books.MAX_BOOKS,
    )


@router.get("/methods", response_model=MethodsOut)
def login_methods() -> MethodsOut:
    """Public: which ways in this server offers, so the login screen shows the right ones."""
    return MethodsOut(**auth.methods())


@router.post("/request-otp", response_model=OtpRequestOut)
def request_otp(body: OtpRequestIn, db: Session = Depends(get_db)) -> OtpRequestOut:
    login = body.login  # phone already "+91...", email already lower case (schemas.LoginIn)
    is_new = db.scalar(select(User.id).where(login.where(User))) is None
    way = auth.delivery_for(login)  # 503 when this way in is not set up
    try:
        code = auth.new_code(db, login)
    except auth.SendError as exc:
        log.warning("Code to %s failed: %s", login.value, exc)
        if login.phone:
            raise ApiError(503, "The code could not be sent by SMS. Please try again in a minute.", "sms_failed") from exc
        raise ApiError(503, "The code could not be emailed. Please try again in a minute.", "email_failed") from exc
    if way == "screen":
        log.warning("Nothing is set up to send codes: the login code for %s is shown on screen.", login.value)
    return OtpRequestOut(delivery=way, is_new=is_new, code=code, resend_in=auth.resend_seconds(login))


@router.post("/verify", response_model=MeOut)
def verify(body: OtpVerifyIn, response: Response, db: Session = Depends(get_db)) -> MeOut:
    login = body.login
    user = db.scalar(select(User).where(login.where(User)))
    name = (body.name or "").strip()
    if user is None and not name:
        # Asked before the code is used up, so the person can add their name and send again.
        raise ApiError(422, "Tell us your name to finish signing up.", "name_required", field="name")
    auth.check_code(db, login, body.code)
    if user is None:
        # a new person starts in the language the sign-in screen was in
        user = User(**login.fields(), name=name, lang=(body.settings.lang if body.settings and body.settings.lang else "en"))
        db.add(user)
        db.commit()
        device = body.settings.model_dump(exclude_none=True) if body.settings else None
        books.create_book(db, user, f"{name.split()[0]}'s book", device)
    auth.start_session(db, user, response)
    return me_out(db, user)


@router.get("/me", response_model=MeOut)
def me(user: User = Depends(current_user), db: Session = Depends(get_db)) -> MeOut:
    return me_out(db, user)


@router.patch("/me", response_model=MeOut)
def update_me(body: ProfileIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> MeOut:
    if body.name is not None:
        user.name = body.name
    if body.lang is not None:
        user.lang = body.lang
    db.commit()
    return me_out(db, user)


@router.post("/logout", status_code=204)
def logout(request: Request, db: Session = Depends(get_db)) -> Response:
    response = Response(status_code=204)
    auth.end_session(db, request.cookies.get(auth.COOKIE), response)
    return response
