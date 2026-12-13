"""The emails: a designed HTML version next to the plain text, and nothing unsafe in it."""

import io
import json
import urllib.error

from app import mailer
from app.config import settings


class FakeSmtp:
    sent = []

    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def starttls(self, **kwargs):
        pass

    def login(self, user, password):
        pass

    def send_message(self, message):
        FakeSmtp.sent.append(message)


def _enable(monkeypatch):
    FakeSmtp.sent = []
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_user", "sender@example.com")
    monkeypatch.setattr(settings, "smtp_password", "x")
    monkeypatch.setattr(settings, "smtp_from", "sender@example.com")
    monkeypatch.setattr(settings, "brevo_api_key", "")
    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSmtp)


def test_login_code_email_has_text_and_html(monkeypatch):
    _enable(monkeypatch)
    assert mailer.send_login_code("a@example.com", "482913") is True
    message = FakeSmtp.sent[0]
    assert message["From"] == "Voxpense <sender@example.com>"
    assert message["Subject"] == "482913 is your Voxpense code"
    text = message.get_body(("plain",)).get_content()
    html = message.get_body(("html",)).get_content()
    assert "482913" in text and "482913" in html and "10 minutes" in html


def test_a_sender_name_from_settings_is_kept(monkeypatch):
    _enable(monkeypatch)
    monkeypatch.setattr(settings, "smtp_from", "Our Home <sender@example.com>")
    mailer.send_login_code("a@example.com", "111111")
    assert FakeSmtp.sent[0]["From"] == "Our Home <sender@example.com>"


def test_invite_email_escapes_names_and_carries_the_link(monkeypatch):
    html = mailer.invite_html("<b>Ravi</b>", "Home & <script>", "VIEWER", "ABC123")
    assert "<script>" not in html and "&lt;b&gt;Ravi&lt;/b&gt;" in html and "Home &amp; " in html
    assert "ABC123" in html and "Accept the invite" not in html and "without changing it" in html
    html = mailer.invite_html("Ravi", "Home", "MEMBER", "ABC123", "https://voxpense.example.com/join/ABC123")
    assert html.count('href="https://voxpense.example.com/join/ABC123"') == 2 and "Accept the invite" in html

    _enable(monkeypatch)
    mailer.send_invite("a@example.com", "Ravi", "Home", "MEMBER", "ABC123", "https://voxpense.example.com/join/ABC123")
    assert "https://voxpense.example.com/join/ABC123" in FakeSmtp.sent[0].get_body(("plain",)).get_content()


class FakeReply:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _by_api(monkeypatch, answer):
    """Brevo's key set and no SMTP at all, as on a host that blocks SMTP."""
    for name in ("smtp_host", "smtp_user", "smtp_password"):
        monkeypatch.setattr(settings, name, "")
    monkeypatch.setattr(settings, "smtp_from", "sender@example.com")
    monkeypatch.setattr(settings, "brevo_api_key", "key-1")
    monkeypatch.setattr(mailer.smtplib, "SMTP", None)  # must not be touched
    monkeypatch.setattr(mailer.urllib.request, "urlopen", answer)


def test_with_a_brevo_key_mail_goes_over_https_not_smtp(monkeypatch):
    asked = []

    def answer(request, **kwargs):
        asked.append(request)
        return FakeReply()

    _by_api(monkeypatch, answer)
    assert settings.email_enabled
    assert mailer.send_login_code("a@example.com", "482913") is True
    request = asked[0]
    assert request.full_url == mailer.BREVO_URL and request.get_method() == "POST"
    assert request.get_header("Api-key") == "key-1"
    mail = json.loads(request.data)
    assert mail["sender"] == {"name": "Voxpense", "email": "sender@example.com"}
    assert mail["to"] == [{"email": "a@example.com"}]
    assert mail["subject"] == "482913 is your Voxpense code"
    assert "482913" in mail["textContent"] and "482913" in mail["htmlContent"]


def test_a_refusal_from_brevo_is_a_failed_send(monkeypatch):
    def answer(request, **kwargs):
        raise urllib.error.HTTPError(request.full_url, 401, "Unauthorized", {}, io.BytesIO(b'{"message":"Key not found"}'))

    _by_api(monkeypatch, answer)
    assert mailer.send_login_code("a@example.com", "482913") is False


def test_a_brevo_key_without_a_sender_address_sends_nothing(monkeypatch):
    _by_api(monkeypatch, lambda *a, **k: FakeReply())
    monkeypatch.setattr(settings, "smtp_from", "")
    assert not settings.email_enabled
    assert mailer.send_login_code("a@example.com", "482913") is False
