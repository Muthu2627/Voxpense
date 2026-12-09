"""The emails: a designed HTML version next to the plain text, and nothing unsafe in it."""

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
