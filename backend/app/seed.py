"""Sample data for one default book, copied from docs/voxpense-prototype.html.

Dates are relative to *today*, so Home always shows a live-looking fortnight
no matter when the judges run `docker compose up`. The pension lands on the
1st of the current month.

seed_if_empty()  -> loads everything when the accounts table is empty.
reset_and_seed() -> wipes all four tables and loads everything again
                    (Settings › "Reset sample data").
"""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .models import (
    Account,
    AccountType,
    AiRequest,
    Category,
    EntryKind,
    EntrySource,
    Transaction,
)

# --- accounts ----------------------------------------------------------------
# key -> row; the key is only used inside this file to link entries to accounts.
ACCOUNTS: dict[str, dict] = {
    "cash": dict(
        name_en="Cash", name_ta="ரொக்கம்", type=AccountType.CASH, opening_paise=6200_00, is_default=True,
        keywords=["cash", "in hand", "ரொக்கம்", "கையில", "காசு", "கேஷ்", "பணமாக"],
    ),
    "bank": dict(
        name_en="Canara Bank", name_ta="கனரா வங்கி", type=AccountType.BANK, opening_paise=22000_00,
        keywords=["bank", "canara", "upi", "gpay", "google pay", "phonepe", "paytm", "வங்கி", "கனரா", "பேங்க்", "ஜிபே"],
    ),
    "card": dict(
        name_en="HDFC Card", name_ta="HDFC கார்டு", type=AccountType.CREDIT_CARD, opening_paise=-6400_00,
        bill_day=5, due_day=25, autopay=False,
        keywords=["card", "hdfc", "credit", "கார்டு", "கிரெடிட்"],
    ),
}

# --- categories --------------------------------------------------------------
CATEGORIES: dict[str, dict] = {
    "food": dict(kind=EntryKind.EXPENSE, name_en="Food", name_ta="உணவு", color="--c2",
                 keywords=["lunch", "dinner", "breakfast", "food", "tea", "coffee", "snack", "snacks", "hotel", "meal",
                           "tiffin", "biryani", "சாப்பாடு", "உணவு", "டீ", "காபி", "டிபன்"]),
    "groceries": dict(kind=EntryKind.EXPENSE, name_en="Groceries", name_ta="மளிகை", color="--c3",
                      keywords=["grocery", "groceries", "rice", "oil", "dal", "provisions", "மளிகை", "அரிசி", "எண்ணெய்"]),
    "veg": dict(kind=EntryKind.EXPENSE, name_en="Vegetables", name_ta="காய்கறி", color="--c8",
                keywords=["vegetable", "vegetables", "veggies", "tomato", "onion", "sabzi", "காய்கறி", "தக்காளி", "வெங்காயம்"]),
    "milk": dict(kind=EntryKind.EXPENSE, name_en="Milk", name_ta="பால்", color="--c6",
                 keywords=["milk", "curd", "பால்", "தயிர்"]),
    "travel": dict(kind=EntryKind.EXPENSE, name_en="Travel", name_ta="பயணம்", color="--c1",
                   keywords=["bus", "auto", "train", "taxi", "cab", "uber", "ola", "metro", "ticket", "travel",
                             "பஸ்", "ஆட்டோ", "பயணம்", "ரயில்", "டிக்கெட்"]),
    "petrol": dict(kind=EntryKind.EXPENSE, name_en="Petrol", name_ta="பெட்ரோல்", color="--c7",
                   keywords=["petrol", "diesel", "fuel", "பெட்ரோல்", "டீசல்"]),
    "medicine": dict(kind=EntryKind.EXPENSE, name_en="Medicine", name_ta="மருந்து", color="--c5",
                     keywords=["medicine", "medicines", "tablet", "tablets", "pharmacy", "doctor", "hospital", "clinic",
                               "மருந்து", "மாத்திரை", "டாக்டர்", "மருத்துவ"]),
    "bills": dict(kind=EntryKind.EXPENSE, name_en="Bills", name_ta="கட்டணங்கள்", color="--c4",
                  keywords=["electricity", "current bill", "eb bill", "bill", "recharge", "gas", "cylinder", "wifi",
                            "மின்", "கரண்ட்", "கேஸ்", "ரீசார்ஜ்", "கட்டணம்", "பில்"]),
    "other": dict(kind=EntryKind.EXPENSE, name_en="Other", name_ta="மற்றவை", color="--ink-2",
                  keywords=["misc", "மற்றவை"]),
    "pension": dict(kind=EntryKind.INCOME, name_en="Pension", name_ta="ஓய்வூதியம்", color="--c3",
                    keywords=["pension", "ஓய்வூதியம்", "பென்ஷன்"]),
    "salary": dict(kind=EntryKind.INCOME, name_en="Salary", name_ta="சம்பளம்", color="--c1",
                   keywords=["salary", "சம்பளம்"]),
    "gift": dict(kind=EntryKind.INCOME, name_en="Gift & other", name_ta="அன்பளிப்பு", color="--c4",
                 keywords=["gift", "அன்பளிப்பு", "பரிசு"]),
}

# --- entries -----------------------------------------------------------------
# (days ago, category key, rupees, account key, note, source)
EXPENSES: list[tuple[int, str, int, str, str, EntrySource]] = [
    (0, "milk", 30, "cash", "Morning milk", EntrySource.AI_SPEECH), (0, "food", 20, "cash", "Tea", EntrySource.AI_SPEECH),
    (1, "food", 180, "card", "Dinner at hotel", EntrySource.AI_SPEECH), (1, "milk", 30, "cash", "", EntrySource.FORM),
    (1, "travel", 40, "cash", "Auto to temple", EntrySource.AI_SPEECH),
    (2, "groceries", 1240, "bank", "Monthly provisions", EntrySource.FORM), (2, "milk", 30, "cash", "", EntrySource.FORM),
    (3, "medicine", 380, "cash", "BP tablets", EntrySource.AI_SPEECH), (3, "milk", 30, "cash", "", EntrySource.FORM),
    (4, "petrol", 500, "card", "", EntrySource.AI_SPEECH), (4, "milk", 30, "cash", "", EntrySource.FORM),
    (4, "veg", 210, "cash", "Market", EntrySource.AI_SPEECH),
    (5, "bills", 1860, "bank", "Electricity bill", EntrySource.FORM), (5, "milk", 30, "cash", "", EntrySource.FORM),
    (6, "food", 240, "cash", "Lunch", EntrySource.AI_SPEECH), (6, "milk", 30, "cash", "", EntrySource.FORM),
    (6, "travel", 60, "cash", "Bus", EntrySource.AI_TEXT),
    (7, "groceries", 860, "bank", "", EntrySource.FORM), (7, "milk", 30, "cash", "", EntrySource.FORM),
    (8, "veg", 175, "cash", "", EntrySource.AI_SPEECH), (8, "milk", 30, "cash", "", EntrySource.FORM),
    (9, "food", 320, "card", "Family dinner", EntrySource.AI_SPEECH), (9, "milk", 30, "cash", "", EntrySource.FORM),
    (10, "medicine", 120, "cash", "", EntrySource.AI_SPEECH), (10, "milk", 30, "cash", "", EntrySource.FORM),
    (10, "travel", 30, "cash", "", EntrySource.AI_SPEECH),
    (11, "petrol", 600, "card", "", EntrySource.FORM), (11, "milk", 30, "cash", "", EntrySource.FORM),
    (12, "veg", 140, "cash", "", EntrySource.AI_SPEECH), (12, "milk", 30, "cash", "", EntrySource.FORM),
    (12, "food", 90, "cash", "Snacks", EntrySource.AI_TEXT),
    (13, "groceries", 2100, "bank", "Rice and oil", EntrySource.FORM), (13, "milk", 30, "cash", "", EntrySource.FORM),
]


def seed(db: Session, today: date | None = None) -> None:
    """Insert accounts, categories and entries. Assumes the tables are empty."""
    today = today or date.today()

    accounts = {key: Account(**row) for key, row in ACCOUNTS.items()}
    categories = {key: Category(sort_order=i, **row) for i, (key, row) in enumerate(CATEGORIES.items())}
    db.add_all(accounts.values())
    db.add_all(categories.values())
    db.flush()  # assigns ids so the entries below can reference them

    for days_ago, cat_key, rupees, acc_key, note, source in EXPENSES:
        db.add(
            Transaction(
                type=EntryKind.EXPENSE,
                amount_paise=rupees * 100,
                account_id=accounts[acc_key].id,
                category_id=categories[cat_key].id,
                date=today - timedelta(days=days_ago),
                note=note,
                source=source,
            )
        )

    db.add(
        Transaction(
            type=EntryKind.INCOME,
            amount_paise=25000_00,
            account_id=accounts["bank"].id,
            category_id=categories["pension"].id,
            date=today.replace(day=1),
            note="Monthly pension",
            source=EntrySource.FORM,
        )
    )
    db.commit()


def seed_if_empty(db: Session) -> bool:
    """Seed only when there are no accounts yet. Returns True if it seeded."""
    has_accounts = db.scalar(select(Account.id).limit(1)) is not None
    if has_accounts:
        return False
    seed(db)
    return True


def reset_and_seed(db: Session) -> None:
    """Delete everything (children first, for the foreign keys) and seed again."""
    db.execute(delete(Transaction))
    db.execute(delete(AiRequest))
    db.execute(delete(Account))
    db.execute(delete(Category))
    db.commit()
    seed(db)
