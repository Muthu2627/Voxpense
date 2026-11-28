"""Fixed reply sentences in English and Tamil. OWNER: Muthu (starter version).

Rule: the AI never writes user-facing text. Every spoken sentence comes from
here, filled with numbers the ledger computed, so what is spoken always equals
what is saved. Amounts: English in words ("two hundred rupees"); Tamil uses
numerals ("200 ரூபாய்") until a Tamil number-to-words function exists
(prototype decision, section 8.6).
"""

from __future__ import annotations

from datetime import date, timedelta

# --- English number words (Indian system) ------------------------------------
_ONES = ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
         "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def _two(n: int) -> str:
    return _ONES[n] if n < 20 else _TENS[n // 10] + (f" {_ONES[n % 10]}" if n % 10 else "")


def _three(n: int) -> str:
    h, r = divmod(n, 100)
    return (f"{_ONES[h]} hundred" if h else "") + (" " if h and r else "") + (_two(r) if r else "")


def in_words(n: float) -> str:
    """150000 -> 'one lakh fifty thousand'; 250 -> 'two hundred fifty'."""
    n = round(abs(n))
    if n == 0:
        return "zero"
    parts = []
    crore, n = divmod(n, 10_000_000)
    lakh, n = divmod(n, 100_000)
    thousand, n = divmod(n, 1000)
    if crore:
        parts.append(f"{in_words(crore)} crore")
    if lakh:
        parts.append(f"{_two(lakh)} lakh")
    if thousand:
        parts.append(f"{_two(thousand)} thousand")
    if n:
        parts.append(_three(n))
    return " ".join(parts)


def say_amount(amount: float, lang: str) -> str:
    whole = round(amount)
    if lang == "ta":
        return f"{whole} ரூபாய்"
    return "one rupee" if whole == 1 else f"{in_words(whole)} rupees"


def say_date(d: date, today: date, lang: str) -> str:
    if d == today:
        return "இன்று" if lang == "ta" else "today"
    if d == today - timedelta(days=1):
        return "நேற்று" if lang == "ta" else "yesterday"
    return d.strftime("%d %B") if lang == "en" else d.strftime("%d-%m-%Y")


PERIOD_NAMES = {
    "en": {"today": "today", "yesterday": "yesterday", "week": "this week", "prevWeek": "last week",
           "month": "this month", "lastMonth": "last month", "all": "in total", "custom": "in that period"},
    "ta": {"today": "இன்று", "yesterday": "நேற்று", "week": "இந்த வாரம்", "prevWeek": "போன வாரம்",
           "month": "இந்த மாதம்", "lastMonth": "போன மாதம்", "all": "மொத்தம்", "custom": "அந்தக் காலத்தில்"},
}

T = {
    "en": {
        "ask_amount": "How much was it?",
        "ask_account": "Which account? {options}",
        "ask_category": "Which category? {options}",
        "confirm_expense": "{amount}, {category}, from {account}, {date}. Shall I save it?",
        "confirm_income": "{amount} received, {category}, into {account}, {date}. Shall I save it?",
        "unusual": "That's {amount}. Is that right?",
        "answer_expense": "You spent {amount} {period}.",
        "answer_expense_cat": "You spent {amount} on {category} {period}.",
        "answer_income": "You received {amount} {period}.",
        "answer_balance": "{account} balance is {amount}.",
        "answer_owed": "You owe {amount} on {account}.",
        "not_understood": "Sorry, I didn't catch that. Please say it again.",
        "ai_busy": "The assistant is busy right now. Please use the form.",
    },
    "ta": {
        "ask_amount": "எவ்வளவு?",
        "ask_account": "எந்தக் கணக்கு? {options}",
        "ask_category": "எந்த வகை? {options}",
        "confirm_expense": "{amount}, {category}, {account} கணக்கிலிருந்து, {date}. சேமிக்கவா?",
        "confirm_income": "{amount} வரவு, {category}, {account} கணக்கில், {date}. சேமிக்கவா?",
        "unusual": "{amount}. சரியா?",
        "answer_expense": "{period} {amount} செலவு.",
        "answer_expense_cat": "{period} {category}க்கு {amount} செலவு.",
        "answer_income": "{period} {amount} வரவு.",
        "answer_balance": "{account} இருப்பு {amount}.",
        "answer_owed": "{account} கட்ட வேண்டியது {amount}.",
        "not_understood": "மன்னிக்கவும், புரியவில்லை. மீண்டும் சொல்லுங்கள்.",
        "ai_busy": "உதவியாளர் இப்போது பிஸியாக உள்ளார். படிவத்தைப் பயன்படுத்துங்கள்.",
    },
}


def t(key: str, lang: str, **params) -> str:
    table = T.get(lang, T["en"])
    return table.get(key, T["en"][key]).format(**params)


def name_of(item, lang: str) -> str:
    """Account/category label in the app language, falling back to English."""
    return (getattr(item, "name_ta", None) if lang == "ta" else None) or item.name_en


def join_options(labels: list[str], lang: str) -> str:
    if not labels:
        return ""
    if len(labels) == 1:
        return labels[0]
    sep = " அல்லது " if lang == "ta" else " or "
    return ", ".join(labels[:-1]) + sep + labels[-1]
