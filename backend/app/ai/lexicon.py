"""Word lists for the rule-based parser (English and Tamil). OWNER: Muthu.

The database keywords of each account and category (seed.py) are always used too;
these lists add the everyday words people say for them, so the parser understands
"parotta 60" or "மாத்திரைக்கு 150" without the AI. Keys are the stable category
`key`s (app/i18n.py) and account types.

Tamil words are matched by their start, so one entry covers the case endings:
"மருந்து" also matches மருந்துக்கு, மருந்துல. Keep Tamil words in their plain form.
"""

from __future__ import annotations

# --- category words (added to each system category's own keywords) ---------------
CATEGORY_WORDS: dict[str, list[str]] = {
    "food_dining": [
        "lunch", "dinner", "breakfast", "food", "tea", "coffee", "snack", "snacks", "hotel", "meal", "meals", "tiffin",
        "biryani", "restaurant", "swiggy", "zomato", "parotta", "parota", "dosa", "idli", "idly", "vada", "pongal",
        "juice", "ice cream", "icecream", "pizza", "burger", "bakery", "cake", "sweets", "chicken", "mutton", "fish fry",
        "shawarma", "chai", "canteen", "mess", "eating out", "fried rice", "noodles", "puffs", "samosa", "bajji",
        "bonda", "lassi", "cool drink", "soft drink", "tender coconut", "food delivery", "takeaway", "parcel food",
        "சாப்பாடு", "சாப்பிட", "உணவு", "டீ", "காபி", "காப்பி", "டிபன்", "ஹோட்டல்", "லஞ்ச்", "டின்னர்", "பிரேக்ஃபாஸ்ட்",
        "பரோட்டா", "தோசை", "இட்லி", "வடை", "பொங்கல்", "பிரியாணி", "ஜூஸ்", "ஐஸ்கிரீம்", "சிக்கன்", "மட்டன்",
        "ஸ்வீட்", "கேக்", "பேக்கரி", "மதிய சாப்பாடு", "இரவு சாப்பாடு", "காலை சாப்பாடு", "டிஃபன்", "ஸ்னாக்ஸ்", "பஜ்ஜி",
        "சமோசா", "கூல்டிரிங்க்ஸ்", "இளநீர்", "ஸ்விக்கி", "சொமாட்டோ", "சோமாட்டோ", "புரோட்டா",
    ],
    "groceries": [
        "grocery", "groceries", "rice", "oil", "dal", "provisions", "sugar", "atta", "supermarket", "super market",
        "departmental store", "kirana", "wheat", "flour", "salt", "masala", "spices", "tea powder", "coffee powder",
        "biscuit", "biscuits", "bread", "eggs", "egg", "ration", "toor dal", "ragi", "rava", "maida", "jaggery",
        "big basket", "bigbasket", "blinkit", "zepto", "dmart", "d mart", "reliance fresh", "more store",
        "மளிகை", "அரிசி", "எண்ணெய்", "எண்ணை", "பருப்பு", "சர்க்கரை", "சக்கரை", "கோதுமை", "மாவு", "உப்பு", "மசாலா",
        "ரேஷன்", "முட்டை", "பிஸ்கட்", "பிரட்", "ரவை", "மைதா", "வெல்லம்", "புளி", "மிளகாய்", "சூப்பர் மார்க்கெட்",
        "கடை சாமான்", "சாமான்", "ஆட்டா", "கிரோசரி",
    ],
    "vegetables_fruits": [
        "vegetable", "vegetables", "veggies", "tomato", "tomatoes", "onion", "onions", "sabzi", "fruit", "fruits",
        "banana", "bananas", "apple", "apples", "potato", "potatoes", "mango", "mangoes", "grapes", "orange", "oranges",
        "papaya", "watermelon", "greens", "keerai", "coconut", "lemon", "carrot", "beans", "brinjal", "drumstick",
        "cabbage", "cauliflower", "guava", "pomegranate", "chillies", "ginger", "garlic", "coriander", "pineapple",
        "காய்கறி", "காய்", "தக்காளி", "வெங்காயம்", "பழம்", "பழங்கள்", "வாழைப்பழம்", "உருளை", "மாம்பழம்", "திராட்சை",
        "ஆரஞ்சு", "கீரை", "தேங்காய்", "எலுமிச்சை", "கேரட்", "பீன்ஸ்", "கத்தரி", "முருங்கை", "கொய்யா", "இஞ்சி",
        "பூண்டு", "கொத்தமல்லி", "வெஜிடபிள்", "ஆப்பிள்", "மாதுளை", "பப்பாளி", "தர்பூசணி",
    ],
    "milk_dairy": [
        "milk", "milkman", "milk man", "milk bill", "curd", "paneer", "ghee", "butter", "cheese", "buttermilk", "aavin", "milk packet", "yogurt", "dairy",
        "பால்", "பால்காரர்", "பால்காரருக்கு", "தயிர்", "நெய்", "பன்னீர்", "வெண்ணெய்", "மோர்", "ஆவின்", "பால் பாக்கெட்",
    ],
    "house_rent": [
        "rent", "house rent", "room rent", "rent advance", "advance for the house", "lease", "pg rent", "hostel rent",
        "வாடகை", "வீட்டு வாடகை", "ரூம் வாடகை", "அட்வான்ஸ்", "ரெண்ட்",
    ],
    "bills_utilities": [
        "electricity", "current bill", "eb bill", "eb", "recharge", "gas", "cylinder", "wifi", "wi fi", "broadband",
        "water bill", "phone bill", "dth", "mobile recharge", "internet", "power bill", "light bill", "postpaid",
        "jio", "airtel", "vodafone", "bsnl", "tata sky", "cable tv", "cable", "water can", "drinking water",
        "maintenance charge", "society maintenance", "lpg", "indane", "bharat gas", "electric bill",
        "மின்", "கரண்ட்", "கேஸ்", "ரீசார்ஜ்", "கட்டணம்", "பில்", "தண்ணீர் பில்", "தண்ணி", "தண்ணீர்", "சிலிண்டர்",
        "இன்டர்நெட்", "வைஃபை", "வைபை", "போன் பில்", "கேபிள்", "டிடிஎச்", "மின்சாரம்", "ஈபி", "கரண்ட் பில்", "ஜியோ",
        "ஏர்டெல்", "தண்ணி கேன்",
    ],
    "travel": [
        "bus", "auto", "train", "taxi", "cab", "uber", "ola", "metro", "ticket", "tickets", "travel", "rapido",
        "fare", "metro card", "bus card", "travel card", "bus fare", "auto fare", "share auto", "flight", "toll", "parking", "bus pass", "train ticket",
        "bus ticket", "rickshaw", "trip", "journey", "railway", "redbus", "tour", "bike taxi",
        "பஸ்", "ஆட்டோ", "பயணம்", "ரயில்", "டிக்கெட்", "டாக்ஸி", "கேப்", "மெட்ரோ", "டோல்", "பார்க்கிங்", "பஸ் பாஸ்",
        "ட்ரெயின்", "டிரெயின்", "பேருந்து", "ஊபர்", "ஓலா", "ரேபிடோ", "பிளைட்", "விமான", "சவாரி", "பஸ்ஸு",
    ],
    "fuel": [
        "petrol", "diesel", "fuel", "cng", "full tank", "fill the tank", "filled the tank", "bunk", "petrol bunk",
        "gas station", "ev charging", "charging",
        "பெட்ரோல்", "டீசல்", "எரிபொருள்", "பங்க்", "பெட்ரோல் பங்க்", "ஃபுல் டேங்க்", "டேங்க்",
    ],
    "medical": [
        "medicine", "medicines", "tablet", "tablets", "pharmacy", "doctor", "hospital", "clinic", "medical", "scan",
        "lab test", "blood test", "test", "checkup", "check up", "x ray", "xray", "dental", "dentist", "eye drops",
        "spectacles", "glasses", "surgery", "operation", "injection", "ointment", "syrup", "physiotherapy", "apollo",
        "medplus", "consultation", "health checkup", "test strips", "sugar test", "bp tablet", "nursing", "ambulance",
        "மருந்து", "மாத்திரை", "டாக்டர்", "மருத்துவ", "மருத்துவம்", "ஆஸ்பத்திரி", "மருத்துவமனை", "ஹாஸ்பிட்டல்",
        "கிளினிக்", "ஸ்கேன்", "ஆப்பரேஷன்", "ஆப்ரேஷன்", "ஆபரேசன்", "ஆப்பரேசன்", "டெஸ்ட்", "ரத்த பரிசோதனை", "பரிசோதனை", "ஊசி", "கண்ணாடி", "பல் டாக்டர்", "சிகிச்சை",
        "ஆபரேஷன்", "மெடிக்கல்", "மருந்துக்கடை", "டானிக்", "சிரப்",
    ],
    "education": [
        "school", "school fees", "fees", "tuition", "college", "books", "notebook", "notebooks", "exam", "exam fee",
        "course", "class", "classes", "coaching", "stationery", "uniform", "school bus", "van fees", "admission",
        "pen", "pencil", "textbook", "library", "hostel fees", "online course", "spoken english",
        "கல்வி", "பள்ளி", "ஸ்கூல்", "டியூஷன்", "புத்தகம்", "ஃபீஸ்", "பீஸ்", "கட்டணம் பள்ளி", "காலேஜ்", "கல்லூரி",
        "நோட்டு", "நோட்டுப் புத்தகம்", "தேர்வு", "பரீட்சை", "யூனிஃபார்ம்", "சீருடை", "கோர்ஸ்", "கிளாஸ்", "ஸ்டேஷனரி",
        "பேனா", "பென்சில்", "அட்மிஷன்", "ட்யூஷன்",
    ],
    "shopping": [
        "shopping", "amazon", "flipkart", "meesho", "online order", "online shopping", "mall", "myntra", "ajio",
        "phone", "mobile phone", "new phone", "headphones", "earphones", "watch", "gadget", "bag", "handbag",
        "perfume", "toys", "toy", "toy shop", "gift item", "jewellery", "jewelry", "gold", "laptop", "charger", "power bank",
        "ஷாப்பிங்", "அமேசான்", "ஃப்ளிப்கார்ட்", "பிளிப்கார்ட்", "ஆன்லைன்", "மால்", "போன் வாங்க", "மொபைல்", "செல்போன்",
        "வாட்ச்", "பொம்மை", "விளையாட்டு சாமான்", "விளையாட்டுச் சாமான்", "நகை", "தங்கம்", "கடிகாரம்", "ஹெட்போன்", "சார்ஜர்",
    ],
    "clothes": [
        "clothes", "dress", "dresses", "shirt", "shirts", "saree", "sarees", "sari", "pant", "pants", "chappal",
        "chappals", "shoes", "footwear", "jeans", "t shirt", "tshirt", "kurta", "churidar", "churidars", "nightie",
        "veshti", "dhoti", "towel", "towels", "innerwear", "socks", "sandals", "slippers", "tailor", "stitching",
        "blouse", "uniform cloth", "textile", "textiles", "pattu", "pavadai", "lungi", "frock", "jacket", "sweater",
        "துணி", "சட்டை", "சேலை", "ஆடை", "செருப்பு", "புடவை", "வேட்டி", "லுங்கி", "ஜீன்ஸ்", "பேண்ட்", "சுடிதார்",
        "ஷூ", "டவல்", "துண்டு", "தையல்", "டெய்லர்", "ஜவுளி", "நைட்டி", "பாவாடை", "ரவிக்கை", "பிளவுஸ்", "டிரஸ்",
        "டிரெஸ்", "உடை", "பட்டு", "கைலி",
    ],
    "household_items": [
        "household", "bucket", "broom", "detergent", "utensils", "mop", "plastic", "vessel", "vessels", "steel",
        "pressure cooker", "cooker", "mixie", "mixer", "grinder", "fan", "ceiling fan", "bulb", "tube light",
        "furniture", "chair", "table", "bedsheet", "bed sheet", "pillow", "mat", "curtain", "phenyl", "cleaning",
        "dishwash", "vim", "surf", "washing powder", "mosquito", "kitchen", "tiffin box", "water bottle", "iron box",
        "வீட்டு சாமான்", "சோப்பு பவுடர்", "பாத்திரம்", "பாத்திரங்கள்", "துடைப்பம்", "வாளி", "குக்கர்", "மிக்ஸி",
        "கிரைண்டர்", "ஃபேன்", "பேன்", "பல்பு", "நாற்காலி", "மேஜை", "பெட்ஷீட்", "தலையணை", "பாய்", "திரைச்சீலை",
        "பினாயில்", "சர்ஃப்", "வாஷிங் பவுடர்", "கொசு", "சமையலறை", "சாமான்கள்", "விளக்கமாறு", "பிளாஸ்டிக்",
    ],
    "personal_care": [
        "soap", "shampoo", "haircut", "hair cut", "salon", "barber", "parlour", "parlor", "cosmetics", "toothpaste",
        "toothbrush", "face cream", "cream", "powder", "hair oil", "coconut oil for hair", "facial", "shaving",
        "razor", "lotion", "deodorant", "beauty", "spa", "waxing", "makeup", "sanitary", "pads", "comb",
        "சோப்பு", "ஷாம்பு", "முடி வெட்ட", "முடிவெட்ட", "சலூன்", "பார்லர்", "பேஸ்ட்", "பற்பசை", "பிரஷ்", "க்ரீம்",
        "கிரீம்", "பவுடர்", "தலைமுடி", "ஹேர் ஆயில்", "ஷேவிங்", "பியூட்டி", "மேக்கப்", "நாப்கின்", "சீப்பு",
    ],
    "gift_donation": [
        "donation", "donated", "donate", "gift given", "gift for", "charity", "temple offering", "hundi", "moi",
        "temple", "church", "mosque", "offering", "poor", "beggar", "birthday gift", "wedding gift", "marriage gift",
        "gave a gift", "bought a gift", "present for", "archanai", "prasadam", "tip", "festival gift",
        "நன்கொடை", "உண்டியல்", "மொய்", "பரிசு கொடுத்தேன்", "கோயில்", "கோவில்", "அர்ச்சனை", "காணிக்கை", "தானம்",
        "சர்ச்", "பள்ளிவாசல்", "பிச்சை", "தர்மம்", "கிஃப்ட்", "அன்பளிப்பு கொடுத்தேன்", "பரிசு வாங்கினேன்",
    ],
    "emi_loan_payments": [
        "emi", "loan", "loan payment", "instalment", "installment", "chit", "chit fund", "due", "repaid", "returned",
        "borrowed", "paid back", "home loan", "car loan", "bike loan", "gold loan", "personal loan", "credit card bill",
        "card bill", "kandu vatti", "loan interest", "self help group", "magalir kuzhu",
        "கடன்", "தவணை", "சீட்டு", "இஎம்ஐ", "ஈஎம்ஐ", "லோன்", "கடனை", "திருப்பிக் கொடுத்தேன்", "திருப்பி கொடுத்தேன்",
        "நகைக்கடன்", "நகை கடன்", "கார்டு பில்", "மகளிர் குழு", "சுய உதவிக் குழு",
    ],
    "insurance": [
        "insurance", "lic", "premium", "policy", "health insurance", "life insurance", "car insurance",
        "bike insurance", "term insurance", "mediclaim", "star health",
        "காப்பீடு", "இன்சூரன்ஸ்", "பாலிசி", "பிரீமியம்", "எல்ஐசி", "ப்ரீமியம்",
    ],
    "taxes": [
        "tax", "taxes", "property tax", "income tax", "gst", "road tax", "water tax", "house tax", "professional tax",
        "tds", "advance tax", "fine", "challan", "traffic fine",
        "வரி", "சொத்து வரி", "நிலவரி", "நில வரி", "வீட்டுவரி", "தொழில் வரி", "வருமான வரி", "வீட்டு வரி", "தண்ணீர் வரி", "டாக்ஸ்", "அபராதம்",
    ],
    "entertainment": [
        "movie", "movies", "movie ticket", "movie tickets", "cinema ticket", "film", "cinema", "theatre", "theater", "netflix", "hotstar",
        "outing", "park", "game", "games", "prime video", "amazon prime", "spotify", "youtube premium", "concert",
        "match tickets", "cricket match", "amusement park", "zoo", "beach", "picnic", "subscription", "ott",
        "bowling", "circus", "exhibition", "fair",
        "படம்", "சினிமா", "சினிமா டிக்கெட்", "பட டிக்கெட்", "சினிமாவுக்கு", "தியேட்டர்", "பொழுதுபோக்கு", "மூவி", "பார்க்", "பீச்", "சுற்றுலா", "நெட்ஃபிக்ஸ்",
        "ஹாட்ஸ்டார்", "கேம்", "விளையாட்டு", "மேட்ச்", "பொருட்காட்சி", "திருவிழா",
    ],
    "repairs_maintenance": [
        "repair", "repairs", "service", "plumber", "electrician", "mechanic", "maintenance", "painting", "fixed",
        "fixing", "puncture", "bike service", "car service", "ac service", "carpenter", "mason", "leak", "leaking",
        "spare", "spare parts", "tyre", "tire", "battery", "servicing", "wash", "water wash", "whitewash",
        "பழுது", "ரிப்பேர்", "சர்வீஸ்", "பிளம்பர்", "எலக்ட்ரீஷியன்", "மெக்கானிக்", "பஞ்சர்", "தச்சர்", "பெயிண்ட்",
        "பெயிண்டிங்", "டயர்", "பேட்டரி", "சரி செய்ய", "சரிசெய்ய", "வாட்டர் வாஷ்",
    ],
    "bank_charges": [
        "bank charge", "bank charges", "cheque book", "check book", "chequebook", "atm fee", "atm charge", "atm withdrawal fee", "sms charge", "annual fee",
        "penalty", "late fee", "late payment", "late payment charge", "processing fee", "minimum balance",
        "service charge", "convenience fee", "transaction fee", "cheque bounce",
        "வங்கி கட்டணம்", "ஏடிஎம் கட்டணம்", "செக் புக்", "செக்புக்", "அபராதக் கட்டணம்", "சர்வீஸ் சார்ஜ்", "பேங்க் சார்ஜ்", "லேட் ஃபீ",
    ],
    "other_expenses": [
        "misc", "miscellaneous", "pocket money", "maid", "servant", "watchman", "driver salary", "other", "others", "courier", "xerox", "photocopy", "lost", "stamp", "post",
        "printout", "print", "laundry", "ironing", "dhobi", "pet food", "cigarette", "pan shop", "lottery",
        "மற்றவை", "மற்ற", "இதர", "பாக்கெட் மணி", "வேலைக்காரம்மா", "வேலைக்கார", "கூரியர்", "ஜெராக்ஸ்", "தொலைந்து", "தொலைச்சிட்டேன்", "இஸ்திரி", "சலவை",
    ],
    "salary": [
        "salary", "wages", "pay", "paycheck", "stipend", "my salary", "monthly salary", "bonus", "incentive",
        "overtime", "daily wages", "coolie", "part time", "freelance",
        "சம்பளம்", "கூலி", "சாலரி", "சேலரி", "போனஸ்", "ஊதியம்", "இன்சென்டிவ்", "தினக்கூலி",
    ],
    "pension": [
        "pension", "family pension", "old age pension", "pension amount",
        "ஓய்வூதியம்", "பென்ஷன்", "முதியோர் உதவித்தொகை",
    ],
    "interest": [
        "interest", "fd interest", "dividend", "savings interest", "rd interest", "interest credited", "returns",
        "mutual fund", "post office interest",
        "வட்டி", "டிவிடெண்ட்", "எஃப்டி வட்டி", "வட்டி பணம்",
    ],
    "government_benefit": [
        "government", "govt", "scheme", "benefit", "subsidy", "scholarship", "magalir urimai", "pm kisan",
        "kalaignar", "urimai thogai", "gas subsidy", "relief", "pongal gift", "ration money", "dbt",
        "அரசு", "உதவித்தொகை", "திட்டம்", "மகளிர் உரிமை", "உரிமைத் தொகை", "உரிமை தொகை", "மானியம்", "சப்சிடி",
        "ஸ்காலர்ஷிப்", "கல்வி உதவித்தொகை", "பொங்கல் பரிசு", "நிவாரணம்", "கலைஞர்",
    ],
    "gift_received": [
        "gift", "gift received", "got gift", "gift money", "birthday money", "got a gift", "shagun", "blessing money",
        "அன்பளிப்பு", "பரிசு", "பரிசு வந்தது", "கிஃப்ட் வந்தது", "மொய் வந்தது", "ஆசீர்வாத",
    ],
    "refund_cashback": [
        "refund", "cashback", "cash back", "reimbursement", "reward", "rewards", "returned money", "money back",
        "claim", "insurance claim", "deposit back", "rebate",
        "ரீஃபண்ட்", "ரீபண்ட்", "கேஷ்பேக்", "திரும்ப", "திருப்பி வந்தது", "கிளைம்", "ரிவார்டு",
    ],
    "sold_items": [
        "sold", "sale", "old paper", "scrap", "selling", "sell", "old newspaper", "second hand", "sold old",
        "விற்றேன்", "விற்பனை", "பழைய பேப்பர்", "வித்தேன்", "விற்று", "வித்து", "விற்ற", "பழைய இரும்பு", "விற்க",
    ],
    "other_income": [
        "other income", "rent received", "rent from", "tenant", "side income", "commission", "tuition fees received",
        "found", "prize", "won", "tailoring work", "business", "profit", "earned from", "earning",
        "மற்ற வருமானம்", "வாடகை வந்தது", "கமிஷன்", "லாபம்", "வியாபாரம்", "பரிசுத் தொகை",
    ],
}

# --- account words, by account type ------------------------------------------------
# An account whose own keywords match wins; otherwise the first account of the type.
ACCOUNT_TYPE_WORDS: dict[str, list[str]] = {
    "CASH": ["cash", "in cash", "by cash", "wallet", "in hand", "hand cash", "purse",
             "கையில", "கையிலிருந்து", "ரொக்கம்", "ரொக்கமா", "காசா", "கேஷ்", "கேஷா", "பணமா", "பணமாக", "கைல", "பர்ஸ்"],
    "BANK": ["bank", "upi", "gpay", "g pay", "google pay", "phonepe", "phone pe", "paytm", "bank transfer", "neft",
             "imps", "rtgs", "net banking", "netbanking", "online transfer", "debit card", "atm card", "bank account",
             "savings account", "cheque", "bhim",
             "வங்கி", "பேங்க்", "பேங்க்ல", "ஜிபே", "ஜி பே", "கூகுள் பே", "போன்பே", "போன் பே", "பேடிஎம்", "யுபிஐ",
             "டெபிட் கார்டு", "ஆன்லைன்ல"],
    "CREDIT_CARD": ["credit card", "card", "credit", "visa", "mastercard", "rupay credit",
                    "கார்டு", "கார்ட்", "கிரெடிட்", "கிரெடிட் கார்டு", "க்ரெடிட் கார்டு"],
}

# Words that mark the entry as income or as an expense (when no category decides it).
INCOME_WORDS = [
    "got", "received", "receive", "earned", "earn", "credited", "credit of", "came", "come in", "income", "salary",
    "pension", "sold", "deposited", "gave me", "paid me", "returned to me", "won", "refund",
    "வந்தது", "வந்துச்சு", "வந்தாச்சு", "வந்திருக்கு", "கிடைத்தது", "கிடைச்சது", "கிடைச்சுது", "வரவு", "வருமானம்", "வாங்கினேன் சம்பளம்",
    "போட்டாங்க", "போட்டிருக்காங்க", "கொடுத்தாங்க", "குடுத்தாங்க", "விற்றேன்", "வித்தேன்", "சம்பாதித்தேன்", "சம்பாதிச்சேன்",
    "credit ஆச்சு", "credit ஆனது", "கிரெடிட் ஆச்சு", "வரவு வைத்தேன்", "குடுத்தாரு", "கொடுத்தாரு", "குடுத்தார்",
    "கொடுத்தார்", "அனுப்பினாரு", "அனுப்பினாங்க", "அனுப்புனாங்க", "sent me", "transferred to me", "வந்துடுச்சு",
    "வந்திருக்கு", "வருது",
]
# Income verbs that are never about buying: with one of these, an expense word ("rent",
# "வாடகை") means money received ("கீழ் வீட்டு வாடகை வந்தது" = other income).
STRONG_INCOME_WORDS = [
    "received", "credited", "came", "came in", "deposited", "credit ஆச்சு", "credit ஆனது", "கிரெடிட் ஆச்சு",
    "வந்தது", "வந்துச்சு", "வந்தாச்சு", "வந்திருக்கு", "வந்துடுச்சு", "கிடைத்தது", "கிடைச்சது", "கிடைச்சுது", "வரவு",
    "வருமானம்", "போட்டாங்க", "குடுத்தாரு", "கொடுத்தாரு", "குடுத்தாங்க", "கொடுத்தாங்க",
]
# Words that name a kind of thing loosely ("ticket", "bill", "கட்டணம்"): a more specific
# word of another category wins ("சினிமா டிக்கெட்" is entertainment, not travel).
GENERIC_WORDS = {"ticket", "tickets", "bill", "fee", "fees", "charge", "charges", "service", "test", "pay", "due",
                 "டிக்கெட்", "பில்", "கட்டணம்", "சர்வீஸ்", "டெஸ்ட்", "கடை சாமான்", "சாமான்", "சாமான்கள்", "திட்டம்",
                 "other", "others", "மற்ற", "மொபைல்", "phone", "mobile phone", "திரும்ப", "returned", "gift", "பரிசு"}
# Words that decide the category even when said next to a longer word ("மொபைல் EMI" is EMI).
STRONG_WORDS = {"emi", "இஎம்ஐ", "ஈஎம்ஐ", "தவணை", "loan", "லோன்", "insurance", "இன்சூரன்ஸ்", "premium", "pension",
                "பென்ஷன்", "salary", "சம்பளம்", "சாலரி", "refund", "ரீஃபண்ட்", "cashback", "கேஷ்பேக்", "மொய்"}
EXPENSE_WORDS = [
    "paid", "pay", "spent", "spend", "gave", "give", "bought", "buy", "purchased", "cost", "costs", "expense",
    "charged", "debited", "withdrew", "for", "kuduthen", "koduthen",
    "கொடுத்தேன்", "குடுத்தேன்", "செலவு", "வாங்கினேன்", "வாங்குனேன்", "வாங்கினோம்", "கட்டினேன்", "கட்டுனேன்", "செலவழித்தேன்",
    "போட்டேன்", "செஞ்சேன்", "பண்ணேன்", "எடுத்தேன்",
]

# --- number words ------------------------------------------------------------------
EN_ONES = {
    "zero": 0, "one": 1, "a": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
EN_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fourty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
           "eighty": 80, "ninety": 90}
EN_SCALES = {"hundred": 100, "thousand": 1000, "k": 1000, "lakh": 100_000, "lakhs": 100_000, "lac": 100_000,
             "lacs": 100_000, "crore": 10_000_000, "crores": 10_000_000}

# Tamil: plain value words (added), and scale words (multiply what came before).
TA_VALUES = {
    "ஒன்று": 1, "ஒண்ணு": 1, "ஒரு": 1, "இரண்டு": 2, "ரெண்டு": 2, "மூன்று": 3, "மூணு": 3, "நான்கு": 4, "நாலு": 4,
    "ஐந்து": 5, "அஞ்சு": 5, "ஆறு": 6, "ஏழு": 7, "எட்டு": 8, "ஒன்பது": 9, "பத்து": 10, "பதினொன்று": 11,
    "பதினொண்ணு": 11, "ஒன்னு": 1, "பதினைஞ்சு": 15, "பதினஞ்சு": 15, "பன்னிரண்டு": 12, "பன்னெண்டு": 12, "பதின்மூன்று": 13, "பதிமூணு": 13, "பதினான்கு": 14,
    "பதினாலு": 14, "பதினைந்து": 15, "பதினஞ்சு": 15, "பதினாறு": 16, "பதினேழு": 17, "பதினெட்டு": 18,
    "பத்தொன்பது": 19,
    "இருபது": 20, "இருவது": 20, "முப்பது": 30, "நாற்பது": 40, "நாப்பது": 40, "ஐம்பது": 50, "அம்பது": 50,
    "அறுபது": 60, "எழுபது": 70, "எழுவது": 70, "எண்பது": 80, "எம்பது": 80, "தொண்ணூறு": 90,
    "இருபத்து": 20, "இருபத்தி": 20, "முப்பத்து": 30, "முப்பத்தி": 30, "நாற்பத்து": 40, "நாப்பத்தி": 40,
    "நாற்பத்தி": 40, "ஐம்பத்து": 50, "ஐம்பத்தி": 50, "அம்பத்தி": 50, "அம்பத்து": 50, "அறுபத்து": 60,
    "அறுபத்தி": 60, "எழுபத்து": 70, "எழுபத்தி": 70, "எழுவத்தி": 70, "எண்பத்து": 80, "எண்பத்தி": 80,
    "எம்பத்தி": 80, "தொண்ணூற்று": 90, "தொண்ணூத்தி": 90,
    "நூறு": 100, "நூற்று": 100, "நூத்தி": 100, "நூத்து": 100,
    "இருநூறு": 200, "இருநூற்று": 200, "இருநூத்தி": 200, "இருநூத்து": 200, "எறநூறு": 200, "எறநூத்தி": 200,
    "ரெண்டுநூறு": 200,
    "முந்நூறு": 300, "முன்னூறு": 300, "முந்நூற்று": 300, "முன்னூற்று": 300, "முன்னூத்தி": 300, "முந்நூத்தி": 300,
    "நானூறு": 400, "நாநூறு": 400, "நானூற்று": 400, "நானூத்தி": 400, "நாநூத்தி": 400,
    "ஐநூறு": 500, "அஞ்சுநூறு": 500, "ஐநூற்று": 500, "ஐநூத்தி": 500, "அஞ்சுநூத்தி": 500,
    "அறுநூறு": 600, "அறுநூற்று": 600, "அறுநூத்தி": 600, "எழுநூறு": 700, "எழுநூற்று": 700, "எழுநூத்தி": 700,
    "எண்ணூறு": 800, "எண்ணூற்று": 800, "எண்ணூத்தி": 800, "தொள்ளாயிரம்": 900, "தொள்ளாயிரத்து": 900,
    "தொள்ளாயிரத்தி": 900,
    "அரை": 0.5,
}
TA_SCALES = {
    "ஆயிரம்": 1000, "ஆயிரத்து": 1000, "ஆயிரத்தி": 1000, "ஆயிரத்துக்கு": 1000,
    "லட்சம்": 100_000, "லட்ச": 100_000, "லட்சத்து": 100_000, "லட்சத்தி": 100_000, "லச்சம்": 100_000,
    "லட்சத்துக்கு": 100_000, "லட்சம்னு": 100_000,
    "கோடி": 10_000_000, "கோடியே": 10_000_000,
}
# Fused thousands: ரெண்டாயிரம் = 2000, பத்தாயிரத்து = 10000 (+ more).
TA_FUSED_THOUSANDS = {
    "ரெண்டாயிர": 2, "இரண்டாயிர": 2, "மூவாயிர": 3, "மூணாயிர": 3, "மூன்றாயிர": 3, "நாலாயிர": 4, "நான்காயிர": 4,
    "ஐயாயிர": 5, "அஞ்சாயிர": 5, "ஐந்தாயிர": 5, "ஆறாயிர": 6, "ஏழாயிர": 7, "எட்டாயிர": 8, "ஒன்பதாயிர": 9,
    "பத்தாயிர": 10, "பதினஞ்சாயிர": 15, "பதினைந்தாயிர": 15, "இருபதாயிர": 20, "இருவதாயிர": 20,
    "இருபத்தஞ்சாயிர": 25, "இருபத்தைந்தாயிர": 25, "முப்பதாயிர": 30, "நாற்பதாயிர": 40, "நாப்பதாயிர": 40,
    "ஐம்பதாயிர": 50, "அம்பதாயிர": 50, "அறுபதாயிர": 60, "எழுபதாயிர": 70, "எண்பதாயிர": 80, "தொண்ணூறாயிர": 90,
}
_SIGN = {"அ": "", "ஆ": "ா", "இ": "ி", "ஈ": "ீ", "உ": "ு", "ஊ": "ூ", "எ": "ெ", "ஏ": "ே", "ஐ": "ை", "ஒ": "ொ", "ஓ": "ோ"}
_TEN_JOIN = {20: ["இருபத்", "இருவத்"], 30: ["முப்பத்"], 40: ["நாற்பத்", "நாப்பத்"], 50: ["ஐம்பத்", "அம்பத்"],
             60: ["அறுபத்"], 70: ["எழுபத்", "எழுவத்"], 80: ["எண்பத்", "எம்பத்"], 90: ["தொண்ணூற்", "தொண்ணூத்"]}
_UNIT_FORMS = {1: ["ஒன்று", "ஒன்னு", "ஒண்ணு"], 2: ["இரண்டு", "ரெண்டு"], 3: ["மூன்று", "மூணு"], 4: ["நான்கு", "நாலு"],
               5: ["ஐந்து", "அஞ்சு"], 6: ["ஆறு"], 7: ["ஏழு"], 8: ["எட்டு"], 9: ["ஒன்பது"]}


def _compounds() -> dict[str, int]:
    out = {}
    for ten, stems in _TEN_JOIN.items():
        for stem in stems:
            base = stem[:-1]  # without the virama
            for unit, forms in _UNIT_FORMS.items():
                for form in forms:
                    if form[0] in _SIGN:
                        out[base + _SIGN[form[0]] + form[1:]] = ten + unit
                    else:
                        out[base + "ு" + form] = ten + unit
                        out[base + "ி" + form] = ten + unit
    return out


TA_COMPOUNDS = _compounds()
for _word, _value in list(TA_VALUES.items()) + list(TA_COMPOUNDS.items()):
    if 1 <= _value <= 99 and _word.endswith("ு") and float(_value).is_integer():
        TA_FUSED_THOUSANDS.setdefault(_word[:-1] + "ாயிர", int(_value))
TA_VALUES.update(TA_COMPOUNDS)

# X-and-a-half: ஒன்றரை = 1.5, ரெண்டரை = 2.5
TA_HALVES = {"ஒன்றரை": 1.5, "ஒண்ணரை": 1.5, "ரெண்டரை": 2.5, "இரண்டரை": 2.5, "மூன்றரை": 3.5, "மூணரை": 3.5,
             "நாலரை": 4.5, "நான்கரை": 4.5, "அஞ்சரை": 5.5, "ஐந்தரை": 5.5}

RUPEE_WORDS = {"rupees", "rupee", "rs", "rupaye", "bucks", "inr", "ரூபாய்", "ரூபா", "ரூ", "ருபாய்", "ரூபாயை",
               "ரூபாய்க்கு", "ரூபாயும்", "ரூபாய்ல", "rupaai", "rubai", "ruba", "/-"}
# A number followed by one of these is a quantity or a time, not the amount.
NOT_MONEY_AFTER = {
    "kg", "kgs", "kilo", "kilos", "kilogram", "litre", "litres", "liter", "liters", "ltr", "packet", "packets",
    "pieces", "piece", "pcs", "dozen", "people", "persons", "members", "days", "day", "weeks", "week", "months",
    "month", "years", "year", "times", "tickets", "plates", "plate", "cups", "cup", "bottles", "bottle", "items",
    "am", "pm", "o'clock", "oclock", "hours", "hour", "minutes", "mins", "nights", "kids", "children", "gram",
    "grams", "g", "ml", "metres", "meters", "pairs", "pair", "bags", "bag", "boxes", "box", "loaves", "nos",
    "th", "st", "nd", "rd", "percent", "%",
    "கிலோ", "லிட்டர்", "பாக்கெட்", "பாக்கெட்டு", "பேர்", "பேருக்கு", "நாள்", "நாளைக்கு", "நாளா", "மாசம்", "மாதம்",
    "வருஷம்", "தடவை", "டிக்கெட்", "பிளேட்", "கப்", "பாட்டில்", "மணி", "மணிக்கு", "நிமிஷம்", "டஜன்", "ஜோடி",
    "கிராம்", "பை", "பேக்",
}
