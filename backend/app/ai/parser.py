"""Rule-based understander: the no-key fallback. OWNER: Muthu (this is a working stub).

Handles short sentences the way understand() in docs/voxpense-prototype.html does:
    "Lunch 200 rupees, paid in cash"      -> create_transaction(EXPENSE, 200, cash, food, today)
    "Got pension 25000 in Canara bank"    -> create_transaction(INCOME, 25000, bank, pension)
    "Yesterday I gave two fifty for the bus from cash" -> EXPENSE 250, travel, yesterday
    "How much did we spend this month?"   -> fetch_report(total_expense, month)
    "What is my cash balance?"            -> fetch_report(balance, account=cash)
    "இந்த மாதம் எவ்வளவு செலவு?"              -> fetch_report(total_expense, month)

How it works: lower-case the text, pull out the first number (digits or small
English number words), then match the longest account/category keyword that
appears in the text. Keywords come from the database (ctx), so new accounts
work immediately. Anything with none of amount/account/category -> None.
"""

from __future__ import annotations

import re
from datetime import timedelta

from .engine import Context, ToolCall

# --- number words ------------------------------------------------------------
_ONES = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_SCALES = {"hundred": 100, "thousand": 1000, "lakh": 100_000, "lakhs": 100_000}
_NUMBER_WORDS = set(_ONES) | set(_TENS) | set(_SCALES)

# Tamil number words the prototype's samples use (இருநூற்று ஐம்பது = 250).
_TA_WORDS = {
    "ஒரு": 1, "இரண்டு": 2, "மூன்று": 3, "நான்கு": 4, "ஐந்து": 5, "பத்து": 10, "இருபது": 20, "ஐம்பது": 50,
    "நூறு": 100, "இருநூறு": 200, "இருநூற்று": 200, "முன்னூறு": 300, "ஐநூறு": 500, "ஆயிரம்": 1000,
}

_QUESTION = re.compile(r"\b(how much|how many|what is|what's|total|spent|spend|balance)\b|எவ்வளவு|இருப்பு|மொத்தம்")
_INCOME_HINT = re.compile(r"\b(got|received|earned|credited|income|salary|pension)\b|வரவு|வந்தது|கிடைத்தது")
_YESTERDAY = re.compile(r"\byesterday\b|நேற்று|நேத்து")

_PERIODS = [
    (re.compile(r"\btoday\b|இன்று|இன்னைக்கு|இன்னிக்கு"), "today"),
    (re.compile(r"\byesterday\b|நேற்று|நேத்து"), "yesterday"),
    (re.compile(r"\b(last|previous) week\b|போன வாரம்"), "prevWeek"),
    (re.compile(r"\bthis week\b|இந்த வாரம்"), "week"),
    (re.compile(r"\b(last|previous) month\b|போன மாதம்"), "lastMonth"),
    (re.compile(r"\bthis month\b|இந்த மாதம்"), "month"),
]


def _norm(text: str) -> str:
    text = text.lower().replace("₹", " ").replace("rs.", " ").replace("rs", " ")
    return re.sub(r"[^\w\s஀-௿'-]", " ", text)


def _words_to_number(words: list[str]) -> int | None:
    """['two', 'fifty'] -> 250 (spoken hundreds); ['fifty', 'two'] -> 52;
    ['one', 'thousand', 'five', 'hundred'] -> 1500; ['twenty', 'five'] -> 25."""
    total, current = 0, 0
    for i, w in enumerate(words):
        nxt = words[i + 1] if i + 1 < len(words) else None
        if w in _ONES:
            # "two fifty" / "two five": a ones word followed by another number word
            # (not a scale) is a spoken hundred.
            if current == 0 and nxt is not None and nxt not in _SCALES:
                current = _ONES[w] * 100
            else:
                current += _ONES[w]
        elif w in _TENS:
            current += _TENS[w]
        elif w in _SCALES:
            scale = _SCALES[w]
            current = (current or 1) * scale
            if scale >= 1000:
                total += current
                current = 0
    total += current
    return total or None


def extract_amount(text: str) -> float | None:
    m = re.search(r"\d+(?:[.,]\d+)?", text)
    if m:
        return float(m.group().replace(",", "."))
    tokens = text.split()
    run: list[str] = []
    for tok in tokens + [""]:
        if tok in _NUMBER_WORDS:
            run.append(tok)
        elif run:
            return float(_words_to_number(run) or 0) or None
    for tok in tokens:
        if tok in _TA_WORDS:
            # "இருநூற்று ஐம்பது" -> 200 + 50
            vals = [_TA_WORDS[t] for t in tokens if t in _TA_WORDS]
            return float(sum(vals)) if vals else None
    return None


def _match(text: str, items, keywords_of):
    """The item whose longest keyword appears in the text (longest wins: 'google pay' beats 'pay')."""
    best, best_len = None, 0
    padded = f" {text} "
    for item in items:
        for kw in keywords_of(item):
            kw = kw.lower().strip()
            if kw and f" {kw} " in padded or (kw and len(kw) >= 4 and kw in text):
                if len(kw) > best_len:
                    best, best_len = item, len(kw)
    return best


def _period(text: str) -> str:
    for pattern, name in _PERIODS:
        if pattern.search(text):
            return name
    return "month"


class RuleBasedParser:
    name = "parser"

    def understand(self, text: str, ctx: Context) -> ToolCall | None:
        s = _norm(text)
        account = _match(s, ctx.accounts, lambda a: a.keywords)
        category = _match(s, ctx.categories, lambda c: c.keywords)
        amount = extract_amount(s)

        # A follow-up answer or a correction: return only what this sentence adds.
        if ctx.pending is not None:
            args = {}
            if amount is not None:
                args["amount"] = amount
            if account:
                args["account_id"] = account.id
            if category:
                args["category_id"] = category.id
            if _YESTERDAY.search(s):
                args["date"] = (ctx.today - timedelta(days=1)).isoformat()
            return ToolCall("create_transaction", args) if args else None

        if _QUESTION.search(s) and amount is None:
            if re.search(r"balance|left in|do i have|இருப்பு", s):
                metric = "balance"
            elif _INCOME_HINT.search(s):
                metric = "total_income"
            else:
                metric = "total_expense"
            return ToolCall(
                "fetch_report",
                {
                    "metric": metric,
                    "period": _period(s),
                    "account_id": account.id if account else None,
                    "category_id": category.id if (category and metric == "total_expense" and category.kind == "EXPENSE") else None,
                },
            )

        if amount is None and not account and not category:
            return None

        kind = "INCOME" if (category and category.kind == "INCOME") or _INCOME_HINT.search(s) else "EXPENSE"
        when = ctx.today - timedelta(days=1) if _YESTERDAY.search(s) else ctx.today
        return ToolCall(
            "create_transaction",
            {
                "type": kind,
                "amount": amount,
                "account_id": account.id if account else None,
                "category_id": category.id if (category and category.kind == kind) else None,
                "date": when.isoformat(),
                "note": _note(text, category),
            },
        )


def _note(text: str, category) -> str:
    """Short note: the category's matched word, capitalised, e.g. 'Lunch'. Empty when none."""
    if not category:
        return ""
    s = _norm(text)
    for kw in sorted(category.keywords, key=len, reverse=True):
        if kw.lower() in s:
            return kw.capitalize()
    return ""
