"""Message Central's Verify Now API, spoken to through a fake HTTP layer."""

import base64
import json
import time

import httpx
import pytest

from app import otp
from app.config import settings


def _jwt(exp: float) -> str:
    payload = base64.urlsafe_b64encode(json.dumps({"exp": exp}).encode()).decode().rstrip("=")
    return f"eyJhbGciOiJIUzUxMiJ9.{payload}.sig"


class FakeApi:
    """Answers like cpaas.messagecentral.com. `calls` keeps every request for the asserts."""

    def __init__(self):
        self.calls = []
        self.token_exp = time.time() + 3600
        self.validate_answer = {"responseCode": 200, "message": "SUCCESS", "data": {"verificationStatus": "VERIFICATION_COMPLETED", "responseCode": "200"}}
        self.send_answer = {"responseCode": 200, "message": "SUCCESS", "data": {"verificationId": "2949", "responseCode": "200", "timeout": "60"}}
        self.token_status = 200
        self.reject_token = None  # a token value to answer 401 to

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append((request.method, request.url.path, dict(request.url.params), request.headers.get("authToken")))
        if request.url.path == "/auth/v1/authentication/token":
            return httpx.Response(self.token_status, json={"status": 200, "token": _jwt(self.token_exp)})
        if request.headers.get("authToken") == self.reject_token:
            return httpx.Response(401, json={"responseCode": 401, "message": "invalid token"})
        if request.url.path == "/verification/v3/send":
            return httpx.Response(200, json=self.send_answer)
        if request.url.path == "/verification/v3/validateOtp":
            return httpx.Response(200, json=self.validate_answer)
        return httpx.Response(404, json={})

    def client(self) -> otp.MessageCentral:
        mc = otp.MessageCentral("C-123", "secret pw", "91", "team@example.com")
        mc._client = httpx.Client(base_url=otp.BASE_URL, transport=httpx.MockTransport(self.handler))
        return mc


def test_token_is_fetched_once_with_the_base64_password_and_sent_as_a_header():
    api = FakeApi()
    mc = api.client()
    assert mc.send("+919876543210") == "2949"
    assert mc.validate("2949", "123456") == "ok"
    token_calls = [c for c in api.calls if c[1].endswith("/token")]
    assert len(token_calls) == 1
    method, _, params, _ = token_calls[0]
    assert method == "GET"
    assert params == {"customerId": "C-123", "key": base64.b64encode(b"secret pw").decode(), "scope": "NEW", "country": "91", "email": "team@example.com"}
    # the other two calls carry it
    assert all(c[3] == _jwt(api.token_exp) for c in api.calls if not c[1].endswith("/token"))


def test_send_posts_country_and_number_apart_and_asks_for_six_digits():
    api = FakeApi()
    api.client().send("+919876543210")
    method, path, params, _ = api.calls[-1]
    assert (method, path) == ("POST", "/verification/v3/send")
    assert params == {"countryCode": "91", "customerId": "C-123", "flowType": "SMS", "mobileNumber": "9876543210", "otpLength": "6"}


def test_validate_is_a_get_with_the_verification_id_and_code():
    api = FakeApi()
    api.client().validate("2949", "1476")
    method, path, params, _ = api.calls[-1]
    assert (method, path) == ("GET", "/verification/v3/validateOtp")
    assert params == {"verificationId": "2949", "code": "1476"}


@pytest.mark.parametrize(
    "code, expected",
    [(702, "wrong"), (705, "expired"), (703, "used"), (800, "too_many"), (505, "wrong"), (400, "wrong")],
)
def test_message_central_codes_become_plain_answers(code, expected):
    api = FakeApi()
    api.validate_answer = {"responseCode": code, "message": "x", "data": {"responseCode": str(code), "errorMessage": "x", "verificationStatus": "VERIFICATION_FAILED"}}
    assert api.client().validate("2949", "000000") == expected


def test_send_failures_raise_send_error():
    api = FakeApi()
    api.send_answer = {"responseCode": 506, "message": "REQUEST_ALREADY_EXISTS", "data": None}
    with pytest.raises(otp.SendError, match="moment ago"):
        api.client().send("+919876543210")
    api.send_answer = {"responseCode": 511, "message": "INVALID_COUNTRY_CODE", "data": {"responseCode": "511", "errorMessage": "bad country"}}
    with pytest.raises(otp.SendError, match="511"):
        api.client().send("+919876543210")


def test_server_errors_and_no_network_raise_send_error():
    api = FakeApi()
    api.token_status = 500
    with pytest.raises(otp.SendError, match="HTTP 500"):
        api.client().send("+919876543210")

    def down(_request):
        raise httpx.ConnectError("no route")

    mc = otp.MessageCentral("C-1", "pw")
    mc._client = httpx.Client(base_url=otp.BASE_URL, transport=httpx.MockTransport(down))
    with pytest.raises(otp.SendError, match="unreachable"):
        mc.validate("1", "2")


def test_an_expired_token_is_renewed_once_and_the_call_retried():
    api = FakeApi()
    mc = api.client()
    first = _jwt(api.token_exp)
    mc.send("+919876543210")
    api.reject_token = first  # the server now says that token is no good
    api.token_exp += 10  # so the next token differs
    assert mc.validate("2949", "123456") == "ok"
    paths = [c[1] for c in api.calls]
    assert paths == ["/auth/v1/authentication/token", "/verification/v3/send", "/verification/v3/validateOtp", "/auth/v1/authentication/token", "/verification/v3/validateOtp"]


def test_token_life_is_read_from_the_jwt():
    assert 3500 < otp._jwt_life(_jwt(time.time() + 3600)) <= 3600
    assert otp._jwt_life("not-a-jwt") is None
    assert otp.split_number("+919876543210", "91") == ("91", "9876543210")


def test_sender_is_off_without_keys_and_on_with_them(monkeypatch):
    monkeypatch.setattr(settings, "mc_customer_id", "")
    monkeypatch.setattr(settings, "mc_password", "")
    assert otp.sender() is None
    monkeypatch.setattr(settings, "mc_customer_id", "C-9")
    monkeypatch.setattr(settings, "mc_password", "pw")
    one = otp.sender()
    assert isinstance(one, otp.MessageCentral) and one.customer_id == "C-9" and otp.sender() is one
    monkeypatch.setattr(settings, "mc_password", "pw2")
    assert otp.sender() is not one  # new keys, new client
