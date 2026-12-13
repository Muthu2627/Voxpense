"""POST /api/tts: read a reply aloud with Gemini's voice, when the device can't.

The page reads replies with the device's own voice first. Where that is missing or stays
silent (desktop Chrome and many phones have no Tamil voice), it asks here before falling
back to the open-source voice that runs in the browser.

    POST /api/tts   {"text": "இருநூறு ரூபாய், சேமிக்கட்டுமா?", "lang": "ta"}
      -> audio/wav bytes, headers  X-TTS-Voice: gemini-3.8-flash-lite-tts/Kore
                                    X-TTS-Cache: hit | miss

Needs GEMINI_API_KEY (503 `tts_unavailable` without it) and a signed-in person. A new
sentence takes about 5 seconds, so every answer is cached on disk by (voice, text):
template replies like "சேமிக்கட்டுமா?" reach Gemini once, then cost nothing.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import logging
import urllib.error
import urllib.request
import wave
from datetime import date

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from pydantic import BaseModel, Field

from ..config import settings
from ..deps import current_user
from ..errors import ApiError

# Signed-in people only: the voice uses the server's AI quota.
router = APIRouter(prefix="/api", tags=["ai"], dependencies=[Depends(current_user)])
log = logging.getLogger("voxpense.tts")

MAX_CHARS = 600  # a reply is ~100 characters; this stops the route being used as a free TTS service
TIMEOUT_S = 25


class TtsIn(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_CHARS)
    lang: str = Field(default="en", pattern="^(en|ta)$")


class TtsFailed(Exception):
    pass


def tts_available() -> bool:
    return settings.gemini_key_set


def voice_name() -> str:
    return f"{settings.gemini_tts_model}/{settings.gemini_tts_voice}"


def pcm_to_wav(pcm: bytes, rate: int = 24000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


def synthesize(text: str) -> bytes:
    """One sentence as WAV bytes, from Gemini's speech model."""
    # The Gemini 3.8 TTS models only answer through the Interactions API; generateContent
    # with speechConfig is refused ("Unknown name speechConfig", checked 8 Dec 2026).
    # Only the text is sent: a style line before it ("say slowly...") was read out loud.
    req = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/interactions",
        data=json.dumps({
            "model": settings.gemini_tts_model,
            "input": [{"type": "user_input", "content": [{"type": "text", "text": text}]}],
            "response_format": {"type": "audio"},
            "generation_config": {"speech_config": [{"voice": settings.gemini_tts_voice}]},
        }).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json", "x-goog-api-key": settings.gemini_api_key},
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as res:
            out = json.loads(res.read())
    except urllib.error.HTTPError as exc:
        raise TtsFailed(f"HTTP {exc.code}: {exc.read()[:300].decode('utf-8', 'replace')}") from exc
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise TtsFailed(str(exc)) from exc
    for step in out.get("steps", []):
        for part in step.get("content", []):
            if part.get("type") == "audio" and part.get("data"):
                data = base64.b64decode(part["data"])
                return data if data[:4] == b"RIFF" else pcm_to_wav(data)
    raise TtsFailed(f"no audio in the answer (status {out.get('status')})")


# ---------- cache and daily limit ----------

def _cache_path(text: str):
    key = hashlib.sha256(f"{voice_name()}|{text}".encode("utf-8")).hexdigest()
    return settings.tts_cache_dir / key[:2] / f"{key}.wav"


_used = {"day": date.today(), "chars": 0}


def _spend(chars: int) -> bool:
    """Count characters sent to Gemini today; False once over TTS_DAILY_CHARS."""
    if _used["day"] != date.today():
        _used.update(day=date.today(), chars=0)
    if _used["chars"] + chars > settings.tts_daily_chars:
        return False
    _used["chars"] += chars
    return True


def reset_daily_count() -> None:  # for tests
    _used.update(day=date.today(), chars=0)


# ---------- the route ----------

@router.post("/tts")
def text_to_speech(body: TtsIn) -> Response:
    # Not async: Gemini is called with blocking HTTP, so FastAPI runs this in a thread.
    if not tts_available():
        raise ApiError(503, "Reading aloud on the server needs GEMINI_API_KEY.", "tts_unavailable")
    text = " ".join(body.text.split())
    headers = {"X-TTS-Voice": voice_name(), "Cache-Control": "no-store"}
    path = _cache_path(text)
    try:
        return Response(path.read_bytes(), media_type="audio/wav", headers={**headers, "X-TTS-Cache": "hit"})
    except OSError:
        pass
    if not _spend(len(text)):
        raise ApiError(503, "Today's limit for the server voice is used up.", "tts_limit")
    try:
        audio = synthesize(text)
    except TtsFailed as exc:
        log.warning("gemini voice failed: %s", exc)
        raise ApiError(503, "The server voice is not answering right now.", "tts_busy") from exc
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(audio)
    except OSError as exc:  # a read-only disk only costs the cache
        log.warning("tts cache write failed: %s", exc)
    return Response(audio, media_type="audio/wav", headers={**headers, "X-TTS-Cache": "miss"})
