"""Login codes by SMS, through Message Central's Verify Now API.

People sign in with their mobile number. Message Central makes the 6-digit code,
sends the SMS (in India without any DLT paperwork, its own sender id) and checks the
code the person types; this app never sees the code itself, only a `verificationId`.

    token     GET  /auth/v1/authentication/token?customerId=&key=<base64 password>&scope=NEW&country=91
              -> data.token, sent as the `authToken` header on the other two calls.
    send      POST /verification/v3/send?countryCode=91&flowType=SMS&mobileNumber=98...&otpLength=6
              -> data.verificationId
    validate  GET  /verification/v3/validateOtp?verificationId=&code=
              -> data.verificationStatus == "VERIFICATION_COMPLETED", or a responseCode:
                 702 wrong code, 705 expired, 703 already used, 800 too many wrong tries.

Settings: MC_CUSTOMER_ID and MC_PASSWORD (the account password; the API wants it
base64-encoded, done here). Without them nothing is sent and `sender()` is None:
auth.py then makes the code itself and the login screen shows it.
"""

from __future__ import annotations

import base64
import json
import logging
import threading
import time

import httpx

from .config import settings

log = logging.getLogger("voxpense.otp")

BASE_URL = "https://cpaas.messagecentral.com"
TIMEOUT_S = 10
OTP_LENGTH = 6
TOKEN_LIFE_S = 23 * 3600  # when the token does not say when it ends
RESEND_SECONDS = 60  # Message Central refuses a new code for the same number sooner than this

# Message Central's own response codes (top level or inside `data`).
WRONG_OTP = 702
ALREADY_VERIFIED = 703
EXPIRED = 705
TOO_MANY = 800
REQUEST_EXISTS = 506


class SendError(RuntimeError):
    """The SMS could not be sent (Message Central down, bad keys, number refused)."""


class MessageCentral:
    """One account's client. Safe to share between requests (the token is cached)."""

    def __init__(self, customer_id: str, password: str, country: str = "91", email: str = "") -> None:
        self.customer_id = customer_id
        self.key = base64.b64encode(password.encode()).decode()
        self.country = country
        self.email = email
        self._token: str | None = None
        self._token_until = 0.0
        self._lock = threading.Lock()
        self._client = httpx.Client(base_url=BASE_URL, timeout=TIMEOUT_S, headers={"accept": "application/json"})

    # --- the token ---------------------------------------------------------------

    def token(self, fresh: bool = False) -> str:
        with self._lock:
            if self._token and not fresh and time.time() < self._token_until:
                return self._token
            params = {"customerId": self.customer_id, "key": self.key, "scope": "NEW", "country": self.country}
            if self.email:
                params["email"] = self.email
            body = self._call("GET", "/auth/v1/authentication/token", params, auth=False)
            data = body.get("data") or {}
            token = data.get("token") or data.get("authToken") or body.get("token") or body.get("authToken")
            if not token:
                raise SendError(f"no token in Message Central's answer: {body.get('message')}")
            self._token = token
            self._token_until = time.time() + (_jwt_life(token) or TOKEN_LIFE_S) - 60
            return token

    # --- the two calls that matter -------------------------------------------------

    def send(self, phone: str) -> str:
        """Text a code to `phone` ("+919876543210"). Returns Message Central's verificationId."""
        country, number = split_number(phone, self.country)
        params = {
            "countryCode": country,
            "customerId": self.customer_id,
            "flowType": "SMS",
            "mobileNumber": number,
            "otpLength": OTP_LENGTH,
        }
        body = self._call("POST", "/verification/v3/send", params)
        code = _code_of(body)
        data = body.get("data") or {}
        if code == REQUEST_EXISTS:
            raise SendError("a code was sent to this number a moment ago")
        if code != 200 or not data.get("verificationId"):
            raise SendError(f"Message Central {code}: {data.get('errorMessage') or body.get('message')}")
        return str(data["verificationId"])

    def validate(self, verification_id: str, code: str) -> str:
        """Check a typed code: "ok", "wrong", "expired", "used" or "too_many"."""
        params = {"verificationId": verification_id, "code": code}
        body = self._call("GET", "/verification/v3/validateOtp", params)
        status = (body.get("data") or {}).get("verificationStatus")
        if status == "VERIFICATION_COMPLETED":
            return "ok"
        result = {WRONG_OTP: "wrong", EXPIRED: "expired", ALREADY_VERIFIED: "used", TOO_MANY: "too_many"}
        answer = result.get(_code_of(body))
        if answer is None:
            # 505 unknown id, 700 failed, 400 bad request: treat as a wrong code rather than a crash,
            # but say what happened so it can be looked into.
            log.warning("Message Central validate answered %s: %s", _code_of(body), body.get("message"))
            return "wrong"
        return answer

    # --- plumbing -------------------------------------------------------------------

    def _call(self, method: str, path: str, params: dict, auth: bool = True, retry: bool = True) -> dict:
        headers = {"authToken": self.token()} if auth else {}
        try:
            response = self._client.request(method, path, params=params, headers=headers)
        except httpx.HTTPError as exc:
            raise SendError(f"Message Central unreachable: {type(exc).__name__}") from exc
        try:
            body = response.json()
        except json.JSONDecodeError:
            body = {}
        if not isinstance(body, dict):
            body = {}
        # An old token: get a new one and try once more.
        if auth and retry and (response.status_code == 401 or _code_of(body) == 401):
            self.token(fresh=True)
            return self._call(method, path, params, auth, retry=False)
        if response.status_code >= 500:
            raise SendError(f"Message Central HTTP {response.status_code}")
        if not body:
            raise SendError(f"Message Central HTTP {response.status_code} with no JSON")
        return body


def _code_of(body: dict) -> int | None:
    """Message Central's own code: `data.responseCode` ("702") when present, else the top one (200)."""
    data = body.get("data") or {}
    for raw in (data.get("responseCode"), body.get("responseCode")):
        try:
            if raw is not None:
                return int(raw)
        except (TypeError, ValueError):
            continue
    return None


def _jwt_life(token: str) -> float | None:
    """Seconds until a JWT's `exp`, read without checking the signature; None when unreadable."""
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload))
        return max(0.0, float(claims["exp"]) - time.time())
    except Exception:  # noqa: BLE001 - not a JWT, or no exp: fall back to a fixed life
        return None


def split_number(phone: str, default_country: str) -> tuple[str, str]:
    """"+919876543210" -> ("91", "9876543210"). Only the configured country is split; any
    other "+" number is sent whole with that country (Message Central then refuses it)."""
    digits = phone.lstrip("+")
    if digits.startswith(default_country):
        return default_country, digits[len(default_country) :]
    return default_country, digits


_sender: MessageCentral | None = None
_sender_key: tuple | None = None


def sender() -> MessageCentral | None:
    """The configured client, or None when SMS is not set up (then codes are shown on screen)."""
    global _sender, _sender_key
    if not settings.sms_enabled:
        return None
    key = (settings.mc_customer_id, settings.mc_password, settings.mc_country, settings.mc_email)
    if _sender is None or _sender_key != key:
        _sender = MessageCentral(*key)
        _sender_key = key
    return _sender
