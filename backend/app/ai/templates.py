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


def say_range(start: date, end: date, today: date, lang: str) -> str:
    """'on 14 November' / 'from 12 November to 20 November'; Tamil: 'நவம்பர் 14 அன்று' / 'நவம்பர் 12 முதல் நவம்பர் 20 வரை'."""
    if start == end:
        return f"{say_date(start, today, lang)} அன்று" if lang == "ta" else f"on {say_date(start, today, lang)}"
    if lang == "ta":
        return f"{say_date(start, today, lang)} முதல் {say_date(end, today, lang)} வரை"
    return f"from {say_date(start, today, lang)} to {say_date(end, today, lang)}"


_TA_DAYS = ["திங்கள்", "செவ்வாய்", "புதன்", "வியாழன்", "வெள்ளி", "சனி", "ஞாயிறு"]


def say_full_date(d: date, lang: str) -> str:
    """'Sunday, 29 November 2026' / 'ஞாயிறு, நவம்பர் 29'."""
    if lang == "ta":
        return f"{_TA_DAYS[d.weekday()]}, {_TA_MONTHS[d.month - 1]} {d.day}"
    return f"{d.strftime('%A')}, {d.day} {d.strftime('%B')} {d.year}"


_TA_MONTHS = ["ஜனவரி", "பிப்ரவரி", "மார்ச்", "ஏப்ரல்", "மே", "ஜூன்", "ஜூலை", "ஆகஸ்ட்", "செப்டம்பர்",
              "அக்டோபர்", "நவம்பர்", "டிசம்பர்"]


ACCOUNT_TYPE_NAMES = {
    "en": {"CASH": "cash", "BANK": "bank", "DEBIT_CARD": "debit card", "UPI": "UPI", "CREDIT_CARD": "credit card",
           "LOAN": "loan", "INVESTMENT": "investment", "OTHER": "other"},
    "ta": {"CASH": "ரொக்க", "BANK": "வங்கி", "DEBIT_CARD": "டெபிட் கார்டு", "UPI": "யுபிஐ", "CREDIT_CARD": "கிரெடிட் கார்டு",
           "LOAN": "கடன்", "INVESTMENT": "முதலீட்டு", "OTHER": "மற்ற"},
}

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
        "read_only": "You can only view this book, so I can't add or change anything. You can ask me questions about it.",
        "owner_only_account": "Only an owner of this book can add accounts.",
        "not_your_entry": "Someone else added that entry, so you can't change it. An owner of the book can.",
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
        "answer_top_income_category": "{period} most of your income came from {category}: {amount}.",
        "answer_lowest_income_category": "{period} your smallest income was from {category}: {amount}.",
        "answer_largest_income": "Your biggest income {period} was {amount} from {category}, on {date}.",
        "answer_smallest_income": "Your smallest income {period} was {amount} from {category}, on {date}.",
        "answer_no_income": "There is no income {period}.",
        "chat_greeting": "Hello! Tell me what you spent or received, or ask me a question.",
        "chat_how_are_you": "I'm fine, thank you! What shall we write down today?",
        "chat_thanks": "You're welcome!",
        "chat_who_are_you": "I'm Vox, your money notebook. I write down what you spend and receive, and answer questions about it.",
        "chat_help": "You can say things like: lunch two hundred from cash; got salary in the bank; how much did I spend this month; what is my cash balance.",
        "chat_bye": "Bye! Take care.",
        "chat_praise": "Thank you! Happy to help.",
        "chat_sorry": "No problem. Please say it again.",
        "chat_date": "Today is {date}.",
        "chat_card_waiting": "Shall I save the entry? Say yes or no.",
        "chat_card_open": "Let's finish the entry.",
        "ask_account_name": "What should I call the new account?",
        "confirm_new_account": "New {type} account, {name}, starting balance {amount}. Shall I add it?",
        "confirm_new_account_owed": "New {type} account, {name}, amount owed {amount}. Shall I add it?",
        "account_exists": "You already have an account called {name}. Please say another name.",
        "answer_entry_last": "Your last entry: {desc}.",
        "answer_entry_one": "I found one entry: {desc}.",
        "answer_entries_many": "{count} entries {period}, {amount} in all: {items}.",
        "entries_more": "and {count} more",
        "answer_no_entries": "I found no entries {period}.",
        "entry_hint": "To change it, say: change it to, and the new amount. To remove it, say: delete it.",
        "entry_row": "{category} {amount}, {account}, {date}",
        "entry_row_income": "{category} {amount} received, {account}, {date}",
        "not_enough_balance": "{account} has only {balance}, so an expense of {amount} would take it below zero.",
        "more_than_due": "Only {balance} is due on {account}, so {amount} would be more than you owe.",
        "balance_not_changed": "So I didn't change it.",
        "balance_only_account": "Set how much money it has in Accounts, or add another account, and say it again.",
        "not_understood": "Sorry, I didn't catch that. Please say it again.",
        "ai_busy": "The assistant is busy right now. Please use the form.",
    },
    "ta": {
        "ask_amount": "எவ்வளவு?",
        "ask_account": "எந்தக் கணக்கு?",
        "ask_category": "எந்த வகை?",
        "ask_item": "{item}: ",
        "options_hint": "விருப்பங்களைக் கேட்க “பட்டியல்” என்று சொல்லுங்கள்.",
        "confirm_expense": "{amount}, {category}, {account} கணக்கிலிருந்து, {date}. சரியா?",
        "confirm_income": "{amount} வரவு, {category}, {account} கணக்கில், {date}. சரியா?",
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
        "read_only": "இந்தப் புத்தகத்தை நீங்கள் பார்க்க மட்டுமே முடியும்; சேர்க்கவோ மாற்றவோ முடியாது. கேள்விகள் கேட்கலாம்.",
        "owner_only_account": "இந்தப் புத்தகத்தின் உரிமையாளர் மட்டுமே கணக்குகளைச் சேர்க்க முடியும்.",
        "not_your_entry": "அந்தப் பதிவை வேறொருவர் சேர்த்தார்; அதை நீங்கள் மாற்ற முடியாது. புத்தகத்தின் உரிமையாளர் மாற்றலாம்.",
        "answer_count": "{period} {count} பதிவுகள் உள்ளன.",
        "answer_nothing": "{period} எந்தச் செலவும் இல்லை.",
        "confirm_many": "{count} பதிவுகள். {items}. எல்லாம் சரியா?",
        "default_account": "{account} (இயல்புக் கணக்கு)",
        "no_such_category": "{said} என்ற {kind} வகை இல்லை; {name} என்று போடுகிறேன்.",
        "no_such_account": "{said} என்ற கணக்கு இல்லை; இயல்புக் கணக்கில் போடுகிறேன்.",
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
        "answer_top_income_category": "{period} அதிக வருமானம்: {category}, {amount}.",
        "answer_lowest_income_category": "{period} குறைந்த வருமானம்: {category}, {amount}.",
        "answer_largest_income": "{period} பெரிய வரவு: {category}, {amount}, {date}.",
        "answer_smallest_income": "{period} சிறிய வரவு: {category}, {amount}, {date}.",
        "answer_no_income": "{period} எந்த வரவும் இல்லை.",
        "chat_greeting": "வணக்கம்! என்ன செலவு, என்ன வரவு என்று சொல்லுங்க, அல்லது ஒரு கேள்வி கேளுங்க.",
        "chat_how_are_you": "நான் நல்லா இருக்கேன், நன்றி! இன்னைக்கு என்ன கணக்கு எழுதணும்?",
        "chat_thanks": "மகிழ்ச்சி!",
        "chat_who_are_you": "நான் வாக்ஸ், உங்க கணக்குப் புத்தகம். செலவு, வரவு எழுதி வைப்பேன்; கேட்டா கணக்கு சொல்வேன்.",
        "chat_help": "இப்படிச் சொல்லுங்க: சாப்பாடு இருநூறு ரூபாய் கையில; சம்பளம் வந்தது; இந்த மாசம் எவ்வளவு செலவு; கையில எவ்வளவு இருக்கு.",
        "chat_bye": "சரி, போயிட்டு வாங்க!",
        "chat_praise": "நன்றி! உதவியதில் மகிழ்ச்சி.",
        "chat_sorry": "பரவாயில்லை. மறுபடி சொல்லுங்க.",
        "chat_date": "இன்று {date}.",
        "chat_card_waiting": "இந்தப் பதிவு சரியா? சரி அல்லது வேண்டாம் சொல்லுங்க.",
        "chat_card_open": "பதிவை முடிப்போம்.",
        "ask_account_name": "புதுக் கணக்குக்கு என்ன பெயர்?",
        "confirm_new_account": "புது {type} கணக்கு, {name}, தொடக்க இருப்பு {amount}. சரியா?",
        "confirm_new_account_owed": "புது {type} கணக்கு, {name}, கட்ட வேண்டியது {amount}. சரியா?",
        "account_exists": "{name} என்ற கணக்கு ஏற்கனவே இருக்கு. வேறு பெயர் சொல்லுங்க.",
        "answer_entry_last": "கடைசிப் பதிவு: {desc}.",
        "answer_entry_one": "ஒரு பதிவு கிடைத்தது: {desc}.",
        "answer_entries_many": "{period} {count} பதிவுகள், மொத்தம் {amount}: {items}.",
        "entries_more": "இன்னும் {count}",
        "answer_no_entries": "{period} எந்தப் பதிவும் இல்லை.",
        "entry_hint": "மாற்ற, “அதை முன்னூறு ஆக மாத்து” என்று சொல்லுங்க. நீக்க, “அதை நீக்கு” என்று சொல்லுங்க.",
        "entry_row": "{category} {amount}, {account}, {date}",
        "entry_row_income": "{category} {amount} வரவு, {account}, {date}",
        "not_enough_balance": "{account} கணக்கில் {balance} மட்டுமே உள்ளது; {amount} செலவு போட்டால் இருப்பு பூஜ்யத்துக்குக் கீழே போகும்.",
        "more_than_due": "{account} கணக்கில் கட்ட வேண்டியது {balance} மட்டுமே; {amount} அதை விட அதிகம்.",
        "balance_not_changed": "அதனால் மாற்றவில்லை.",
        "balance_only_account": "கணக்குகள் பக்கத்தில் அதில் எவ்வளவு பணம் உள்ளது என்று அமைக்கவும், அல்லது வேறு கணக்கைச் சேர்த்து, மீண்டும் சொல்லுங்கள்.",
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
