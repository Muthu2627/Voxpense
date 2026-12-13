"""Gemini writes the spoken sentence of an answer, from facts the ledger computed.

"Code calculates, the AI only understands" holds for what is said back too. For a
question ("how much did I spend on food this month?") the router computes every number
and used to read a fixed sentence from templates.py. Now the facts go to Gemini as JSON:

    {"question": "total_expense", "period": "this month", "amount_rupees": 4610,
     "category": "Food & dining", "previous_period": "last month",
     "previous_amount_rupees": 3300, "difference_rupees": 1310, "change": "more", ...}

and Gemini puts them into one or two warm, natural sentences in the user's language,
pointing out the comparison or the top category when the facts carry one. Three guard
rails keep it honest:

  1. Number check: every number in the sentence must appear in the facts. A sentence
     with an invented, rounded or miscopied figure is thrown away.
  2. Fallback: a slow (4 s) or failed call, or a rejected sentence, means the template
     sentence is used, so nobody waits on wording.
  3. Digits become words before the sentence is spoken (`spoken`), as the templates
     already do: Tamil voices read digits badly, and "1,50,000" worst of all.

Only answers use this. Confirm cards, questions back ("which account?"), errors and
small talk stay on the templates: they must be short and predictable. Without a key,
or with AI_WORDING=false, the templates answer as before.
"""

from __future__ import annotations

import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as WaitTimeout
from typing import Any

from ..config import settings
from . import templates as tpl
from .gemini import _client

log = logging.getLogger("voxpense.ai.wording")

WAIT_MS = 4000  # the wording is a nicety: past this the template speaks
HTTP_TIMEOUT_MS = 10000  # Google's minimum deadline; our own wait above is the real limit
MAX_CHARS = 320  # longer than two spoken sentences: something went wrong

# The call runs in a worker so the answer can stop waiting for it; a late reply is dropped.
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="wording")

INSTRUCTION = {
    "en": (
        "You write what Vox says back. Vox is a voice money notebook used by families in Tamil Nadu. "
        "You get FACTS as JSON, computed by the app from the family's own entries: they are correct and "
        "complete. Write one or two short spoken sentences, at most 40 words, in plain Indian English. "
        "Use only the facts. Copy every number exactly as digits (4610, not 4,610 or 4.6k); never add, "
        "round, convert or work out a number yourself. Say 'rupees' after amounts. When the facts have a "
        "previous period, say whether this is more or less and by how much. When they have top "
        "categories, mention the first one. Be warm and plain. No advice, no questions, no markdown, no "
        "emoji, no quotation marks. Reply with the sentences only."
    ),
    "ta": (
        "You write what Vox says back. Vox is a voice money notebook used by families in Tamil Nadu. "
        "You get FACTS as JSON, computed by the app from the family's own entries: they are correct and "
        "complete. Write one or two short spoken sentences, at most 30 words, in everyday spoken Tamil "
        "as people talk in Chennai (பேச்சுத் தமிழ், not formal written Tamil), in Tamil script. English "
        "words people use anyway (bank, GPay, petrol, card) may stay in English letters. Use only the "
        "facts. Copy every number exactly as digits (4610, not 4,610 or 4.6k); never add, round, convert "
        "or work out a number yourself. Say 'ரூபாய்' after amounts. When the facts have a previous period, "
        "say whether this is more or less and by how much. When they have top categories, mention the "
        "first one. Be warm and plain. No advice, no questions, no markdown, no emoji, no quotation "
        "marks. Reply with the sentences only."
    ),
}

_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
# "on 3 December" stays as digits in English: a browser voice reads a date fine, "three December" is odd.
_EN_DAY = re.compile(r"^\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)",
                     re.IGNORECASE)
_TAMIL = re.compile(r"[஀-௿]")
_BAD_CHARS = re.compile(r"[*#`\[\]{}<>\n]")


def numbers_in(text: str) -> set[float]:
    """Every number in the text, commas removed: '4,610 and 1,50,000 (12.5%)' -> {4610, 150000, 12.5}."""
    found: set[float] = set()
    for token in _NUMBER.findall(text):
        try:
            found.add(float(token.replace(",", "")))
        except ValueError:
            continue
    return found


def check(text: str | None, facts: dict[str, Any], lang: str) -> str | None:
    """The sentence if it passes the guard rails, else None (the template speaks)."""
    if not text:
        return None
    text = " ".join(text.split()).strip().strip('"“”\'')
    if not text or len(text) > MAX_CHARS or _BAD_CHARS.search(text):
        return None
    has_tamil = bool(_TAMIL.search(text))
    if (lang == "ta") != has_tamil:
        return None  # wrong language: Tamil asked and none written, or Tamil in an English reply
    invented = numbers_in(text) - numbers_in(json.dumps(facts, ensure_ascii=False, default=str))
    if invented:
        log.info("wording rejected, numbers not in facts: %s", sorted(invented))
        return None
    return text


def spoken(text: str, lang: str) -> str:
    """Digits to words, as the templates say them: '4610 ரூபாய்' -> 'நாலாயிரத்து அறுநூற்று பத்து ரூபாய்'."""
    words = tpl.in_words_ta if lang == "ta" else tpl.in_words

    def replace(match: re.Match) -> str:
        raw = match.group(0)
        if lang != "ta" and _EN_DAY.match(text[match.start():match.start() + 14]):
            return raw
        try:
            return words(float(raw.replace(",", "")))  # in_words rounds to the whole rupee
        except ValueError:
            return raw

    out = _NUMBER.sub(replace, text)
    return out.replace("%", " சதவீதம்" if lang == "ta" else " percent").replace("  ", " ")


class AnswerWriter:
    """Asks Gemini for the sentence; `write` returns None whenever the template should speak."""

    def __init__(self, api_key: str, model: str, wait_ms: int = WAIT_MS) -> None:
        self.api_key = api_key
        self.model = model
        self.wait_ms = wait_ms

    def write(self, facts: dict[str, Any], lang: str) -> str | None:
        from google.genai import types

        lang = "ta" if lang == "ta" else "en"
        prompt = "FACTS:\n" + json.dumps(facts, ensure_ascii=False, default=str)
        config = types.GenerateContentConfig(
            temperature=0.4,
            max_output_tokens=200,
            system_instruction=INSTRUCTION[lang],
        )
        client = _client(self.api_key, HTTP_TIMEOUT_MS)
        try:
            reply = _pool.submit(client.models.generate_content, model=self.model, contents=prompt,
                                 config=config).result(timeout=self.wait_ms / 1000)
            text = reply.text
        except WaitTimeout:
            log.warning("wording skipped: no reply from %s within %d ms", self.model, self.wait_ms)
            return None
        except Exception as exc:  # noqa: BLE001 - any failure: the template speaks
            log.warning("wording skipped (%s: %s)", type(exc).__name__, str(exc)[:160])
            return None
        return check(text, facts, lang)


def get_answer_writer() -> AnswerWriter | None:
    """The writer, or None when answers should use the templates (no key, or switched off)."""
    if not settings.gemini_key_set or not settings.ai_wording:
        return None
    return AnswerWriter(settings.gemini_api_key, settings.gemini_model, settings.ai_wording_wait_ms)
