"""Names of the system categories in each app language.

System categories (the 30 the app creates) carry a stable `key` such as
"food_dining" and are shown in the app language: the name comes from here on
the server (spoken replies) and from frontend/src/i18n/<lang>.js on screen
(`categoryNames`). Keep the two lists in step.

Categories a user creates have no key; their `name` is shown exactly as typed,
in every language. Adding a language = adding a block here and a file in the
frontend; the database does not change.

English needs no block: a system category's stored `name` is its English name.
"""

from __future__ import annotations

import re

CATEGORY_NAMES: dict[str, dict[str, str]] = {
    "ta": {
        "food_dining": "உணவு",
        "groceries": "மளிகை",
        "vegetables_fruits": "காய்கறி & பழங்கள்",
        "milk_dairy": "பால்",
        "house_rent": "வீட்டு வாடகை",
        "bills_utilities": "பில் & கட்டணங்கள்",
        "travel": "பயணம்",
        "fuel": "பெட்ரோல்",
        "medical": "மருத்துவம்",
        "education": "கல்வி",
        "shopping": "ஷாப்பிங்",
        "clothes": "உடைகள்",
        "household_items": "வீட்டுப் பொருட்கள்",
        "personal_care": "அழகு & பராமரிப்பு",
        "gift_donation": "அன்பளிப்பு & நன்கொடை",
        "emi_loan_payments": "EMI & கடன் தவணை",
        "interest_paid": "செலுத்திய வட்டி",
        "insurance": "காப்பீடு",
        "taxes": "வரிகள்",
        "entertainment": "பொழுதுபோக்கு",
        "repairs_maintenance": "பழுது & பராமரிப்பு",
        "bank_charges": "வங்கிக் கட்டணம்",
        "other_expenses": "மற்ற செலவுகள்",
        "salary": "சம்பளம்",
        "pension": "ஓய்வூதியம்",
        "interest": "வட்டி",
        "government_benefit": "அரசு உதவித்தொகை",
        "gift_received": "பெற்ற அன்பளிப்பு",
        "refund_cashback": "பணத்திருப்பம் & கேஷ்பேக்",
        "sold_items": "பொருள் விற்பனை",
        "other_income": "மற்ற வருமானம்",
    },
}


def key_for(name: str) -> str:
    """'Food & dining' -> 'food_dining' (the same rule the frontend used for icon files)."""
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def category_label(category, lang: str) -> str:
    """The name to show or speak: the translation for a system category, else the name as typed."""
    key = getattr(category, "key", None)
    if key and lang != "en":
        return CATEGORY_NAMES.get(lang, {}).get(key, category.name)
    return category.name
