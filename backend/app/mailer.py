"""Sending email (login codes, invites) through SMTP, with the standard library.

Works with any SMTP account; for Gmail use smtp.gmail.com, port 587, the address
as SMTP_USER and an app password as SMTP_PASSWORD. When the settings are missing
nothing is sent and `send()` returns False; callers then show the code on screen.
"""

from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage

from .config import settings

log = logging.getLogger("voxpense.mail")


def send(to: str, subject: str, body: str) -> bool:
    """Send one plain-text email. True if the mail server accepted it."""
    if not settings.email_enabled:
        return False
    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    try:
        if settings.smtp_port == 465:
            with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=15, context=ssl.create_default_context()) as smtp:
                smtp.login(settings.smtp_user, settings.smtp_password)
                smtp.send_message(message)
        else:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
                smtp.starttls(context=ssl.create_default_context())
                smtp.login(settings.smtp_user, settings.smtp_password)
                smtp.send_message(message)
        return True
    except Exception as exc:  # noqa: BLE001 - a mail failure must not crash the request
        log.warning("Could not send email to %s: %s", to, exc)
        return False


def send_login_code(to: str, code: str) -> bool:
    return send(
        to,
        f"{code} is your Voxpense code",
        f"Your Voxpense sign-in code is {code}.\n\nIt works for 10 minutes. If you didn't ask for it, ignore this email.\n",
    )


def send_invite(to: str, inviter: str, book: str, role: str, code: str) -> bool:
    link = f"\nOpen: {settings.app_url}/join/{code}\n" if settings.app_url else ""
    return send(
        to,
        f"{inviter} invited you to “{book}” on Voxpense",
        f"{inviter} invited you to the book “{book}” on Voxpense as {role.title()}.\n\n"
        f"Sign in to Voxpense with this email address and accept the invite, or enter this code: {code}\n{link}"
        "\nThe invite works for 7 days.\n",
    )
