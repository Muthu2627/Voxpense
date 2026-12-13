"""POST /api/tts: Gemini's voice, its cache and the daily limit. Gemini is never called."""

import pytest

from app.config import settings
from app.routers import tts


@pytest.fixture()
def voice(monkeypatch, tmp_path):
    calls = []

    def fake(text):
        calls.append(text)
        return b"RIFFfake-wav"

    monkeypatch.setattr(settings, "gemini_api_key", "g-key")
    monkeypatch.setattr(settings, "tts_cache_dir", tmp_path)
    monkeypatch.setattr(settings, "tts_daily_chars", 200_000)
    monkeypatch.setattr(tts, "synthesize", fake)
    tts.reset_daily_count()
    return calls


def test_without_a_key_says_so(client, monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "")
    res = client.post("/api/tts", json={"text": "Saved.", "lang": "en"})
    assert res.status_code == 503 and res.json()["code"] == "tts_unavailable"
    assert client.get("/api/meta").json()["tts_available"] is False


def test_speaks_and_caches(client, voice):
    first = client.post("/api/tts", json={"text": "  Shall I   save it? ", "lang": "en"})
    assert first.status_code == 200 and first.content == b"RIFFfake-wav"
    assert first.headers["content-type"] == "audio/wav" and first.headers["x-tts-cache"] == "miss"
    assert first.headers["x-tts-voice"] == "gemini-3.8-flash-lite-tts/Kore"
    again = client.post("/api/tts", json={"text": "Shall I save it?", "lang": "en"})
    assert again.headers["x-tts-cache"] == "hit" and again.content == b"RIFFfake-wav"
    assert voice == ["Shall I save it?"]  # asked once, with the spaces tidied
    assert client.get("/api/meta").json()["tts_available"] is True


def test_failure_is_busy_and_not_cached(client, voice, monkeypatch):
    def down(text):
        raise tts.TtsFailed("HTTP 429: quota")

    monkeypatch.setattr(tts, "synthesize", down)
    res = client.post("/api/tts", json={"text": "Saved.", "lang": "en"})
    assert res.status_code == 503 and res.json()["code"] == "tts_busy"


def test_daily_limit(client, voice, monkeypatch):
    monkeypatch.setattr(settings, "tts_daily_chars", 10)
    assert client.post("/api/tts", json={"text": "Saved.", "lang": "en"}).status_code == 200
    res = client.post("/api/tts", json={"text": "Another sentence.", "lang": "en"})
    assert res.status_code == 503 and res.json()["code"] == "tts_limit"


def test_text_is_required_and_limited(client, voice):
    assert client.post("/api/tts", json={"text": "", "lang": "en"}).status_code == 422
    assert client.post("/api/tts", json={"text": "x" * 601, "lang": "en"}).status_code == 422


def test_needs_sign_in(client, voice):
    client.cookies.clear()
    assert client.post("/api/tts", json={"text": "Saved.", "lang": "en"}).status_code == 401


def test_pcm_is_wrapped_as_wav():
    wav = tts.pcm_to_wav(b"\x00\x00" * 240)
    assert wav[:4] == b"RIFF" and wav[8:12] == b"WAVE"
