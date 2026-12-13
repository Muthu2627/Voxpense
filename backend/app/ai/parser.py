"""Rule-based understander: works with no AI key, and is the last step of the chain
(Gemini -> Gemma -> this parser). OWNER: Muthu.

It turns one sentence into the same tool calls Gemini makes (engine.py), in
English, Tamil or a mix. How it reads a sentence:

  1. normalise   lower case, ₹ / rs / "/-" marked, 1,00,000 -> 100000, "2k" -> "2 k",
                 digits split from attached Tamil endings ("200-க்கு" -> "200 க்கு")
  2. numbers     number words become numbers: "two fifty" = 250, "one and a half lakh" =
                 150000, "இருநூத்தி ஐம்பது" = 250, "ரெண்டாயிரம்" = 2000. The amount is the
                 number marked as rupees, else the biggest one that is not a quantity
                 ("2 kg", "3 people", "5 pm").
  3. words       categories and accounts by their words (lexicon.py + the database keywords);
                 Tamil words match by their start, so "மருந்துக்கு" finds "மருந்து". Income
                 words ("got", "வந்தது") prefer income categories.
  4. intent      in this order: change or delete a saved entry, yes / no / undo / close,
                 small talk, open a page or switch language, a question, an entry (or
                 several), else not understood.

Test it with the labelled sentences: python -m tests.corpus.score (see that file).
"""

from __future__ import annotations

import re
from datetime import timedelta
from difflib import SequenceMatcher
from functools import lru_cache

from . import lexicon as lx
from .engine import Context, ToolCall

_TAMIL_CHAR = re.compile("[஀-௿]")
_TA_TAILS = ("க்கு", "ுக்கு", "ுக்", "க்", "ுல", "ல்ல", "ல", "ில்", "ிலே", "ும்", "உம்", "ம்", "யும்", "ை", "ஐ", "ா",
             "ஆ", "னு", "ன்னு", "ோட", "ஓட", "ால", "ஆல", "த்துக்கு", "த்தை", "த்துல", "ங்க", "ப்பா")


def _is_ta(word: str) -> bool:
    return bool(_TAMIL_CHAR.search(word))


# --- 1. normalise ----------------------------------------------------------------------


def normalise(text: str) -> str:
    s = text.lower().replace("&", " and ")
    s = s.replace("₹", " rs ").replace("rs.", " rs ").replace("/-", " rs ")
    s = re.sub(r"(?<=\d),(?=\d)", "", s)  # 1,00,000 -> 100000
    s = re.sub(r"(?<=\d)(?=[^\d\s.,])|(?<=[^\d\s.,])(?=\d)", " ", s)  # 200ரூபாய், rs500, 2k
    s = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", s)  # keep 1.5, drop full stops
    s = re.sub(r"[^\w\s஀-௿.']", " ", s)
    s = re.sub(r"\b(that|it|what|there|here|let|he|she|who)'s\b", r"\1s", s)
    s = s.replace("'s ", " ").replace("’s ", " ").replace("'", "").replace("’", "")
    return re.sub(r"\s+", " ", s).strip()


# --- 2. numbers --------------------------------------------------------------------------


def _ta_number(tok: str):
    """('num' | 'scale' | 'half-num', value) for a Tamil number word, allowing a short case ending."""
    for table, kind in ((lx.TA_HALVES, "num"), (lx.TA_VALUES, "num"), (lx.TA_SCALES, "scale")):
        if tok in table:
            return kind, table[tok]
    fused = [p for p in lx.TA_FUSED_THOUSANDS if tok.startswith(p)]
    if fused:
        return "thousands", lx.TA_FUSED_THOUSANDS[max(fused, key=len)] * 1000
    best = None
    for table, kind in ((lx.TA_VALUES, "num"), (lx.TA_SCALES, "scale"), (lx.TA_HALVES, "num")):
        for word, value in table.items():
            if len(word) >= 4 and tok.startswith(word) and len(tok) - len(word) <= 6:
                if best is None or len(word) > best[2]:
                    best = (kind, value, len(word))
            stem = word.rstrip("ு")
            if len(stem) >= 4 and stem != word and tok.startswith(stem) and len(tok) - len(stem) <= 6:
                if best is None or len(stem) > best[2]:
                    best = (kind, value, len(stem))
    return (best[0], best[1]) if best else None


def _token_number(tok: str, nxt: str | None):
    """What a token means as part of a number, or None."""
    if re.fullmatch(r"\d+(\.\d+)?", tok):
        return "digits", float(tok)
    if tok in lx.EN_TENS:
        return "num", lx.EN_TENS[tok]
    if tok in lx.EN_ONES:
        if tok == "a" and nxt not in ("hundred", "thousand", "lakh", "lakhs", "lac", "crore"):
            return None
        return "num", lx.EN_ONES[tok]
    if tok == "hundred":
        return "hundred", 100
    if tok in lx.EN_SCALES:
        return "scale", lx.EN_SCALES[tok]
    if _is_ta(tok):
        return _ta_number(tok)
    return None


def find_numbers(tokens: list[str]) -> list[dict]:
    """Every number said, as {value, start, end} over token positions."""
    out: list[dict] = []
    i = 0
    n = len(tokens)
    while i < n:
        nxt = tokens[i + 1] if i + 1 < n else None
        first = _token_number(tokens[i], nxt)
        if first is None or tokens[i] in ("k", "a") or (first[0] in ("scale", "hundred") and not _is_ta(tokens[i])
                                                        and tokens[i] not in ("thousand", "hundred")):
            i += 1
            continue
        start = i
        total, current, last_num = 0.0, 0.0, None
        j = i
        while j < n:
            tok = tokens[j]
            nxt = tokens[j + 1] if j + 1 < n else None
            # "and" / "a half" inside an English number: "two hundred and eighty", "one and a half lakh"
            if tok == "and" and j > start and nxt is not None:
                if nxt == "a" and j + 2 < n and tokens[j + 2] == "half":
                    current += 0.5
                    j += 3
                    continue
                if _token_number(nxt, tokens[j + 2] if j + 2 < n else None):
                    j += 1
                    continue
                break
            meaning = _token_number(tok, nxt)
            if meaning is None:
                break
            kind, value = meaning
            if kind == "digits":
                if j > start:  # "200 300": two numbers
                    break
                current += value
                last_num = value
            elif kind == "num":
                prev = _token_number(tokens[j - 1], tok) if j > start else None
                if prev and prev[0] == "digits":
                    break
                if last_num is not None and not (value < last_num and (last_num >= 10 or value < 1)):
                    # "twenty five", "நூத்தி ஐம்பது" add up; "fifty two hundred"... a new number starts
                    if not (last_num < 10 and value >= 10 and tok in lx.EN_TENS and j == start + 1):
                        break
                # spoken hundreds: "two fifty" = 250, "one twenty" = 120
                if (j == start and tok in lx.EN_ONES and 1 <= value <= 9 and nxt is not None
                        and (nxt in lx.EN_TENS or (nxt in lx.EN_ONES and lx.EN_ONES[nxt] >= 10))):
                    current += value * 100
                    last_num = 100
                    j += 1
                    continue
                current += value
                last_num = value
            elif kind == "hundred":
                current = (current or 1) * 100
                last_num = 100
            elif kind == "thousands":  # ரெண்டாயிரம் = 2000, ரெண்டாயிரத்து ஐநூறு = 2500
                if current:
                    break
                total += value
                current, last_num = 0.0, None
            elif kind == "scale":
                total += (current or 1) * value
                current, last_num = 0.0, None
            j += 1
        value = total + current
        if value > 0 and j > start:
            out.append({"value": value, "start": start, "end": j})
            i = j
        else:
            i = start + 1
    return out


_TIME_AFTER = {"day", "days", "week", "weeks", "month", "months", "year", "years", "நாள்", "நாளைக்கு", "நாளா", "மாசம்",
               "மாதம்", "வருஷம்"}


def pick_amount(tokens: list[str], numbers: list[dict]) -> dict | None:
    """The amount: a number marked as rupees, else the biggest that isn't a quantity."""
    marked, plain = [], []
    for num in numbers:
        after = tokens[num["end"]] if num["end"] < len(tokens) else ""
        before = tokens[num["start"] - 1] if num["start"] > 0 else ""
        if after in lx.RUPEE_WORDS or before in ("rs", "inr") or after.startswith("ரூபா") or after.startswith("ரூ"):
            marked.append(num)
        elif (after in _DAY_MARK or _month_of(after) or _month_of(before)) and num["value"] <= 31:
            continue
        elif _range_day(tokens, num):
            continue
        elif after in _TIME_AFTER and num["value"] > 31:
            plain.append(num)  # "300 day before yesterday"
        elif after in lx.NOT_MONEY_AFTER or any(after.startswith(w) for w in ("கிலோ", "லிட்டர்", "பாக்கெட்", "மணி", "பேர")):
            continue
        elif before in ("at", "after", "before") and num["value"] <= 12:
            continue
        else:
            plain.append(num)
    if marked:
        return marked[0]
    plain = [p for p in plain if p["value"] <= 100_000_000
             and not (p["end"] - p["start"] == 1 and tokens[p["start"]] in ("ஒரு", "one", "ஒன்னு", "ஒண்ணு"))]
    return max(plain, key=lambda p: p["value"]) if plain else None


def extract_amount(text: str) -> float | None:
    tokens = normalise(text).split()
    num = pick_amount(tokens, find_numbers(tokens))
    return num["value"] if num else None


# --- 3. words ----------------------------------------------------------------------------


def _ta_stem(word: str) -> str:
    return word.rstrip("்ு") if len(word) > 3 else word


@lru_cache(maxsize=20000)
def _kw_parts(kw: str) -> tuple[str, ...]:
    """A keyword split the same way as what was said ("Food & dining" -> food and dining)."""
    return tuple(normalise(kw).split())


def find_word(tokens: list[str], kw: str) -> tuple[int, int] | None:
    """Where keyword `kw` (one or more words) is said, as a token span. English allows a
    plural s; Tamil matches by the word's start (case endings)."""
    parts = _kw_parts(kw)
    if not parts:
        return None
    k = len(parts)
    for i in range(len(tokens) - k + 1):
        ok = True
        for j, p in enumerate(parts):
            t = tokens[i + j]
            last = j == k - 1
            if _is_ta(p):
                stem = _ta_stem(p)
                if t == p:
                    continue
                if len(stem) >= 3 and t.startswith(stem) and (len(t) - len(stem) <= 7):
                    continue
                if len(p) <= 3 and any(t == p + tail for tail in _TA_TAILS):
                    continue
                ok = False
                break
            if t == p or (last and t in (p + "s", p + "es", p + "ed", p + "d", p + "ing", p.rstrip("e") + "ing")):
                continue
            if last and len(p) >= 4 and t.startswith(p) and _is_ta(t[len(p):] or "x") is False and t[len(p):] in ("s", "es"):
                continue
            ok = False
            break
        if ok:
            return i, i + k
    return None


_COMMON_TA = {"இருந்து", "இருக்கு", "இருக்கும்", "இருந்தது", "பண்ணேன்", "பண்ணு", "போச்சு", "எவ்வளவு", "சொல்லு",
              "வந்தது", "கொடுத்தேன்", "குடுத்தேன்", "வாங்கினேன்", "எல்லாம்", "மொத்தம்", "இன்னைக்கு", "நேத்து"}


def _fuzzy_ta(tokens: list[str], kw: str, avoid: set[int] | None = None) -> float:
    """Speech slips in Tamil: சப்பாடு ~ சாப்பாடு, பெட்ரல் ~ பெட்ரோல். Score 0 when not close.
    The first letter must match, and account words and common words are never tried."""
    if " " in kw or not _is_ta(kw) or len(kw) < 4:
        return 0.0
    best = 0.0
    for k, t in enumerate(tokens):
        if avoid and k in avoid:
            continue
        if _is_ta(t) and len(t) >= 4 and t[0] == kw[0] and t not in _COMMON_TA:
            r = SequenceMatcher(None, t[: len(kw) + 1], kw).ratio()
            if r >= 0.8:
                best = max(best, r)
    return best


def _words_of_category(c) -> list[str]:
    return list(dict.fromkeys([*(c.keywords or []), *lx.CATEGORY_WORDS.get(c.key or "", [])]))


def _words_of_account(a) -> list[str]:
    return list(dict.fromkeys([*(a.keywords or []), a.name.lower()]))


def _weight(kw: str) -> float:
    k = kw.lower()
    return len(k) - (8 if k in lx.GENERIC_WORDS else 0) + (12 if k in lx.STRONG_WORDS else 0)


def _account_positions(tokens: list[str], ctx: Context) -> set[int]:
    pos: set[int] = set()
    for a in ctx.accounts:
        for kw in _words_of_account(a):
            span = find_word(tokens, kw)
            if span:
                pos |= set(range(*span))
    for words in lx.ACCOUNT_TYPE_WORDS.values():
        for kw in words:
            span = find_word(tokens, kw)
            if span:
                pos |= set(range(*span))
    return pos


def match_category(tokens: list[str], ctx: Context, prefer: str | None = None, skip: set[int] | None = None):
    """(category, span) of the best category word said, or (None, None).
    `prefer` ("INCOME"/"EXPENSE") wins over a longer word of the other kind. Numbers are
    never category words; account words are never guessed as category words."""
    skip = set(skip or set())
    for num in find_numbers(tokens):
        skip |= set(range(num["start"], num["end"]))
    found = []
    for c in ctx.categories:
        for kw in _words_of_category(c):
            span = find_word(tokens, kw)
            if span and not (set(range(*span)) & skip):
                found.append((c, span, _weight(kw)))
    if not found:
        avoid = skip | _account_positions(tokens, ctx)
        best = None
        for c in ctx.categories:
            for kw in _words_of_category(c):
                score = _fuzzy_ta(tokens, kw, avoid)
                if score and (best is None or score > best[1]):
                    best = (c, score)
        return (best[0], None) if best else (None, None)
    if prefer:
        same = [f for f in found if f[0].kind == prefer]
        if same:
            found = same
    found.sort(key=lambda f: (-f[2], f[1][0]))
    return found[0][0], found[0][1]


def _credit_card_meant(tokens: list[str], span) -> bool:
    """"credit" means the card in "on credit", not in "salary credit ஆச்சு" / "credited"."""
    nxt = tokens[span[1]] if span[1] < len(tokens) else ""
    prev = tokens[span[0] - 1] if span[0] > 0 else ""
    if nxt.startswith("ஆ") or nxt in ("came", "aachu", "achu", "alert", "message", "sms"):
        return False
    return prev in ("on", "by", "with", "using", "via", "through", "from") or nxt in ("card", "கார்டு", "கார்டுல")


def match_account(tokens: list[str], ctx: Context, skip: set[int] | None = None):
    skip = skip or set()
    found = []
    for a in ctx.accounts:
        for kw in _words_of_account(a):
            span = find_word(tokens, kw)
            if span and not (set(range(*span)) & skip):
                if kw in ("credit", "கிரெடிட்") and not _credit_card_meant(tokens, span):
                    continue
                found.append((a, span, len(kw) + 0.5))  # the account's own words beat type words
    for acc_type, words in lx.ACCOUNT_TYPE_WORDS.items():
        of_type = [a for a in ctx.accounts if a.type == acc_type or (acc_type == "BANK" and a.type in ("UPI", "DEBIT_CARD"))]
        if not of_type:
            continue
        target = next((a for a in of_type if a.is_default), of_type[0])
        for kw in words:
            span = find_word(tokens, kw)
            if span and not (set(range(*span)) & skip):
                if kw in ("credit", "கிரெடிட்") and not _credit_card_meant(tokens, span):
                    continue
                found.append((target, span, len(kw)))
    if not found:
        return None, None
    found.sort(key=lambda f: (-f[2], f[1][0]))
    return found[0][0], found[0][1]


def _has(tokens: list[str], words) -> bool:
    return any(find_word(tokens, w) for w in words)


def _re(s: str, pattern: str) -> bool:
    return re.search(pattern, s) is not None


# --- dates and periods -------------------------------------------------------------------

_DAY_BEFORE = r"day before yesterday|day before|two days ago|2 days ago|முந்தா ?நேத்து|முந்தா ?நாள்|நேற்று முன்தினம்|முந்தைய நாள்|முந்தாநேற்று"
_YESTERDAY = r"\byesterday|last night|நேற்று|நேத்து|நேது(?=\s|$)|நேத்திக்கு|நேற்றைக்கு|நேத்தைக்கு|நேத்து ராத்திரி"
_WEEKDAYS = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6,
             "திங்கள்": 0, "செவ்வாய்": 1, "புதன்": 2, "வியாழன்": 3, "வெள்ளி": 4, "சனி": 5, "ஞாயிறு": 6}


_MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3, "april": 4, "apr": 4, "may": 5,
    "june": 6, "jun": 6, "july": 7, "jul": 7, "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12, "dec": 12,
    "ஜனவரி": 1, "பிப்ரவரி": 2, "மார்ச்": 3, "ஏப்ரல்": 4, "மே": 5, "ஜூன்": 6, "ஜூலை": 7, "ஆகஸ்ட்": 8,
    "செப்டம்பர்": 9, "அக்டோபர்": 10, "நவம்பர்": 11, "டிசம்பர்": 12,
}
# words right after a day number that make it a date: "14th", "14ஆம் தேதி", "7-ஆ தேதிக்கு"
_DAY_MARK = {"st", "nd", "rd", "th", "ஆம்", "ம்", "ஆ", "வது", "ஆவது", "தேதி", "தேதிக்கு", "தேதியில", "தேதியன்று",
             "தேதில", "தேதியில்", "date", "தேதியிலிருந்து"}


_RANGE_WORDS = {"to", "till", "until", "through", "upto", "முதல்", "இருந்து", "லிருந்து", "ல்இருந்து", "தொடங்கி"}


def _range_day(tokens: list[str], num: dict) -> bool:
    """A small number joined to another small number by a range word ("12 முதல் 20")."""
    before = tokens[num["start"] - 1] if num["start"] > 0 else ""
    after = tokens[num["end"]] if num["end"] < len(tokens) else ""
    if num["value"] > 31:
        return False
    if after in _RANGE_WORDS and num["end"] + 1 < len(tokens):
        nxt = _token_number(tokens[num["end"] + 1], None)
        return bool(nxt and nxt[1] <= 31)
    if before in _RANGE_WORDS and num["start"] >= 2:
        prv = _token_number(tokens[num["start"] - 2], None)
        return bool(prv and prv[1] <= 31)
    return False


def _month_of(token: str) -> int | None:
    if token in _MONTHS:
        return _MONTHS[token]
    if _is_ta(token):  # Tamil month with a case ending: நவம்பர்ல, நவம்பர் மாசம்
        for word, month in _MONTHS.items():
            if _is_ta(word) and len(word) >= 3 and token.startswith(word.rstrip("்")):
                return month
    return None


def day_dates(tokens: list[str], ctx: Context) -> list[tuple[object, int, int]]:
    """Dates said by day number, as (date, start, end) token spans, in the order said:
    "14th", "on the 14th of november", "november 12", "14ஆம் தேதி", "நம்பர் 7-ஆ தேதிக்கு",
    "12 to 20 november" (the month said once covers both). Without a month: this month,
    or last month if that day hasn't come yet."""
    from datetime import date as _date

    found = []
    for num in find_numbers(tokens):
        day = num["value"]
        if not float(day).is_integer() or not 1 <= day <= 31:
            continue
        nxt = tokens[num["end"]] if num["end"] < len(tokens) else ""
        nxt2 = tokens[num["end"] + 1] if num["end"] + 1 < len(tokens) else ""
        prev = tokens[num["start"] - 1] if num["start"] > 0 else ""
        month = _month_of(nxt) or (_month_of(nxt2) if nxt in _DAY_MARK or nxt == "of" else None) or _month_of(prev)
        if not (month or nxt in _DAY_MARK or nxt.startswith("தேதி")):
            continue
        end = num["end"] + (1 if nxt in _DAY_MARK or _month_of(nxt) else 0)
        found.append([int(day), month, num["start"], end])
    # "12 முதல் 20 வரை", "from 12 to 20": two small numbers joined by a range word
    nums = [n for n in find_numbers(tokens) if float(n["value"]).is_integer() and 1 <= n["value"] <= 31]
    marked = {f[2] for f in found}
    for a, b in zip(nums, nums[1:]):
        between = tokens[a["end"]:b["start"]]
        if len(between) == 1 and between[0] in _RANGE_WORDS:
            for n in (a, b):
                if n["start"] not in marked:
                    found.append([int(n["value"]), None, n["start"], n["end"]])
                    marked.add(n["start"])
    found.sort(key=lambda f: f[2])
    # "12 to 20 november": a month said once covers the other day too
    months = [f[1] for f in found if f[1]]
    out = []
    for day, month, start, end in found:
        month = month or (months[-1] if months else None)
        year = ctx.today.year
        if month is None:
            month = ctx.today.month
            if day > ctx.today.day:  # that day hasn't come this month: last month
                month -= 1
                if month == 0:
                    month, year = 12, year - 1
        try:
            d = _date(year, month, day)
        except ValueError:
            continue
        if d > ctx.today:
            d = d.replace(year=d.year - 1)
        out.append((d, start, end))
    return out


def entry_date(s: str, ctx: Context):
    if _re(s, _DAY_BEFORE):
        return ctx.today - timedelta(days=2)
    if _re(s, _YESTERDAY):
        return ctx.today - timedelta(days=1)
    days = day_dates(s.split(), ctx)
    if len(days) == 1:
        return days[0][0]
    for word, wd in _WEEKDAYS.items():
        if re.search(rf"\b(on|last) {word}\b" if word.isascii() else word, s):
            back = (ctx.today.weekday() - wd) % 7 or 7
            return ctx.today - timedelta(days=back)
    return None


_PERIODS = [
    (r"\b(last|previous|past) week\b|போன வாரம்|கடந்த வாரம்|முந்தைய வாரம்|போன வாரத்", "prevWeek"),
    (r"\b(last|previous|past) month\b|போன மாச|போன மாத|கடந்த மாத|முந்தைய மாத|போன மந்த்", "lastMonth"),
    (r"\bthis week\b|\bweek\b|இந்த வாரம்|இந்த வாரத்|வாரத்துல|இந்த வீக்", "week"),
    (r"\bthis month\b|இந்த மாச|இந்த மாத|மாசத்துல|இந்த மந்த்", "month"),
    (_DAY_BEFORE + r"|" + _YESTERDAY, "yesterday"),
    (r"\btoday\b|\btodays\b|இன்று|இன்னைக்கு|இன்னிக்கு|இன்றைக்கு|இன்னைக்கி", "today"),
    (r"\b(so far|till now|until now|till date|to date|ever|all time|overall|since the (beginning|start)|altogether|in total|total so far|from the start|all the time)\b"
     r"|இதுவரை|இது வரை|இதுவரைக்கும்|இது வரைக்கும்|ஆரம்பத்துல இருந்து|மொத்தமா|மொத்தமாக|எல்லா காலத்திலும்", "all"),
    (r"\bmonth\b|மாசம்|மாதம்", "month"),
]


def period_of(s: str) -> str:
    for pattern, name in _PERIODS:
        if re.search(pattern, s):
            return name
    return "month"


# --- 4. intents --------------------------------------------------------------------------

_CONTROL = [
    ("undo", ["undo", "undo that", "undo it", "remove it", "delete it", "take it back", "remove that", "delete that",
              "revert", "i made a mistake", "made a mistake", "remove what you just added", "delete what you just saved",
              "remove the one you just added", "that was wrong remove it",
              "அழி", "அழிச்சிடு", "அழிச்சுடு", "அழிங்க", "அழித்துவிடு", "அதை நீக்கு", "அத நீக்கு", "நீக்கிடு", "நீக்குங்க",
              "நீக்கு", "தப்பா போட்டுட்டேன்", "தப்பா போட்டேன்", "undo பண்ணு", "அன்டூ", "azhi", "azhichidu", "neekku",
              "இப்போ போட்டதை நீக்கு", "இப்ப போட்டத அழி"]),
    ("close", ["close", "exit", "quit", "thats all", "that is all", "close it", "close the panel", "close this",
               "stop listening", "done for now", "im done", "i am done", "nothing else", "no more",
               "மூடு", "மூடிடு", "மூடுங்க", "போதும்", "அவ்வளவுதான்", "அவ்ளோதான்", "அவ்வளவு தான்", "முடிஞ்சது",
               "முடிச்சாச்சு", "வேற ஒன்னும் இல்ல", "அவ்ளோ தான்", "அவ்வளவு தான்", "க்ளோஸ்", "குளோஸ்", "க்ளோஸ் பண்ணு", "moodu", "close பண்ணு"]),
    ("list_options", ["list", "options", "choices", "what are the options", "what are the choices", "read the choices",
                      "read the options", "list them", "list the options", "what can i choose", "tell me the options",
                      "which ones are there", "read them out", "what categories", "which categories",
                      "what accounts", "which accounts", "what categories can i choose",
                      "பட்டியல்", "என்னென்ன", "என்ன இருக்கு", "எது எது", "ஆப்ஷன்ஸ்", "ஆப்ஷன்", "options சொல்லு", "லிஸ்ட்",
                      "என்னென்ன இருக்கு", "பட்டியல் சொல்லு", "ennenna"]),
    ("cancel", ["no", "nope", "nah", "cancel", "cancel it", "dont", "do not", "dont save", "do not save", "leave it",
                "forget it", "not now", "never mind", "nevermind", "wrong", "thats wrong", "skip", "skip it", "stop",
                "no thanks", "dont add", "no dont", "cancel that",
                "வேண்டாம்", "வேணாம்", "வேண்டா", "இல்லை", "இல்ல", "ரத்து", "ரத்து பண்ணு", "விடு", "விட்டுடு", "விட்டுரு",
                "தேவையில்லை", "தேவை இல்லை", "கேன்சல்", "வேண்டாம்ப்பா", "சேவ் பண்ணாத", "போடாத", "வேணா", "venam",
                "vendam", "venaam", "illa", "illai", "cancel பண்ணு", "நோ"]),
    ("confirm", ["yes", "yeah", "yep", "yup", "ya", "yes please", "ok", "okay", "okey", "save", "save it", "confirm",
                 "correct", "sure", "done", "right", "thats right", "that is right", "go ahead", "fine", "add it",
                 "do it", "proceed", "please save", "perfect", "all good", "looks good", "absolutely", "of course",
                 "சரி", "சரிதான்", "சரியா இருக்கு", "சரியாக இருக்கு", "சரியாத்தான் இருக்கு", "ஆமா", "ஆமாம்", "ஆம்", "ஓகே",
                 "ஓக்கே", "போடு", "போடுங்க", "சேமி", "சேமிங்க", "சேமிச்சிடு", "சேமிச்சுடு", "சேமித்துவிடு", "சேமிக்கவும்", "சேவ்", "சேவ் பண்ணு", "சேவ் பண்ணுங்க", "சேர்", "சேர்த்துடு",
                 "சேர்த்திடு", "பண்ணு", "ஹான்", "கரெக்ட்", "கரெக்ட்டு", "எஸ்", "யெஸ்", "ok பண்ணு", "save பண்ணு",
                 "sari", "seri", "aama", "aamaa", "podu", "pannu", "haan"]),
]
_FILLER = {"எல்லாம்", "எல்லாமே", "பண்ணிடு", "பண்ணு", "பண்ணுங்க", "add", "please", "pa", "ப்பா", "ங்க", "sir", "madam", "the", "it", "that", "now", "just", "ok", "okay", "da", "டா",
           "அதை", "அத", "இப்போ", "இப்ப", "சரி", "yes", "no", "vox", "thank", "thanks", "you"}


def _find_exactish(words: list[str], phrase: str):
    """A Tamil command word said as is, or with a polite ending (சரிங்க, போடுங்க), not inside
    another word (பண்ணு is not பண்ணேன்)."""
    parts = phrase.split()
    k = len(parts)
    for i in range(len(words) - k + 1):
        if all(words[i + j] == q or (j == k - 1 and words[i + j] in (q + "ங்க", q + "ப்பா", q + "டா", q + "ம்மா",
                                                                    q + "தான்", q + "ங்கோ"))
               for j, q in enumerate(parts)):
            return i, i + k
    return None


def control_intent(text: str, *, tokens: list[str] | None = None) -> str | None:
    """'சரி', 'ok save it', 'வேண்டாம்', 'undo that' -> confirm / cancel / undo / close / list_options.
    None for anything longer or with an amount."""
    s = normalise(text) if tokens is None else " ".join(tokens)
    words = s.split()
    if not words or len(words) > 7 or re.search(r"\d", s):
        return None
    for intent, phrases in _CONTROL:
        for p in sorted(phrases, key=len, reverse=True):
            span = _find_exactish(words, p) if _is_ta(p) else (
                (s.find(p), 0) if re.search(rf"(^| ){re.escape(p)}( |$)", s) else None)
            if span is None:
                continue
            rest = re.sub(rf"(^| ){re.escape(p)}( |$)", " ", s) if not _is_ta(p) else " ".join(
                w for k, w in enumerate(words) if not (span[0] <= k < span[1]))
            leftover = [w for w in rest.split() if w not in _FILLER]
            if len(leftover) <= 2 or (len(leftover) <= 3 and len(words) >= 4):
                return intent
    return None


_CHAT = [
    ("how_are_you", r"how are (you|u)|how r u|how (is|s) it going|hows it going|how do you do|are you there|you there|"
                    r"what(s| is) up|how are things|how is your day|how have you been|"
                    r"எப்படி இருக்கீங்க|எப்படி இருக்கே|எப்படி இருக்க$|^நீ எப்படி|நீங்க எப்படி|நல்லா இருக்கீங்களா|நல்லா இருக்கியா|சௌக்கியமா|சௌக்கியம்|சுகமா|"
                    r"என்ன பண்ற|என்ன பண்றீங்க|இருக்கியா|இருக்கீங்களா|எப்டி இருக்க"),
    ("who_are_you", r"who are (you|u)|about yourself|tell me about you\b|your name|what are you|who made you|who created you|who built you|are you a robot|"
                    r"நீ யாரு|நீங்க யாரு|நீ யார்|நீங்கள் யார்|உன் பேர்|உங்க பேர்|உன் பெயர்|உங்கள் பெயர்|உன்னோட பேர்|உன் பேரு|உன்னோட பேரு|உங்க பேரு"),
    ("help", r"what can you do|what (do|can|should) i say|how (do|can) i use|how to use|help me|^help|need help|guide me|"
             r"how does (this|it) work|what all can you|what do you do|teach me|"
             r"என்ன பண்ணுவ|என்ன செய்ய முடியும்|என்ன செய்வ|எப்படி பயன்படுத்த|எப்படி யூஸ்|உதவி|ஹெல்ப்|என்ன சொல்லணும்|"
             r"என்ன எல்லாம் பண்ண|என்ன எல்லாம் கேக்க|என்ன கேக்கலாம்|என்னென்ன கேக்கலாம்|எப்படி வேலை செய்யும்|சொல்லிக் குடு|சொல்லி குடு"),
    ("date", r"(what is|whats|tell me) (the |todays |today )?(date|day)|what day is (it|today)|todays date|"
             r"என்ன தேதி|தேதி என்ன|இன்று என்ன நாள்|இன்னைக்கு என்ன நாள்|இன்னைக்கு என்ன கிழமை|என்ன கிழமை"),
    ("thanks", r"\bthank|\bthanks\b|\bthx\b|\bthank u\b|நன்றி|தேங்க்ஸ்|தேங்க் யூ|தேங்க்யூ|நன்றிங்க"),
    ("sorry", r"\bsorry\b|my mistake|\boops\b|my bad|apolog|மன்னிக்கவும்|மன்னிச்சு|மன்னிச்சிடு|சாரி|தப்பா சொல்லிட்டேன்|"
              r"தவறா சொல்லிட்டேன்"),
    ("bye", r"\bbye\b|good ?night|see you|goodbye|talk (to you )?later|see ya|catch you later|ta ta|tata|"
            r"போயிட்டு வரேன்|போய்ட்டு வரேன்|\bபை\b|இரவு வணக்கம்|டாட்டா|அப்புறம் பேசலாம்|பிறகு பேசலாம்|குட் நைட்"),
    ("praise", r"good job|well done|\bgreat\b|awesome|\bnice\b|\bsuper\b|excellent|smart|clever|brilliant|good work|"
               r"you are (good|the best)|amazing|fantastic|good girl|good boy|very good|wonderful|"
               r"சூப்பர்|நல்லா பண்ண|நல்லா செஞ்ச|கெட்டிக்கார|அருமை|பிரமாதம்|சபாஷ்|சூப்பரா|நல்ல வேலை|புத்திசாலி"),
    ("greeting", r"^(hi|hello|hey|hai|hii|helo|hola|namaste|namaskar|vanakkam|good morning|good afternoon|good evening)\b|"
                 r"^hi there|வணக்கம்|ஹலோ|ஹாய்|காலை வணக்கம்|மாலை வணக்கம்|குட் மார்னிங்"),
]


def chat_topic(s: str) -> str | None:
    for topic, pattern in _CHAT:
        if re.search(pattern, s):
            return topic
    return None


_OPEN = [
    ("add", r"\b(open|show|go to|take me to|bring up|display|start)\b.*\b(form|add entry|add page|new entry|add screen|manual entry|entry form)\b"
            r"|படிவ|ஃபார்ம்|ஃபோர்ம்|பார்ம்|form(ஐ)? திற|form open|சேர்க்கிற பக்க|சேர்க்கும் பக்க|சேர்க்க பக்க|புது பதிவு பக்க"),
    ("history", r"\b(open|show|go to|take me to|display|see|view|list)\b.*\b(history|entries|transactions|records|statement|all entries|my entries|passbook)\b"
                r"|பதிவுகள|ஹிஸ்டரி|history|(transactions?|entries|records)\b.*(காட்டு|திற|காமி)|எல்லா பதிவு|என்ட்ரீஸ்"),
    ("accounts", r"\b(open|show|go to|take me to|display|see|view)\b.*\baccounts?\b(?! balance)|கணக்குகள|அக்கவுண்ட்ஸ்|accounts?(ஐ)? ?(காட்டு|திற|page)"),
    ("settings", r"\b(open|show|go to|take me to)?\b.*\bsettings\b|அமைப்புகள|செட்டிங்ஸ்|செட்டிங்"),
    ("home", r"\b(go|open|show|take me|back)\b.*\b(home|main page|main screen|dashboard|first page)\b|^home$|\bhome\b.*(போ|திற)|முகப்பு|ஹோம்|மெயின் பேஜ்"),
]
_OPEN_VERB_TA = r"திற|காட்டு|போ|போங்க|காமி|open|ஓபன்"
_LANG = [
    ("en", r"english|ஆங்கில|இங்கிலீஷ்|இங்கிலீஷ"),
    ("ta", r"tamil|தமிழ்|தமிழ"),
]
_LANG_VERB = r"\b(switch|change|speak|talk|reply|use|set|answer|language|in)\b|மொழி|பேசு|பேசுங்க|மாத்து|மாற்று|சொல்லு|பதில்|வேணும்|மாறு"

_QUESTION = (r"\b(how much|how many|what|whats|which|where|when|tell me|show me|check|did i|do i|have i|is there|"
             r"is my|am i|total|balance|give me|let me know|find|any|number of|minus)\b|\?|"
             r"எவ்வளவு|எவ்ளோ|எவ்ளவு|எவ்வளோ|எத்தனை|எது|எதுக்கு|எதுல|எதற்கு|என்ன|எங்க|எப்போ|சொல்லு|சொல்லுங்க|காட்டு|"
             r"மொத்தம்|மொத்த|மொட்ட|இருப்பு|பேலன்ஸ்|ஆச்சா|இருக்கா|இருக்கு\b|எவ்வள")
# A question must be about money to be answered from the ledger ("cricket score என்ன" is not).
_MONEY_Q = (r"\bhow much\b|\b(receive|payment|payments|minus|cheapest|costliest|spend|spent|spending|expense|expenses|paid|pay|cost|income|earn|earned|earning|received|got|credited|"
            r"credit|salary|balance|money|rupees|cash|bank|card|account|accounts|saved|save|savings|left|entries|entry|"
            r"transactions?|category|categories|owe|due|worth|bought|purchase)\b|"
            r"செலவ|வரவு|வருமான|வந்த|வருது|பணம்|காசு|ரூபாய்|இருப்பு|பேலன்ஸ்|மீத|மிச்ச|சேமி|பதிவு|கணக்கு|சம்பள|கட்டின|கட்டி|"
            r"கொடுத்த|குடுத்த|வாங்கின|பென்ஷன்|சாலரி|தொகை|கையில|பேங்க்|கார்டு|கேஷ்|due|டியூ")
_INCOME_Q = (r"\b(income|incomes|earn|earned|earning|earnings|received|receive|got|credited|credit came|came in|"
             r"money came|salary|pension|interest|refund|cashback|credits?|get|got the most money)\b(?! card)|வருமான|வரவு|வந்தது|வந்த|வந்திருக்கு|"
             r"வருது|கிடைச்ச|கிடைத்த|சம்பாதி|சம்பளம்|சாலரி|பென்ஷன்")
_SPEND_Q = (r"\b(spend|spent|spending|expense|expenses|expenditure|paid|pay|payment|payments|cost|bought|purchase)\b|செலவு|செலவ|கொடுத்த|"
            r"குடுத்த|வாங்கின|கட்டின|கட்டியிருக்|கட்டி")
_HIGH = (r"\b(highest|most|maximum|max|top|biggest|largest|more|major|main|big|best|strongest|costliest)\b|அதிகம்|அதிக|அதிகமா|பெரிய|ஜாஸ்தி|"
         r"மிகப்பெரிய|அதிகபட்ச|டாப்|ரொம்ப|நிறைய")
_LOW = (r"\b(lowest|least|minimum|min|smallest|lesser|less|fewest|small|weakest|worst|cheapest)\b|குறைவு|குறைந்த|குறைவா|கம்மி|சின்ன|சிறிய|"
        r"குறைச்ச|குறைஞ்ச")
# The size of ONE entry (biggest, smallest, the amount) rather than which category.
_SIZE_WORDS = (r"\b(biggest|largest|smallest|cheapest|costliest|single|thing i|entry|transaction|payment|purchase|one time|amount|credit|receipt|"
               r"deposit)\b|பெரிய|சின்ன|சிறிய|தொகை|பதிவு|ஒரே தடவை|amount")
_CATEGORY_Q = (r"\bcategor|\bon what\b|\bon which\b|\bwhere did\b|\bwhat did i spend\b|\bspent (the )?most on\b|"
               r"\bspend (the )?most on\b|\bwhich (thing|item|area|head)|\bwhat (thing|item|area)|\bsource|\bcame from\b|"
               r"\bcome from\b|\bfrom where\b|\bwhere (does|do|did) (most|my)|"
               r"எதுக்கு|எதுல|எந்த வகை|எதற்கு|எந்த விஷயத்துக்கு|எதுல இருந்து|எங்க இருந்து|எந்த வழி|வகை")
_BALANCE = (r"\b(balance|balances|left in|in my|do i have|available|is there in|remaining in|due|owe|outstanding|have in)\b|"
            r"இருப்பு|பேலன்ஸ்|இருக்கு|இருக்கிறது|மீதி இருக்கு|பாக்கி|கட்ட வேண்டியது|டியூ|due")
_TOTAL_BAL = (r"\b(overall|total|all (my )?accounts|all together|altogether|net worth|in all|combined|everything|totally)\b"
              r".*\b(balance|money|have)\b|\bbalance\b.*\b(all|together|overall|total|combined)\b|"
              r"how much money (do i have|have i got|is there)(?! in)|how much do i have (altogether|in total|overall)|\bnet worth\b|"
              r"மொத்த இருப்பு|மொத்தம் இருப்பு|மொத்தமா எவ்வளவு|எல்லா ?க் ?கணக்கி|எல்லா அக்கவுண்ட|மொத்தம் எவ்வளவு பணம்|"
              r"மொத்த பணம்|மொத்தமா எவ்ளோ|எல்லாம் சேர்த்து|சேர்த்து எவ்வளவு|மொத்த பேலன்ஸ|ஓவரால்|எல்லா கணக்கு")
_LEFT = (r"\b(save|saved|saving|savings|left over|leftover|left|remaining|remain|surplus|balance after|net|minus)\b|"
         r"மீதம்|மிச்சம்|சேமிப்பு|சேமிச்ச|சேமித்த|மிஞ்சி|மிச்ச|மீதி")
_COUNT = r"\bhow many\b|\bnumber of\b|\bcount\b|எத்தனை"
_INCOME_HINT = list(lx.INCOME_WORDS)
_EXPENSE_HINT = [w for w in lx.EXPENSE_WORDS if w not in ("for",)]

_DELETE = (r"\b(delete|remove|erase|wipe|scrap)\b|நீக்கு|நீக்கிடு|நீக்கணும்|நீக்க(?=\s|$)|நிக்கு|நிக்க(?=\s|$)|அழி|அழிச்சிடு|அழிச்சுடு|டெலீட்|"
           r"டிலீட்|எடுத்துடு|எடுத்திடு|எடுத்துரு|தூக்கிடு|delete பண்ணு|remove பண்ணு|cancel பண்ணு")
_EDIT = (r"\b(change|edit|update|correct|modify|fix|make|set)\b|மாத்து|மாற்று|மாத்திடு|மாற்றவும்|திருத்து|திருத்தம்|"
         r"ஆக்கு|மாத்துங்க|மாற்றணும்|மாத்தணும்|மாத்திரு")
_TA_EDIT_VERB = r"^(மாத்து|மாற்று|மாத்திடு|மாற்றவும்|திருத்து|ஆக்கு|மாத்துங்க|மாற்றணும்|மாத்தணும்|மாத்திரு|change|edit)"
# Words that point at an entry already saved.
_SAVED_REF = (r"\b(last|previous|latest|recent|earlier|entry|entries|transaction|transactions|record|added|saved|"
              r"yesterday|yesterdays|today|todays|morning|this mornings)\b|கடைசி|பதிவ|என்ட்ரி|entry|நேத்து|நேற்று|"
              r"இன்னைக்கு|போட்ட|சேர்த்த|முன்னாடி")
_LAST = r"\b(last|previous|latest|recent|most recent|recently)\b|கடைசி|கடைசியா|இப்போ போட்ட|இப்ப போட்ட|சமீபத்திய"
_JUST = r"\b(just|you just|what you|right now)\b|இப்போ போட்ட|இப்ப போட்ட|இப்போ சேர்த்த"
_NEGATION = r"\b(not|no)\b|இல்ல|இல்லை|வேண்டாம்"
_ALL = r"\b(all|both|everything|each|all of them|all three)\b|எல்லா|ரெண்டும்|ரெண்டுமே|மூணுமே|எல்லாமே|எல்லாத்தையும்"
_SPLIT = re.compile(r"[,;]| and then | and also | and | also | then | plus | மற்றும் | அப்புறம் | அப்பறம் | அதோட | பிறகு ")


# --- new accounts and reading entries out ---------------------------------------------------

_NEW_ACCOUNT = (r"\b(new|another)\b.*\b(account|wallet|credit card|debit card)\b|"
                r"\b(add|create|open|start|make)\b (a |an |one |my )?(new )?(\w+ ){0,2}(account|wallet)\b|"
                r"\baccount (called|named)\b|\baccount (create|open|add)|"
                r"(புதுசா|புதிதா|புதிதாக|புதிய|புது) (ஒரு )?(கணக்கு|அக்கவுண்ட்|account|கார்டு|card)|"
                r"(கணக்கு|அக்கவுண்ட்|account) (கிரியேட்|create|ஓபன்|உருவாக்கு)|"
                r"புது ?(கணக்கு|அக்கவுண்ட்|account|கார்டு|card)|புதிய ?(கணக்கு|அக்கவுண்ட்)|"
                r"(கணக்கு|அக்கவுண்ட்|account)(ஐ|ை)? ?(சேர்|திற|ஓபன்|open|add|உருவாக்கு)")
_ACCOUNT_TYPES = [
    ("CREDIT_CARD", r"credit card|கிரெடிட் கார்டு|க்ரெடிட் கார்டு|கிரெடிட்"),
    ("DEBIT_CARD", r"debit card|டெபிட் கார்டு|atm card"),
    ("UPI", r"\b(upi|gpay|google pay|phonepe|phone pe|paytm|wallet)\b|யுபிஐ|ஜிபே|போன்பே|வாலட்"),
    ("LOAN", r"\bloan\b|கடன்|லோன்"),
    ("INVESTMENT", r"\b(investment|fd|fixed deposit|mutual fund|shares|stocks|rd|recurring deposit)\b|முதலீடு|சேமிப்புத் திட்டம்"),
    ("CASH", r"\b(cash|purse|cash box)\b|ரொக்கம்|கேஷ்|பர்ஸ்|உண்டியல்"),
    ("BANK", r"\b(bank|savings|current account|salary account)\b|வங்கி|பேங்க்|சேமிப்புக் கணக்கு"),
]
_NAME_STOP = {
    "add", "create", "open", "start", "make", "a", "an", "one", "my", "new", "another", "account", "accounts", "called",
    "named", "name", "is", "it", "call", "with", "of", "the", "please", "i", "want", "to", "have", "and", "balance",
    "starting", "opening", "rupees", "rs", "due", "owed", "owe", "in", "for", "can", "you", "type", "its", "add",
    "bank", "savings", "credit", "debit", "card", "upi", "wallet", "loan", "cash", "investment", "current", "now",
    "புது", "புதிய", "கணக்கு", "அக்கவுண்ட்", "சேர்", "சேர்க்கணும்", "சேரு", "திற", "ஓபன்", "பண்ணு", "பண்ணுங்க",
    "உருவாக்கு", "பெயர்", "பேர்", "பேரு", "ஒரு", "இருப்பு", "தொடக்க", "ரூபாய்", "கார்டு", "வங்கி", "பேங்க்", "கடன்",
    "கிரெடிட்", "டெபிட்", "என்", "எனக்கு", "வேணும்", "வேண்டும்", "அதுக்கு", "அதுக்கு", "வை", "வைங்க", "னு", "என்று",
    "ஆக", "யுபிஐ", "ரொக்கம்", "கேஷ்", "account-ஐ", "கணக்கை", "அக்கவுண்டை", "ஐ", "புதுசா", "புதுசு", "ஒண்ணு",
    "கிரியேட்", "create", "pannu", "pannane", "pannunga", "panni", "podu", "or", "so", "and", "then", "okay", "ok",
    "சேர்த்து", "சேர்த்துடு", "பண்ணிடு", "பண்ணுங்க", "புதிதாக", "புதிதா", "புதிய", "ஓபனிங்", "opening", "பேலன்ஸ்",
}


def account_type_of(s: str) -> str | None:
    for acc_type, pattern in _ACCOUNT_TYPES:
        if re.search(pattern, s):
            return acc_type
    return None


_TYPE_WORDS = {"bank", "savings", "credit", "debit", "card", "upi", "wallet", "loan", "cash", "investment", "current",
               "வங்கி", "பேங்க்", "கார்டு", "கிரெடிட்", "டெபிட்", "கடன்"}


def account_name_from(text: str, answer: bool = False) -> str:
    """The name in "add a bank account called SBI Savings with 5000" -> "SBI Savings";
    a bare answer to "What should I call it?" ("Indian Bank") is the name itself."""
    raw = re.sub(r"[^\w\s஀-௿&.-]", " ", text).strip()
    m = re.search(r"\b(called|named|name is|name it|call it)\b(.*)|(?:பெயர்|பேர்|பேரு)\s*(.*)", raw, re.I)
    explicit = bool(m) or answer
    if m:
        raw = (m.group(2) or m.group(3) or "").strip()
        raw = re.split(r"\b(with|and|balance|starting|opening|having)\b|,|இருப்பு|தொடக்க", raw)[0]
    words = []
    for w in raw.split():
        lw = w.lower()
        # "Indian Bank", "SBI Savings": a type word after a name word (or in a plain answer) is part of the name
        keep_type = lw in _TYPE_WORDS and (explicit or bool(words))
        if (lw in _NAME_STOP and not keep_type) or re.fullmatch(r"\d+(\.\d+)?", lw) or _token_number(lw, None):
            continue
        words.append(w if _is_ta(w) else (w.upper() if len(w) <= 4 and w.isalpha() and w.lower() in
                                         {"sbi", "hdfc", "icici", "iob", "kvb", "tmb", "pnb", "boi", "idbi", "lic"}
                                         else w[:1].upper() + w[1:]))
    return " ".join(words)[:60]


_FIND_LAST = (r"\b(last|latest|most recent|previous)( added| saved| one)? (entry|transaction|expense|payment|income|"
              r"record|thing i|thing that|credit)\b|\bwhat did i (add|save|enter) last\b|"
              r"கடைசி ?(பதிவு|செலவு|வரவு|என்ட்ரி|entry)|கடைசியா (என்ன|எது|போட்ட)")
_WHEN = r"\bwhen (did|was|have)\b|எப்போ|எப்ப\b|என்னைக்கு"
_LIST = (r"\b(list|read|tell me|show|give me|say)\b.*\b(entries|transactions|expenses|records|payments|spendings|"
         r"incomes)\b|\bwhat (are|were) (my|the)\b.*\b(entries|transactions)\b|\bdetails?\b|\bwhat all did i\b|"
         r"\bwhat did i (buy|spend on|pay for) (today|yesterday)\b|"
         r"பதிவுகள் (என்ன|சொல்லு|படி)|என்னென்ன செலவு|என்ன என்ன செலவு|என்னென்ன பதிவு|என்னென்ன வாங்கின|விவரம்|டீடெயில்|"
         r"எல்லாத்தையும் சொல்லு|எல்லாத்தையும் காட்டு|எல்லாம் சொல்லு|எல்லா செலவும்|எல்லா பதிவும்|"
         r"\b(list|tell|show) (me )?(all|every)\b")
_FOCUS_REF = r"\b(it|that|this|that one|this one|that entry|this entry)\b|அதை|அத\b|இதை|அந்தப் பதிவ|அந்த பதிவ"


def period_said(s: str) -> str | None:
    for pattern, name in _PERIODS[:-1]:  # the last one is the plain-"month" fallback
        if re.search(pattern, s):
            return name
    return None


class RuleBasedParser:
    name = "parser"

    @staticmethod
    def _money(text: str, tokens: list[str], ctx: Context) -> ToolCall | None:
        from . import money_talk  # it imports this module

        if ctx.money is not None:
            # a loan or transfer is being built: this sentence answers its question or corrects it
            fields = money_talk.answer(text, ctx)
            if fields:
                return ToolCall("money", {"kind": ctx.money.get("kind"), "args": fields})
            intent = control_intent(text, tokens=tokens)
            if intent:
                return ToolCall("control", {"intent": intent})
        if not ctx.fresh and ctx.money is None:
            return None
        plan = money_talk.understand(text, money_talk.talk_ctx(ctx))
        return ToolCall("money", {"kind": plan.kind, "args": plan.args}) if plan is not None else None

    def understand(self, text: str, ctx: Context) -> ToolCall | None:
        s = normalise(text)
        tokens = s.split()
        if not tokens:
            return None
        # Loans, payments, transfers, statements, books and sharing: the rules in money_talk.py.
        money = self._money(text, tokens, ctx)
        if money is not None:
            return money
        numbers = find_numbers(tokens)
        amount_num = pick_amount(tokens, numbers)
        amount = amount_num["value"] if amount_num else None
        income_said = _has(tokens, _INCOME_HINT)
        strong_income = _has(tokens, lx.STRONG_INCOME_WORDS)
        expense_said = _has(tokens, _EXPENSE_HINT)
        prefer = "INCOME" if income_said and not expense_said else "EXPENSE" if expense_said and not income_said else None
        category, cat_span = match_category(tokens, ctx, prefer)
        skip = set(range(*cat_span)) if cat_span else set()
        account, _ = match_account(tokens, ctx, skip)
        pending = ctx.pending is not None or bool(ctx.pending_items)

        # Adding an account: the draft's name, type or starting balance.
        if ctx.new_account is not None:
            intent = control_intent(text, tokens=tokens)
            if intent:
                return ToolCall("control", {"intent": intent})
            args = {}
            acc_type = account_type_of(s)
            if acc_type:
                args["type"] = acc_type
            if amount is not None:
                args["opening"] = amount
            if re.search(r"\b(called|named|name is|name it|call it)\b|பெயர்|பேர்", s) or not ctx.new_account.get("name"):
                name = account_name_from(text, answer=not acc_type and amount is None)
                if name:
                    args["name"] = name
            return ToolCall("create_account", args) if args else None
        if not pending and re.search(_NEW_ACCOUNT, s) and not (category and amount is not None and s.startswith("add ") and not
                                                                re.search(r"\b(new|another|called|named)\b|புது|புதிய", s)):
            args = {"type": account_type_of(s) or "BANK"}
            if amount is not None:
                args["opening"] = amount
            name = account_name_from(text)
            if name:
                args["name"] = name
            return ToolCall("create_account", args)

        # Change or delete an entry already saved ("delete the last entry", "நேத்து பெட்ரோல் 600 ஆக மாத்து").
        if not pending:
            change = self._change(s, tokens, amount_num, ctx, income_said)
            if change:
                return change

        # A yes / no / undo / close / list said on its own.
        intent = control_intent(text, tokens=tokens)
        if intent and pending and (amount is not None or account or (category and intent == "cancel")):
            intent = None  # "no, from bank" / "இல்ல பென்ஷன் வந்தது" is a correction
        if intent in ("undo", "close") or (intent and pending):
            return ToolCall("control", {"intent": intent})

        topic = chat_topic(s)
        if topic and amount is None and (category is None or len(tokens) <= 3
                                         or topic in ("how_are_you", "who_are_you", "help", "date", "thanks")):
            return ToolCall("chat", {"topic": topic})

        if amount is None:
            for lang_code, pattern in _LANG:
                if re.search(pattern, s) and (re.search(_LANG_VERB, s) or len(tokens) <= 3):
                    return ToolCall("control", {"intent": "set_language", "target": lang_code})
            if not _re(s, r"\b(how much|how many|what|which)\b|எவ்வளவு|எவ்ளோ|எத்தனை|எது"):
                for page, pattern in _OPEN:
                    if re.search(pattern, s) and (page != "history" or period_said(s) is None):
                        if _is_ta(s) and page in ("history", "accounts", "settings", "home") and not re.search(_OPEN_VERB_TA, s) \
                                and not re.search(r"\b(open|show|go|take|display|see|view)\b", s):
                            continue
                        return ToolCall("control", {"intent": "open", "target": page})

        # A follow-up answer or a correction: only what this sentence adds.
        if pending:
            args = {}
            if amount is not None:
                args["amount"] = amount
            neg = re.search(_NEGATION, s)
            if neg:  # "card இல்ல cash", "not cash, bank": the account after the "not"
                after = s[neg.end():].split()
                acc_after, _ = match_account(after, ctx) if after else (None, None)
                account = acc_after or account
            if account:
                args["account_id"] = account.id
            if category:
                args["category_id"] = category.id
            when = entry_date(s, ctx) or (ctx.today if _re(s, r"\btoday\b|இன்னைக்கு|இன்று|இன்னிக்கு") else None)
            if when:
                args["date"] = when.isoformat()
            if args:
                return ToolCall("create_transaction", args)
            return ToolCall("control", {"intent": intent}) if intent else None

        if amount is None and (_re(s, _FIND_LAST) or _re(s, _LIST) or (_re(s, _WHEN) and (category or account))):
            return self._find(s, ctx, category, account)

        asks = _re(s, _QUESTION) or (_re(s, _HIGH + "|" + _LOW) and _re(s, _SPEND_Q + "|" + _INCOME_Q + "|" + _SIZE_WORDS
                                                                         + "|" + _CATEGORY_Q))
        if amount is None and asks:
            if not (_re(s, _MONEY_Q) or category or account):
                return None
            return self._question(s, tokens, ctx, category, account)

        if amount is None and account is None and not (category and (income_said or expense_said)):
            return None  # "அம்மா சாப்பிட்டியா": a food word, but not an entry

        many = self._many(text, ctx)
        if many:
            return many
        if strong_income and category is not None and category.kind == "EXPENSE" and not expense_said:
            # "கீழ் வீட்டு வாடகை வந்தது": rent *received* is other income
            category = next((c for c in ctx.categories if c.key == "other_income"), None)
        return ToolCall("create_transaction", self._entry(s, tokens, ctx, amount, category, account, income_said,
                                                          cat_span))

    # --- one entry -----------------------------------------------------------------

    def _entry(self, s, tokens, ctx, amount, category, account, income_said, cat_span=None) -> dict:
        kind = category.kind if category else ("INCOME" if income_said else "EXPENSE")
        when = entry_date(s, ctx) or ctx.today
        return {
            "type": kind,
            "amount": amount,
            "account_id": account.id if account else None,
            "category_id": category.id if category else None,
            "date": when.isoformat(),
            "note": " ".join(tokens[cat_span[0]:cat_span[1]]).capitalize() if cat_span else "",
        }

    def _entry_of(self, text: str, ctx: Context) -> dict:
        s = normalise(text)
        tokens = s.split()
        income = _has(tokens, _INCOME_HINT)
        expense = _has(tokens, _EXPENSE_HINT)
        prefer = "INCOME" if income and not expense else "EXPENSE" if expense and not income else None
        cat, span = match_category(tokens, ctx, prefer)
        acc, _ = match_account(tokens, ctx, set(range(*span)) if span else set())
        num = pick_amount(tokens, find_numbers(tokens))
        return self._entry(s, tokens, ctx, num["value"] if num else None, cat, acc, income, span)

    # --- several entries -------------------------------------------------------------

    def _many(self, text: str, ctx: Context) -> ToolCall | None:
        """"tea 20 cash, bus 30 and petrol 500 on card" -> one item per amount."""
        s = normalise(text)
        tokens = s.split()
        money = [n for n in find_numbers(tokens) if pick_amount(tokens, [n]) is not None]
        if len(money) < 2:
            return None
        # 1. Split where the speaker did: commas, "and", "then", "மற்றும்".
        raw = re.sub(r"(?<=\d),(?=\d)", "", text.lower())
        parts = [p.strip() for p in _SPLIT.split(f" {raw} ") if p and p.strip()]
        pieces: list[str] = []
        for part in parts:
            if extract_amount(part) is None and pieces:
                pieces[-1] += " " + part  # ", all from cash" belongs to what came before
            else:
                pieces.append(part)
        pieces = [p for p in pieces if extract_amount(p) is not None]
        # 2. No separators: each amount with the words around it.
        if len(pieces) < 2:
            amount_first = money[0]["start"] == 0
            pieces = []
            for k, n in enumerate(money):
                if amount_first:
                    start, end = n["start"], money[k + 1]["start"] if k + 1 < len(money) else len(tokens)
                else:
                    start = pieces_end if k else 0
                    end = n["end"]
                    limit = money[k + 1]["start"] if k + 1 < len(money) else len(tokens)
                    # the account or "rupees" right after an amount belong to it
                    while end < limit and (tokens[end] in lx.RUPEE_WORDS or match_account(tokens[end:end + 1], ctx)[0]
                                           or tokens[end] in ("from", "by", "on", "in", "through", "using")):
                        end += 1
                    if k + 1 == len(money):
                        end = len(tokens)
                pieces_end = end
                pieces.append(" ".join(tokens[start:end]))
        items = [self._entry_of(p, ctx) for p in pieces]
        if sum(1 for it in items if it["category_id"]) < 2:
            return None  # "lunch 200 for 2 people" is one entry
        said = [it["account_id"] for it in items if it["account_id"]]
        last_tokens = normalise(pieces[-1]).split()
        last_num = pick_amount(last_tokens, find_numbers(last_tokens))
        _, acc_span = match_account(last_tokens, ctx)
        trailing = (len(said) == 1 and items[-1]["account_id"] and last_num and acc_span
                    and acc_span[0] >= last_num["end"] and len(last_tokens) - acc_span[1] <= 2)
        if len(set(said)) == 1 and (_re(s, _ALL) or trailing):  # "all from cash", "... and dinner 700 on card"
            for it in items:
                it["account_id"] = said[0]
        when = entry_date(s, ctx)
        if when:
            for it in items:
                it["date"] = when.isoformat()
        return ToolCall("create_many", {"items": items})

    # --- reading entries out ------------------------------------------------------------

    def _find(self, s, ctx, category, account) -> ToolCall:
        last = _re(s, _FIND_LAST) or _re(s, _WHEN)
        args = {"which": "last" if last else "all"}
        period = period_said(s)
        days = [d for d, _, _ in day_dates(s.split(), ctx)]
        if len(days) == 1:
            args["date"] = days[0].isoformat()
        elif period and period != "all":
            args["period"] = period
        if category:
            args["category_id"] = category.id
        if account:
            args["account_id"] = account.id
        if _re(s, r"\b(income|incomes|credit|received)\b|வரவு|வருமான"):
            args["type"] = "INCOME"
        elif _re(s, r"\b(expense|expenses|payment|payments|spend|spent)\b|செலவு"):
            args["type"] = "EXPENSE"
        return ToolCall("find_entries", args)

    # --- questions -------------------------------------------------------------------

    def _question(self, s, tokens, ctx, category, account) -> ToolCall:
        spend_q = _re(s, _SPEND_Q)
        income_q = _re(s, _INCOME_Q) and not spend_q
        high, low = _re(s, _HIGH), _re(s, _LOW)
        category_q = _re(s, _CATEGORY_Q)
        size_q = _re(s, _SIZE_WORDS)
        if _re(s, _TOTAL_BAL) and not (high or low or spend_q or income_q or _re(s, r"\bminus\b")) and (
                not account or _re(s, r"\b(all|total|overall|together|altogether|combined)\b|மொத்த|எல்லா|சேர்த்து")):
            metric = "total_balance"
        elif _re(s, _COUNT):
            metric = "count"
        elif (high or low) and (income_q or (category and category.kind == "INCOME" and not spend_q)):
            single = size_q and not (category_q and not _re(s, r"\b(credit|receipt|deposit|entry|transaction)\b|தொகை|பதிவு"))
            if _re(s, r"\b(highest|lowest) income\b|அதிக வருமான|குறைந்த வருமான|குறைவான வருமான"):
                single = False
            if single:
                metric = "largest_income" if high and not low else "smallest_income"
            else:
                metric = "top_income_category" if high and not low else "lowest_income_category"
        elif high or low:
            single = size_q and not (category_q and not _re(s, r"\b(entry|transaction|single|payment|purchase)\b|பதிவு|தொகை"))
            if _re(s, r"\b(highest|lowest|least|most|minimum|maximum) (expense|spending|spend)\b") and not _re(s, r"\b(entry|transaction|single|payment)\b"):
                single = _re(s, r"\bexpense\b") and not category_q
            if single:
                metric = "largest_expense" if high and not low else "smallest_expense"
            else:
                metric = "top_category" if high and not low else "lowest_category"
        elif _re(s, _BALANCE) and (account or not (spend_q or _re(s, _INCOME_Q))) and not (_re(s, _LEFT) and not account):
            metric = "balance" if account else "total_balance"
        elif _re(s, _LEFT):
            metric = "balance" if account and not _re(s, r"\b(save|saved|saving|savings)\b|சேமி") else "left"
        elif income_q or (category and category.kind == "INCOME" and not spend_q):
            metric = "total_income"
        else:
            metric = "total_expense"
        cat_ok = category is not None and metric not in ("balance", "total_balance", "top_category", "lowest_category",
                                                         "top_income_category", "lowest_income_category", "left")
        if cat_ok and metric in ("total_expense", "largest_expense", "smallest_expense") and category.kind != "EXPENSE":
            cat_ok = False
        if cat_ok and metric in ("total_income", "largest_income", "smallest_income") and category.kind != "INCOME":
            cat_ok = False
        args = {
            "metric": metric,
            "period": "month" if metric in ("balance", "total_balance") else period_of(s),
            "account_id": account.id if account and metric != "total_balance" else None,
            "category_id": category.id if cat_ok else None,
        }
        days = [d for d, _, _ in day_dates(tokens, ctx)]
        if days and metric not in ("balance", "total_balance"):
            args.update(period="custom", from_date=min(days).isoformat(), to_date=max(days).isoformat())
        return ToolCall("fetch_report", args)

    # --- changing a saved entry --------------------------------------------------------

    def _change(self, s, tokens, amount_num, ctx, income_said) -> ToolCall | None:
        deleting = _re(s, _DELETE)
        editing = (_re(s, _EDIT) or _re(s, r"\bshould be\b|\bmust be\b")) and not deleting
        if not (deleting or editing):
            return None
        ref = _re(s, _SAVED_REF) or _re(s, r"\b(i added|i saved|i entered|you added|wrongly|by mistake)\b")
        english_split = _re(s, r"\b(to|as|into|should be|must be)\b")
        if editing and not _is_ta(s) and not english_split and not (ref and _re(s, r"\b(change|edit|update|correct|modify)\b")):
            return None  # "make tea 20" is an entry
        if deleting and income_said and not _re(s, _LAST + r"|\b(entry|record)\b|பதிவ"):
            return None  # "ticket cancel பண்ணேன் refund 120 வந்தது" is an entry
        if deleting and _re(s, _JUST) and not _re(s, r"\b(last|entry|record)\b|கடைசி|பதிவ"):
            return None  # "remove what you just added": undo
        find_tokens, new_tokens = tokens, []
        if editing:
            find_tokens, new_tokens = self._split_edit(s, tokens, amount_num, ctx)
        find_cat, f_span = match_category(find_tokens, ctx)
        find_acc, _ = match_account(find_tokens, ctx, set(range(*f_span)) if f_span else set())
        find_amount = pick_amount(find_tokens, find_numbers(find_tokens))
        when = entry_date(" ".join(find_tokens), ctx)
        find = {}
        if find_cat:
            find["category_id"] = find_cat.id
        if find_acc and not editing:
            find["account_id"] = find_acc.id
        if find_amount:
            find["amount"] = find_amount["value"]
        if when:
            find["date"] = when.isoformat()
        shown = bool(ctx.focus) and not find and _re(s, _FOCUS_REF)
        if shown:
            ref = True
        if not ref and not find:
            return None
        if editing and not ref and not english_split and not _is_ta(s):
            return None
        which = "shown" if shown else "last" if (_re(s, _LAST) or not find) else "match"
        if deleting and shown:
            return ToolCall("change_transaction", {"action": "delete", "which": "shown", "find": {}, "changes": {}})
        if deleting:
            if not find and not _re(s, _LAST + r"|\b(entry|transaction|record)\b|பதிவ|என்ட்ரி"):
                return None
            return ToolCall("change_transaction", {"action": "delete", "which": which, "find": find, "changes": {}})
        changes = {}
        new_amount = pick_amount(new_tokens, find_numbers(new_tokens))
        if new_amount:
            changes["amount"] = new_amount["value"]
        new_cat, n_span = match_category(new_tokens, ctx)
        if new_cat and (not find_cat or new_cat.id != find_cat.id):
            changes["category_id"] = new_cat.id
        new_acc, _ = match_account(new_tokens, ctx, set(range(*n_span)) if n_span else set())
        if new_acc:
            changes["account_id"] = new_acc.id
        new_date = entry_date(" ".join(new_tokens), ctx)
        if new_date:
            changes["date"] = new_date.isoformat()
        if not changes and not (find or _re(s, _LAST + r"|\b(entry|record)\b|பதிவ|என்ட்ரி|entry")):
            return None
        return ToolCall("change_transaction", {"action": "edit", "which": which, "find": find, "changes": changes})

    def _split_edit(self, s, tokens, amount_num, ctx) -> tuple[list[str], list[str]]:
        """Which words find the entry, and which give the new values.
        English: "change yesterday's petrol to 600" -> after "to".
        Tamil: "நேத்து பெட்ரோல் 600 ஆக மாத்து" -> the last thing said before the verb."""
        m = re.search(r"\b(to|as|into|should be|must be)\b", s)
        if m:
            k = len(s[: m.start()].split())
            return tokens[:k], tokens[k + len(m.group().split()):]
        verb = next((i for i, t in enumerate(tokens) if re.match(_TA_EDIT_VERB, t)), None)
        if verb is None:
            if amount_num is not None:
                return tokens[: amount_num["start"]], tokens[amount_num["start"]:]
            return tokens, []
        before = tokens[:verb]
        starts = []
        for num in find_numbers(before):
            if pick_amount(before, [num]):
                starts.append(num["start"])
        acc, a_span = match_account(before, ctx)
        if acc and a_span:
            starts.append(a_span[0])
        cat, c_span = match_category(before, ctx)
        if cat and c_span and c_span[0] > 0:
            starts.append(c_span[0])
        if not starts:
            return before, []
        k = max(starts)
        return before[:k], before[k:]
