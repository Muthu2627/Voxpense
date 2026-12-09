"""POST /api/stt: speech to text on the server, for browsers whose own recogniser
is missing or broken (Firefox has none; Brave's fails with a "network" error).

The browser records the microphone itself (Web Audio, works in every modern
browser, nothing to install), sends one sentence as a 16 kHz mono WAV, and gets
the words back. The words then go to POST /api/ai like typed text.

    POST /api/stt?lang=ta   body: audio/wav bytes   ->  {"text": "சாப்பாடு 200 கையில"}

Transcription uses the Gemini model (it understands Tamil, English and a mix).
Without GEMINI_API_KEY the route answers 503 `stt_unavailable`, and the panel
offers typing or Wispr Flow instead. GET /api/meta says whether it is available.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..deps import book_ctx
from ..errors import ApiError

router = APIRouter(prefix="/api", tags=["ai"], dependencies=[Depends(book_ctx)])
log = logging.getLogger("voxpense.ai")

MAX_BYTES = 2_000_000  # about a minute of 16 kHz mono 16-bit audio

PROMPT = (
    "Transcribe this audio exactly as spoken. It is one person in Tamil Nadu talking to a household money app "
    "(recording what they spent or received, or asking about it), in Tamil, English or a mix of both. "
    "Write the words that were said, in the language they were said in; never translate. "
    "Write amounts as digits (200, 1500, 25000), including amounts said as Tamil number words "
    "(இருநூத்தி ஐம்பது = 250, ரெண்டாயிரம் = 2000, ஒன்றரை லட்சம் = 150000). "
    "Return only the transcript on one line, with no quotes, labels or explanation. If there is no speech, return nothing."
)
TAMIL_RULES = (
    " The speaker mostly uses everyday spoken Tamil (Chennai / Madurai / Kongu style), not formal Tamil. "
    "RULE: every Tamil word MUST be written in Tamil script. Never write Tamil words in English letters: write "
    "நேத்து, not nethu; குடுத்தேன், not kuduthen; சாப்பாடு, not saapadu; எவ்ளோ, not evlo; கையில, not kaiyila. "
    "Keep the spoken forms as said (குடுத்தேன், நேத்து, இன்னைக்கு, பண்ணேன், வந்துச்சு). "
    "Only real English words said inside Tamil (cash, bank, card, GPay, lunch, petrol, EMI, salary, balance) stay "
    "in English letters, with the Tamil ending in Tamil script (cash-ல, lunch-க்கு). "
    "Example: நேத்து lunch-க்கு 200 cash-ல குடுத்தேன்."
)


def _vocabulary(db: Session) -> str:
    """The book's own words (account names, category names in both languages), so
    names like "Canara Bank" or "மளிகை" are written the way the app knows them."""
    from ..i18n import CATEGORY_NAMES, category_label
    from ..models import Account, Category

    words = [a.name for a in db.scalars(select(Account)).all()]
    for c in db.scalars(select(Category)).all():
        words.append(c.name)
        for lang in CATEGORY_NAMES:
            words.append(category_label(c, lang))
    words = list(dict.fromkeys(w for w in words if w))[:120]
    return " Words likely to be said (spell them like this when you hear them): " + ", ".join(words) + "."


def stt_available() -> bool:
    return settings.gemini_key_set


@router.post("/stt")
async def speech_to_text(request: Request, lang: str = Query(default="en", pattern="^(en|ta)$"),
                         db: Session = Depends(get_db)) -> dict:
    if not stt_available():
        raise ApiError(503, "Speech to text on the server needs GEMINI_API_KEY.", "stt_unavailable")
    audio = await request.body()
    if not audio:
        raise ApiError(422, "No audio was sent.", "no_audio")
    if len(audio) > MAX_BYTES:
        raise ApiError(413, "The recording is too long.", "audio_too_long")
    mime = (request.headers.get("content-type") or "audio/wav").split(";")[0].strip() or "audio/wav"

    from google.genai import types

    from ..ai.gemini import _client

    hint = (TAMIL_RULES if lang == "ta" else "") + _vocabulary(db)
    try:
        reply = _client(settings.gemini_api_key, 15000).models.generate_content(
            model=settings.gemini_model,
            contents=[types.Part.from_bytes(data=audio, mime_type=mime), PROMPT + hint],
            config=types.GenerateContentConfig(temperature=0),
        )
    except Exception as exc:  # noqa: BLE001 - rate limit, timeout, outage
        log.warning("speech to text failed: %s", exc)
        raise ApiError(503, "Speech to text is busy right now.", "stt_busy") from exc
    text = " ".join((reply.text or "").split()).strip('"“”').strip()
    return {"text": text[:500]}
