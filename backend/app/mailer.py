"""Sending email (login codes, invites) through SMTP or Brevo's web API, with the standard library.

Each email goes out as plain text plus a designed HTML version (see "how the emails look").

Works with any SMTP account; for Gmail use smtp.gmail.com, port 587, the address
as SMTP_USER and an app password as SMTP_PASSWORD. Hosts that block SMTP (Render's
free plan) set BREVO_API_KEY instead and the mail goes over HTTPS. When the settings
are missing nothing is sent and `send()` returns False; callers then show the code on screen.
"""

from __future__ import annotations

import json
import logging
import smtplib
import ssl
import urllib.error
import urllib.request
from email.message import EmailMessage
from email.utils import formataddr, parseaddr
from html import escape

from .config import settings

log = logging.getLogger("voxpense.mail")

BREVO_URL = "https://api.brevo.com/v3/smtp/email"


# ---------- how the emails look ----------
# Email programs ignore style sheets and modern layout, so everything is a table with
# the styles written on each tag. Colours are the app's own (frontend/src/styles.css).
INK, INK_2, LINE, SUNK, ACCENT, ACCENT_SOFT = "#0d1730", "#47536e", "#dfe4ee", "#f3f5f9", "#1a39bf", "#e8edff"
FONT = "system-ui,-apple-system,'Segoe UI','Noto Sans','Noto Sans Tamil',Roboto,Arial,sans-serif"


def _page(preview: str, heading: str, inner: str, footer: str) -> str:
    """The shared frame: the name on top, a white card, a quiet line below."""
    return f"""<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="color-scheme" content="light"></head>
<body style="margin:0;padding:0;background:{SUNK};">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;">{escape(preview)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{SUNK};">
<tr><td align="center" style="padding:32px 16px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:480px;font-family:{FONT};color:{INK};">
<tr><td style="padding:0 4px 16px;font-size:20px;font-weight:700;letter-spacing:-0.01em;color:{ACCENT};">Voxpense</td></tr>
<tr><td style="background:#ffffff;border:1px solid {LINE};border-radius:16px;padding:32px 28px;">
<h1 style="margin:0 0 12px;font-size:22px;line-height:1.3;font-weight:700;color:{INK};">{heading}</h1>
{inner}
</td></tr>
<tr><td style="padding:16px 4px 0;font-size:13px;line-height:1.5;color:{INK_2};">{footer}<br>Voxpense · your household expense book, by voice.</td></tr>
</table>
</td></tr>
</table>
</body>
</html>"""


def _text(html: str) -> str:
    return f'<p style="margin:0 0 20px;font-size:16px;line-height:1.55;color:{INK_2};">{html}</p>'


def _code_box(code: str) -> str:
    """The code in large, spaced digits that can be read at a glance and copied in one go."""
    return (
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
        f'<td align="center" style="background:{ACCENT_SOFT};border-radius:12px;padding:18px 12px;'
        f"font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:34px;font-weight:700;"
        f'letter-spacing:0.28em;color:{ACCENT};">{escape(code)}</td></tr></table>'
    )


def _button(label: str, url: str) -> str:
    return (
        f'<table role="presentation" cellpadding="0" cellspacing="0" style="margin:0 0 20px;"><tr>'
        f'<td style="background:{ACCENT};border-radius:10px;">'
        f'<a href="{escape(url, quote=True)}" style="display:inline-block;padding:13px 22px;font-size:16px;'
        f'font-weight:600;color:#ffffff;text-decoration:none;">{escape(label)}</a></td></tr></table>'
    )


def login_code_html(code: str) -> str:
    return _page(
        f"Your sign-in code is {code}. It works for 10 minutes.",
        "Your sign-in code",
        _text("Enter this code on the Voxpense sign-in screen.")
        + _code_box(code)
        + f'<p style="margin:16px 0 0;font-size:14px;line-height:1.5;color:{INK_2};">It works for <strong style="color:{INK};">10 minutes</strong> and can be used once.</p>',
        "Didn't ask for this code? Ignore this email; nobody can sign in without it.",
    )


def invite_html(inviter: str, book: str, role: str, code: str, link: str = "") -> str:
    can = {
        "MEMBER": "add entries and see everything in the book",
        "VIEWER": "see everything in the book, without changing it",
        "OWNER": "manage the book and the people in it",
    }.get(role.upper(), "use the book")
    return _page(
        f"{inviter} invited you to the book “{book}”.",
        f"{escape(inviter)} invited you to “{escape(book)}”",
        _text(f'You are invited as <strong style="color:{INK};">{escape(role.title())}</strong>: you can {can}.')
        + (
            _button("Accept the invite", link)
            + _text("The button opens Voxpense. Sign in with this email address and the book is added for you.")
            + f'<p style="margin:0 0 8px;font-size:14px;line-height:1.5;color:{INK_2};">Or enter this code in Voxpense under Books:</p>'
            if link
            else _text("Sign in to Voxpense with this email address and accept the invite with this code:")
        )
        + _code_box(code)
        + (
            f'<p style="margin:16px 0 0;font-size:13px;line-height:1.5;color:{INK_2};word-break:break-all;">'
            f'Button not working? Open this link: <a href="{escape(link, quote=True)}" style="color:{ACCENT};">{escape(link)}</a></p>'
            if link
            else ""
        ),
        "The invite works for 7 days. Don't know this person? Ignore this email.",
    )


def _sender() -> str:
    """ "Voxpense <address>", unless SMTP_FROM already gives a name of its own."""
    name, address = parseaddr(settings.smtp_from)
    return formataddr((name or "Voxpense", address)) if address else settings.smtp_from


def send(to: str, subject: str, body: str, html: str | None = None) -> bool:
    """Send one email: plain text, plus the designed version when given.

    True if the mail server accepted it.
    """
    if not settings.email_enabled:
        return False
    try:
        if settings.brevo_api_key:
            _send_by_api(to, subject, body, html)
        else:
            _send_by_smtp(to, subject, body, html)
        return True
    except Exception as exc:  # noqa: BLE001 - a mail failure must not crash the request
        log.warning("Could not send email to %s: %s", to, exc)
        return False


def _send_by_smtp(to: str, subject: str, body: str, html: str | None) -> None:
    message = EmailMessage()
    message["From"] = _sender()
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)  # for mail programs that show text only
    if html:
        message.add_alternative(html, subtype="html")
    if settings.smtp_port == 465:
        with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=15, context=ssl.create_default_context()) as smtp:
            smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(message)
    else:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(message)


def _send_by_api(to: str, subject: str, body: str, html: str | None) -> None:
    """Brevo's web API, for hosts that block SMTP. Raises when Brevo refuses the mail."""
    name, address = parseaddr(settings.smtp_from)
    mail = {
        "sender": {"name": name or "Voxpense", "email": address},
        "to": [{"email": to}],
        "subject": subject,
        "textContent": body,
    }
    if html:
        mail["htmlContent"] = html
    request = urllib.request.Request(
        BREVO_URL,
        data=json.dumps(mail).encode(),
        headers={"api-key": settings.brevo_api_key, "content-type": "application/json", "accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=15, context=ssl.create_default_context()):
            pass
    except urllib.error.HTTPError as exc:  # say why: a wrong key, a sender that isn't verified
        raise RuntimeError(f"Brevo answered {exc.code}: {exc.read().decode(errors='replace')[:300]}") from None


def send_login_code(to: str, code: str) -> bool:
    return send(
        to,
        f"{code} is your Voxpense code",
        f"Your Voxpense sign-in code is {code}.\n\nIt works for 10 minutes. If you didn't ask for it, ignore this email.\n",
        login_code_html(code),
    )


def send_invite(to: str, inviter: str, book: str, role: str, code: str, link: str = "") -> bool:
    """`link` opens the invitation in the app (…/join/CODE); without it only the code is sent."""
    return send(
        to,
        f"{inviter} invited you to “{book}” on Voxpense",
        f"{inviter} invited you to the book “{book}” on Voxpense as {role.title()}.\n\n"
        + (f"Accept the invite: {link}\n\nOr sign" if link else "Sign")
        + f" in to Voxpense with this email address and enter this code: {code}\n"
        "\nThe invite works for 7 days.\n",
        invite_html(inviter, book, role, code, link),
    )
