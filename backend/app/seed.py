"""The starting point of a book, and the sample data, copied from docs/voxpense-prototype.html.

Every function here works on ONE book: the one its session is pointed at
(db.use_book / deps.book_ctx). Queries and deletes only touch that book.

Dates are relative to *today*, so Home always shows a live-looking fortnight
no matter when the app is started. The pension lands on the 1st of the month.

ensure_baseline() -> when a book is created: a Cash account (the default) and the
                     standard categories. Does nothing if they exist. Never adds entries.
reset_and_seed()  -> the ONLY way sample data gets in: empties the book and loads
                     the sample book into it (POST /api/admin/reset, "Load sample data").
"""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .i18n import key_for
from .models import (
    Account,
    AccountType,
    AiRequest,
    Category,
    EntryKind,
    EntrySource,
    Transaction,
    Transfer,
)

# --- accounts ----------------------------------------------------------------
# key -> row; the key is only used inside this file to link entries to accounts.
ACCOUNTS: dict[str, dict] = {
    "cash": dict(
        name="Cash", type=AccountType.CASH, opening_paise=6200_00, is_default=True,
        keywords=["cash", "in hand", "ரொக்கம்", "கையில", "காசு", "கேஷ்", "பணமாக"],
    ),
    "bank": dict(
        name="Canara Bank", type=AccountType.BANK, opening_paise=22000_00,
        keywords=["bank", "canara", "upi", "gpay", "google pay", "phonepe", "paytm", "வங்கி", "கனரா", "பேங்க்", "ஜிபே"],
    ),
    "card": dict(
        name="HDFC Card", type=AccountType.CREDIT_CARD, opening_paise=-6400_00,
        bill_day=5, due_day=25, autopay=False,
        keywords=["card", "hdfc", "credit", "கார்டு", "கிரெடிட்"],
    ),
}

# --- categories --------------------------------------------------------------
CATEGORIES: dict[str, dict] = {
    # Order matters: a fresh database numbers these 1..30 in this order.
    # The keys are only used inside this file to link the sample entries.
    # --- expenses (1-22) ---
    "food": dict(kind=EntryKind.EXPENSE, name="Food & dining", color="--c2",
                 keywords=["lunch", "dinner", "breakfast", "food", "tea", "coffee", "snack", "snacks", "hotel", "meal",
                           "tiffin", "biryani", "restaurant", "swiggy", "zomato",
                           "சாப்பாடு", "உணவு", "டீ", "காபி", "டிபன்", "ஹோட்டல்"]),
    "groceries": dict(kind=EntryKind.EXPENSE, name="Groceries", color="--c3",
                      keywords=["grocery", "groceries", "rice", "oil", "dal", "provisions", "sugar", "atta",
                                "மளிகை", "அரிசி", "எண்ணெய்", "பருப்பு", "சர்க்கரை"]),
    "veg": dict(kind=EntryKind.EXPENSE, name="Vegetables & fruits", color="--c8",
                keywords=["vegetable", "vegetables", "veggies", "tomato", "onion", "sabzi", "fruit", "fruits", "banana", "apple",
                          "காய்கறி", "தக்காளி", "வெங்காயம்", "பழம்", "பழங்கள்", "வாழைப்பழம்"]),
    "milk": dict(kind=EntryKind.EXPENSE, name="Milk & dairy", color="--c6",
                 keywords=["milk", "curd", "paneer", "ghee", "butter", "பால்", "தயிர்", "நெய்", "பன்னீர்"]),
    "rent": dict(kind=EntryKind.EXPENSE, name="House rent", color="--c1",
                 keywords=["rent", "house rent", "வாடகை"]),
    "bills": dict(kind=EntryKind.EXPENSE, name="Bills & utilities", color="--c4",
                  keywords=["electricity", "current bill", "eb bill", "bill", "recharge", "gas", "cylinder", "wifi",
                            "broadband", "water bill", "phone bill", "dth",
                            "மின்", "கரண்ட்", "கேஸ்", "ரீசார்ஜ்", "கட்டணம்", "பில்", "தண்ணீர் பில்"]),
    "travel": dict(kind=EntryKind.EXPENSE, name="Travel", color="--c1",
                   keywords=["bus", "auto", "train", "taxi", "cab", "uber", "ola", "metro", "ticket", "travel", "rapido",
                             "பஸ்", "ஆட்டோ", "பயணம்", "ரயில்", "டிக்கெட்"]),
    "petrol": dict(kind=EntryKind.EXPENSE, name="Fuel", color="--c7",
                   keywords=["petrol", "diesel", "fuel", "cng", "பெட்ரோல்", "டீசல்", "எரிபொருள்"]),
    "medicine": dict(kind=EntryKind.EXPENSE, name="Medical", color="--c5",
                     keywords=["medicine", "medicines", "tablet", "tablets", "pharmacy", "doctor", "hospital", "clinic",
                               "medical", "scan", "lab test",
                               "மருந்து", "மாத்திரை", "டாக்டர்", "மருத்துவ", "மருத்துவம்", "ஆஸ்பத்திரி"]),
    "education": dict(kind=EntryKind.EXPENSE, name="Education", color="--c2",
                      keywords=["school", "school fees", "fees", "tuition", "college", "books", "notebook", "exam",
                                "கல்வி", "பள்ளி", "ஸ்கூல்", "டியூஷன்", "புத்தகம்", "ஃபீஸ்"]),
    "shopping": dict(kind=EntryKind.EXPENSE, name="Shopping", color="--c3",
                     keywords=["shopping", "amazon", "flipkart", "meesho", "online order", "ஷாப்பிங்", "அமேசான்"]),
    "clothes": dict(kind=EntryKind.EXPENSE, name="Clothes", color="--c8",
                    keywords=["clothes", "dress", "shirt", "saree", "pant", "chappal", "shoes", "footwear",
                              "துணி", "சட்டை", "சேலை", "ஆடை", "செருப்பு"]),
    "household": dict(kind=EntryKind.EXPENSE, name="Household items", color="--c6",
                      keywords=["household", "bucket", "broom", "detergent", "utensils", "mop", "plastic",
                                "வீட்டு சாமான்", "சோப்பு பவுடர்", "பாத்திரம்", "துடைப்பம்"]),
    "personal": dict(kind=EntryKind.EXPENSE, name="Personal care", color="--c4",
                     keywords=["soap", "shampoo", "haircut", "salon", "barber", "parlour", "cosmetics", "toothpaste",
                               "சோப்பு", "ஷாம்பு", "முடி வெட்ட", "சலூன்", "பார்லர்"]),
    "donation": dict(kind=EntryKind.EXPENSE, name="Gift & donation", color="--c7",
                     keywords=["donation", "donated", "donate", "gift given", "gift for", "charity", "temple offering", "hundi", "moi",
                               "நன்கொடை", "உண்டியல்", "மொய்", "பரிசு கொடுத்தேன்"]),
    "emi": dict(kind=EntryKind.EXPENSE, name="EMI & loan payments", color="--c5",
                keywords=["emi", "loan", "loan payment", "instalment", "installment", "chit",
                          "கடன்", "தவணை", "சீட்டு"]),
    # interest on money borrowed; loan interest rows are filed here (app/loans.py)
    "interest_paid": dict(kind=EntryKind.EXPENSE, name="Interest paid", color="--c3",
                          keywords=["interest paid", "paid interest", "loan interest", "வட்டி கட்டினேன்", "வட்டி கட்டியது"]),
    "insurance": dict(kind=EntryKind.EXPENSE, name="Insurance", color="--c1",
                      keywords=["insurance", "lic", "premium", "policy", "காப்பீடு", "இன்சூரன்ஸ்", "பாலிசி"]),
    "taxes": dict(kind=EntryKind.EXPENSE, name="Taxes", color="--c2",
                  keywords=["tax", "taxes", "property tax", "income tax", "gst", "வரி", "சொத்து வரி"]),
    "entertainment": dict(kind=EntryKind.EXPENSE, name="Entertainment", color="--c3",
                          keywords=["movie", "movies", "movie ticket", "movie tickets", "cinema", "theatre", "netflix", "hotstar", "outing", "park", "game",
                                    "படம்", "சினிமா", "தியேட்டர்", "பொழுதுபோக்கு"]),
    "repairs": dict(kind=EntryKind.EXPENSE, name="Repairs & maintenance", color="--c8",
                    keywords=["repair", "repairs", "service", "plumber", "electrician", "mechanic", "maintenance", "painting",
                              "பழுது", "ரிப்பேர்", "சர்வீஸ்", "பிளம்பர்", "எலக்ட்ரீஷியன்"]),
    "bank_charges": dict(kind=EntryKind.EXPENSE, name="Bank charges", color="--c6",
                         keywords=["bank charge", "bank charges", "atm fee", "sms charge", "annual fee", "penalty",
                                   "வங்கி கட்டணம்", "ஏடிஎம் கட்டணம்"]),
    "other": dict(kind=EntryKind.EXPENSE, name="Other expenses", color="--ink-2",
                  keywords=["misc", "other", "மற்றவை", "மற்ற"]),
    # --- income (23-30) ---
    "salary": dict(kind=EntryKind.INCOME, name="Salary", color="--c1",
                   keywords=["salary", "wages", "சம்பளம்", "கூலி"]),
    "pension": dict(kind=EntryKind.INCOME, name="Pension", color="--c3",
                    keywords=["pension", "ஓய்வூதியம்", "பென்ஷன்"]),
    "interest": dict(kind=EntryKind.INCOME, name="Interest", color="--c2",
                     keywords=["interest", "fd interest", "dividend", "வட்டி"]),
    "benefit": dict(kind=EntryKind.INCOME, name="Government benefit", color="--c5",
                    keywords=["government", "govt", "scheme", "benefit", "subsidy", "scholarship", "magalir urimai",
                              "அரசு", "உதவித்தொகை", "திட்டம்", "மகளிர் உரிமை"]),
    "gift": dict(kind=EntryKind.INCOME, name="Gift received", color="--c4",
                 keywords=["gift", "gift received", "got gift", "அன்பளிப்பு", "பரிசு", "பரிசு வந்தது"]),
    "refund": dict(kind=EntryKind.INCOME, name="Refund & cashback", color="--c6",
                   keywords=["refund", "cashback", "cash back", "reimbursement", "ரீஃபண்ட்", "கேஷ்பேக்", "திரும்ப"]),
    "sold": dict(kind=EntryKind.INCOME, name="Sold items", color="--c7",
                 keywords=["sold", "sale", "old paper", "scrap", "விற்றேன்", "விற்பனை", "பழைய பேப்பர்"]),
    "other_income": dict(kind=EntryKind.INCOME, name="Other income", color="--c8",
                         keywords=["other income", "மற்ற வருமானம்"]),
}

# Every category the app creates gets a stable key ("Food & dining" -> "food_dining"):
# the screen and spoken replies show its name in the app language (app/i18n.py).
for _row in CATEGORIES.values():
    _row["key"] = key_for(_row["name"])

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
    """Insert accounts, categories and entries into the session's book, which must be empty."""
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


def ensure_baseline(db: Session) -> bool:
    """Give the session's book the minimum it needs to take an entry: a Cash account
    (marked default) and the standard categories. Entries are never added here.

    Returns True if anything was inserted. Does nothing for a book that has them.
    """
    inserted = False
    if db.scalar(select(Account.id).limit(1)) is None:
        cash = dict(ACCOUNTS["cash"], opening_paise=0, is_default=True)  # a real book starts at ₹0
        db.add(Account(**cash))
        inserted = True
    if db.scalar(select(Category.id).limit(1)) is None:
        db.add_all(Category(sort_order=i, **row) for i, row in enumerate(CATEGORIES.values()))
        inserted = True
    if inserted:
        db.commit()
    return inserted


def clear_book(db: Session) -> None:
    """Delete everything in the session's book (children first, for the foreign keys)."""
    db.execute(delete(Transfer))
    db.execute(delete(Transaction))
    db.execute(delete(AiRequest))
    db.execute(delete(Account))
    db.execute(delete(Category))


def reset_and_seed(db: Session) -> None:
    """Empty the session's book and load the sample book into it."""
    clear_book(db)
    db.commit()
    seed(db)
