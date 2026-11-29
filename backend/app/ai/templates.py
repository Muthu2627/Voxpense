"""Fixed reply sentences in English and Tamil. OWNER: Muthu (starter version).

Rule: the AI never writes user-facing text. Every spoken sentence comes from
here, filled with numbers the ledger computed, so what is spoken always equals
what is saved. Amounts are spoken in words in both languages ("two hundred
rupees", "இருநூறு ரூபாய்"), so any voice, including the bundled Tamil one that
cannot read digits, says them right. The screen shows ₹ figures.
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


# --- Tamil number words (Indian system) ----------------------------------------
# Each unit has a standalone form and a joining form used when more follows:
# 200 = இருநூறு, 250 = இருநூற்று ஐம்பது; 1000 = ஆயிரம், 1500 = ஆயிரத்து ஐநூறு.
_TA_ONES = ["", "ஒன்று", "இரண்டு", "மூன்று", "நான்கு", "ஐந்து", "ஆறு", "ஏழு", "எட்டு", "ஒன்பது", "பத்து",
            "பதினொன்று", "பன்னிரண்டு", "பதின்மூன்று", "பதினான்கு", "பதினைந்து", "பதினாறு", "பதினேழு",
            "பதினெட்டு", "பத்தொன்பது"]
_TA_TENS = ["", "", "இருபது", "முப்பது", "நாற்பது", "ஐம்பது", "அறுபது", "எழுபது", "எண்பது", "தொண்ணூறு"]
_TA_TENS_J = ["", "", "இருபத்து", "முப்பத்து", "நாற்பத்து", "ஐம்பத்து", "அறுபத்து", "எழுபத்து", "எண்பத்து",
              "தொண்ணூற்று"]
_TA_HUNDREDS = ["", "நூறு", "இருநூறு", "முந்நூறு", "நானூறு", "ஐநூறு", "அறுநூறு", "எழுநூறு", "எண்ணூறு",
                "தொள்ளாயிரம்"]
_TA_HUNDREDS_J = ["", "நூற்று", "இருநூற்று", "முந்நூற்று", "நானூற்று", "ஐநூற்று", "அறுநூற்று", "எழுநூற்று",
                  "எண்ணூற்று", "தொள்ளாயிரத்து"]


def _ta_below_1000(n: int) -> str:
    h, r = divmod(n, 100)
    parts = []
    if h:
        parts.append(_TA_HUNDREDS_J[h] if r else _TA_HUNDREDS[h])
    if r >= 20:
        t, o = divmod(r, 10)
        parts.append(f"{_TA_TENS_J[t]} {_TA_ONES[o]}" if o else _TA_TENS[t])
    elif r:
        parts.append(_TA_ONES[r])
    return " ".join(parts)


def in_words_ta(n: float) -> str:
    """18400 -> 'பதினெட்டு ஆயிரத்து நானூறு'; 150000 -> 'ஒரு லட்சத்து ஐம்பது ஆயிரம்'."""
    n = round(abs(n))
    if n == 0:
        return "பூஜ்யம்"
    crore, n = divmod(n, 10_000_000)
    lakh, n = divmod(n, 100_000)
    thousand, n = divmod(n, 1000)
    parts = []
    # (count, standalone, joining); "one" is ஒரு before a scale word, and plain ஆயிரம் for 1000.
    for count, word, joined in ((crore, "கோடி", "கோடியே"), (lakh, "லட்சம்", "லட்சத்து"),
                                (thousand, "ஆயிரம்", "ஆயிரத்து")):
        if not count:
            continue
        more = any((lakh, thousand, n)) if word == "கோடி" else any((thousand, n)) if word == "லட்சம்" else bool(n)
        scale = joined if more else word
        if count == 1:
            parts.append(scale if word == "ஆயிரம்" else f"ஒரு {scale}")
        else:
            parts.append(f"{in_words_ta(count) if count >= 1000 else _ta_below_1000(count)} {scale}")
    if n:
        parts.append(_ta_below_1000(n))
    return " ".join(parts)


def say_amount(amount: float, lang: str) -> str:
    whole = round(amount)
    if lang == "ta":
        return f"{in_words_ta(whole)} ரூபாய்"
    return "one rupee" if whole == 1 else f"{in_words(whole)} rupees"


def say_date(d: date, today: date, lang: str) -> str:
    if d == today:
        return "இன்று" if lang == "ta" else "today"
    if d == today - timedelta(days=1):
        return "நேற்று" if lang == "ta" else "yesterday"
    if lang == "ta":
        return f"{_TA_MONTHS[d.month - 1]} {d.day}"
    return f"{d.day} {d.strftime('%B')}"


_TA_MONTHS = ["ஜனவரி", "பிப்ரவரி", "மார்ச்", "ஏப்ரல்", "மே", "ஜூன்", "ஜூலை", "ஆகஸ்ட்", "செப்டம்பர்",
              "அக்டோபர்", "நவம்பர்", "டிசம்பர்"]


PERIOD_NAMES = {
    "en": {"today": "today", "yesterday": "yesterday", "week": "this week", "prevWeek": "last week",
           "month": "this month", "lastMonth": "last month", "all": "in total", "custom": "in that period"},
    "ta": {"today": "இன்று", "yesterday": "நேற்று", "week": "இந்த வாரம்", "prevWeek": "போன வாரம்",
           "month": "இந்த மாதம்", "lastMonth": "போன மாதம்", "all": "மொத்தம்", "custom": "அந்தக் காலத்தில்"},
}

T = {
    "en": {
        "ask_amount": "How much was it?",
        "ask_account": "Which account?",
        "ask_category": "Which category?",
        "ask_item": "For {item}: ",
        "options_hint": "Say \"list\" to hear the choices.",
        "confirm_expense": "{amount}, {category}, from {account}, {date}. Shall I save it?",
        "confirm_income": "{amount} received, {category}, into {account}, {date}. Shall I save it?",
        "unusual": "That's {amount}. Is that right?",
        "answer_expense": "You spent {amount} {period}.",
        "answer_expense_cat": "You spent {amount} on {category} {period}.",
        "answer_income": "You received {amount} {period}.",
        "answer_balance": "{account} balance is {amount}.",
        "answer_owed": "You owe {amount} on {account}.",
        "answer_total_balance": "All your accounts together have {amount}.",
        "answer_total_owed": "Across all accounts you owe {amount}.",
        "answer_left": "{period} you received {income} and spent {expense}. {left_part}",
        "left_saved": "You saved {amount}.",
        "left_over": "You spent {amount} more than you received.",
        "answer_top_category": "{period} you spent the most on {category}: {amount}.",
        "answer_largest": "Your biggest expense {period} was {amount} for {category}, on {date}.",
        "answer_lowest_category": "{period} you spent the least on {category}: {amount}.",
        "answer_smallest": "Your smallest expense {period} was {amount} for {category}, on {date}.",
        "entry_desc": "{category} {amount}, {date}",
        "confirm_edit": "Change {old} to {new}. Shall I save?",
        "confirm_delete": "Delete {old}?",
        "not_found_entry": "I couldn't find that entry. Say it with the amount or the day, or open Transactions.",
        "answer_count": "{period} you have {count} entries.",
        "answer_nothing": "There are no expenses {period}.",
        "confirm_many": "{count} entries. {items}. Shall I save them all?",
        "default_account": "{account} (your default account)",
        "no_such_category": "There is no {kind} category called {said}, so I'll use {name}.",
        "no_such_account": "There is no account called {said}, so I'll use your default account.",
        "kind_income": "income",
        "kind_expense": "expense",
        "opening": "Opening {page}.",
        "page_add": "the form",
        "page_history": "transactions",
        "page_home": "home",
        "page_accounts": "accounts",
        "page_settings": "settings",
        "language_set": "Now speaking English.",
        "item_expense": "{amount} for {category} from {account}",
        "item_income": "{amount} {category} into {account}",
        "not_understood": "Sorry, I didn't catch that. Please say it again.",
        "ai_busy": "The assistant is busy right now. Please use the form.",
    },
    "ta": {
        "ask_amount": "எவ்வளவு?",
        "ask_account": "எந்தக் கணக்கு?",
        "ask_category": "எந்த வகை?",
        "ask_item": "{item}: ",
        "options_hint": "விருப்பங்களைக் கேட்க “பட்டியல்” என்று சொல்லுங்கள்.",
        "confirm_expense": "{amount}, {category}, {account} கணக்கிலிருந்து, {date}. சேமிக்கவா?",
        "confirm_income": "{amount} வரவு, {category}, {account} கணக்கில், {date}. சேமிக்கவா?",
        "unusual": "{amount}. சரியா?",
        "answer_expense": "{period} {amount} செலவு.",
        "answer_expense_cat": "{period} {category} செலவு {amount}.",
        "answer_income": "{period} {amount} வரவு.",
        "answer_balance": "{account} இருப்பு {amount}.",
        "answer_owed": "{account} கட்ட வேண்டியது {amount}.",
        "answer_total_balance": "எல்லாக் கணக்குகளிலும் சேர்த்து {amount} உள்ளது.",
        "answer_total_owed": "எல்லாக் கணக்குகளையும் சேர்த்து {amount} கட்ட வேண்டியுள்ளது.",
        "answer_left": "{period} வரவு {income}, செலவு {expense}. {left_part}",
        "left_saved": "மீதம் {amount}.",
        "left_over": "வரவை விட {amount} அதிகம் செலவு.",
        "answer_top_category": "{period} அதிகம் செலவானது: {category}, {amount}.",
        "answer_largest": "{period} பெரிய செலவு: {category}, {amount}, {date}.",
        "answer_lowest_category": "{period} குறைவாகச் செலவானது: {category}, {amount}.",
        "answer_smallest": "{period} சிறிய செலவு: {category}, {amount}, {date}.",
        "entry_desc": "{date} {category} {amount}",
        "confirm_edit": "{old} பதிவை, {new} என மாற்றவா?",
        "confirm_delete": "{old} பதிவை நீக்கவா?",
        "not_found_entry": "அந்தப் பதிவு கிடைக்கவில்லை. தொகை அல்லது நாளுடன் சொல்லுங்கள், அல்லது பதிவுகள் பக்கத்தைத் திறக்கவும்.",
        "answer_count": "{period} {count} பதிவுகள் உள்ளன.",
        "answer_nothing": "{period} எந்தச் செலவும் இல்லை.",
        "confirm_many": "{count} பதிவுகள். {items}. எல்லாவற்றையும் சேமிக்கவா?",
        "default_account": "{account} (இயல்புக் கணக்கு)",
        "no_such_category": "{said} என்ற {kind} வகை இல்லை; {name} என்று சேமிக்கிறேன்.",
        "no_such_account": "{said} என்ற கணக்கு இல்லை; இயல்புக் கணக்கில் சேமிக்கிறேன்.",
        "kind_income": "வரவு",
        "kind_expense": "செலவு",
        "opening": "{page} திறக்கிறேன்.",
        "page_add": "படிவத்தைத்",
        "page_history": "பதிவுகளைத்",
        "page_home": "முகப்பைத்",
        "page_accounts": "கணக்குகளைத்",
        "page_settings": "அமைப்புகளைத்",
        "language_set": "இனி தமிழில் பேசுகிறேன்.",
        "item_expense": "{category} {amount}, {account}",
        "item_income": "{category} {amount} வரவு, {account}",
        "not_understood": "மன்னிக்கவும், புரியவில்லை. மீண்டும் சொல்லுங்கள்.",
        "ai_busy": "உதவியாளர் இப்போது பிஸியாக உள்ளார். படிவத்தைப் பயன்படுத்துங்கள்.",
    },
}


def t(key: str, lang: str, **params) -> str:
    table = T.get(lang, T["en"])
    return table.get(key, T["en"][key]).format(**params)


def name_of(item, lang: str) -> str:
    """Account/category label in the reply language. A system category (one with a
    `key`) is translated (app/i18n.py); anything the user named is spoken as typed."""
    from ..i18n import category_label

    return category_label(item, lang)


def join_options(labels: list[str], lang: str) -> str:
    if not labels:
        return ""
    if len(labels) == 1:
        return labels[0]
    sep = " அல்லது " if lang == "ta" else " or "
    return ", ".join(labels[:-1]) + sep + labels[-1]
