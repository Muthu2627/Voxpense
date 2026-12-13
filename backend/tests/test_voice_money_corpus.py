"""Bilingual question bank for voice about loans, payments, transfers, statements (part A)
and books, sharing and the other screens (part B), checked against app/ai/money_talk.py.

Each line below is one way people say it, in English, Tamil or Tanglish; the names,
amounts and books are filled in, so every template stands for several sentences. A
sentence passes when the plan's kind and its key details (direction, loan, amount,
accounts, book) are right. The counts are asserted at the end, so the bank can't shrink
without notice:

    .venv\\Scripts\\python.exe -m pytest tests/test_voice_money_corpus.py -q
"""

from __future__ import annotations

from datetime import date

import pytest

from app.ai.engine import AccountRef
from app.ai.money_talk import BookRef, LoanRef, TalkCtx, understand

CTX = TalkCtx(
    today=date(2026, 12, 10),
    lang="en",
    accounts=[AccountRef(1, "Cash", "CASH", ["cash"], True), AccountRef(2, "Canara Bank", "BANK", ["canara", "bank"]),
              AccountRef(3, "HDFC Card", "CREDIT_CARD", ["hdfc", "card"])],
    loans=[LoanRef(7, "Ravi", "LENT"), LoanRef(8, "Meena", "BORROWED"), LoanRef(9, "SBI home loan", "BORROWED"),
           LoanRef(10, "Old loan", "LENT", closed=True)],
    books=[BookRef(1, "Home"), BookRef(2, "Amma book"), BookRef(3, "Kadai book"), BookRef(4, "Thottam book")],
    book_id=1,
    default_account_id=1,
)
CASH, BANK, CARD = 1, 2, 3
RAVI, MEENA, SBI = 7, 8, 9

# --- part A: loans, payments, transfers, statements ------------------------------------------

# new people: (English, Tamil, Tamil "to X" form, Tamil "from X" form)
PEOPLE = [
    ("Suresh", "சுரேஷ்", "சுரேஷுக்கு", "சுரேஷிடம்"),
    ("Kumar", "குமார்", "குமாருக்கு", "குமாரிடம்"),
    ("Lakshmi", "லட்சுமி", "லட்சுமிக்கு", "லட்சுமியிடம்"),
    ("Priya", "பிரியா", "பிரியாவுக்கு", "பிரியாவிடம்"),
    ("Arun", "அருண்", "அருணுக்கு", "அருணிடம்"),
]
AMOUNTS = [("500", 500), ("2000", 2000), ("15,000", 15000), ("75000", 75000)]
TA_AMOUNTS = [("500", 500), ("2000", 2000), ("15000", 15000), ("10 ஆயிரம்", 10000)]

LEND_EN = [
    "lent {a} to {n}",
    "I lent {n} {a}",
    "lent {a} rupees to {n}",
    "gave a loan of {a} to {n}",
    "gave {a} loan to {n}",
    "lent {a} to {n} at 2% a month",
    "I lent {a} to {n} at 2 percent per month interest",
    "lent {a} to {n} at 12% per year",
    "lent {a} to {n} from canara bank",
    "lent {a} to {n} in cash yesterday",
    "loaned {a} to {n}",
    "advanced {a} to {n}",
    "lent {a} to {n} with no interest",
    "lent {a} to {n} at 2% compound interest",
    "gave hand loan {a} to {n}",
    "please record that I lent {a} to {n}",
]
LEND_TANGLISH = ["{n}kku {a} kadan koduthen", "{n} kku {a} kadan kuduthen", "{n}kku {a} kadana koduthen"]
LEND_TA = [
    "{to} {a} கடன் கொடுத்தேன்",
    "{to} {a} ரூபாய் கடனா கொடுத்தேன்",
    "{to} {a} கைமாத்து கொடுத்தேன்",
    "{to} மாதம் 2 ரூபாய் வட்டிக்கு {a} கடன் கொடுத்தேன்",
    "நேற்று {to} {a} கடன் கொடுத்தேன்",
    "{to} {a} வட்டி இல்லாம கடன் கொடுத்தேன்",
    "{to} {a} கடன் குடுத்தேன்",
    "{to} {a} லோன் கொடுத்தேன்",
    "{to} கனரா பேங்க்ல இருந்து {a} கடன் கொடுத்தேன்",
]
BORROW_EN = [
    "borrowed {a} from {n}",
    "I borrowed {a} from {n} at 2% per month",
    "took a loan of {a} from {n}",
    "took {a} loan from {n}",
    "got a loan of {a} from {n} at 10% per year",
    "borrowed {a} from {n} into canara bank",
    "borrowed {a} rupees from {n} yesterday",
    "{n} lent me {a}",
    "{n} gave me a loan of {a}",
    "borrowed {a} from {n} at 3% compound interest",
    "took hand loan {a} from {n}",
    "borrowed {a} from {n} without interest",
]
BORROW_TANGLISH = ["{n} kitta {a} kadan vaanginen", "{n} kitta {a} kadan vangunen", "{n} kitta {a} loan vaanginen"]
BORROW_TA = [
    "{ta} கிட்ட {a} கடன் வாங்கினேன்",
    "{frm} {a} கடன் வாங்கினேன்",
    "{ta} கிட்ட மாதம் 3 ரூபாய் வட்டிக்கு {a} கடன் வாங்கினேன்",
    "{ta} கிட்ட {a} கைமாத்து வாங்கினேன்",
    "{ta} கிட்ட {a} லோன் வாங்கினேன்",
    "{frm} {a} ரூபாய் கடனா வாங்கினேன்",
    "நேற்று {ta} கிட்ட {a} கடன் வாங்கினேன்",
    "{frm} வட்டி இல்லாம {a} கடன் வாங்கினேன்",
]

# more on an open loan (Ravi lent, Meena borrowed)
TOPUP = [
    ("lent {a} more to Ravi", RAVI), ("lent Ravi {a} again", RAVI), ("lent another {a} to Ravi", RAVI),
    ("lent {a} to Ravi", RAVI), ("gave {a} more loan to Ravi", RAVI), ("Ravi kku innum {a} kadan koduthen", RAVI),
    ("ரவிக்கு இன்னும் {a} கடன் கொடுத்தேன்", RAVI), ("ரவிக்கு மறுபடியும் {a} கடன் கொடுத்தேன்", RAVI),
    ("ரவிக்கு {a} கடன் கொடுத்தேன்", RAVI), ("borrowed {a} more from Meena", MEENA),
    ("took another {a} loan from Meena", MEENA), ("borrowed {a} from Meena again", MEENA),
    ("மீனா கிட்ட இன்னும் {a} கடன் வாங்கினேன்", MEENA), ("மீனாகிட்ட மறுபடியும் {a} கடன் வாங்கினேன்", MEENA),
    ("Meena kitta innum {a} kadan vaanginen", MEENA),
]
# payments: money back from Ravi, money back to Meena, the bank loan
PAY = [
    ("Ravi returned {a}", RAVI), ("Ravi paid back {a}", RAVI), ("Ravi gave back {a}", RAVI),
    ("got {a} back from Ravi", RAVI), ("received {a} from Ravi", RAVI), ("Ravi paid {a}", RAVI),
    ("Ravi repaid {a} in cash", RAVI), ("Ravi returned {a} to canara bank", RAVI), ("collected {a} from Ravi", RAVI),
    ("Ravi sent me {a}", RAVI), ("Ravi paid {a} towards his loan", RAVI), ("Ravi paid {a} interest", RAVI),
    ("ரவி {a} திருப்பி கொடுத்தான்", RAVI), ("ரவி {a} திருப்பி தந்தான்", RAVI),
    ("ரவி கிட்ட இருந்து {a} வந்துச்சு", RAVI), ("ரவி {a} கொடுத்தார்", RAVI), ("ரவி {a} திருப்பி கொடுத்தாங்க", RAVI),
    ("ரவி {a} வட்டி கட்டினான்", RAVI), ("Ravi {a} thiruppi koduthan", RAVI), ("Ravi {a} kuduthan", RAVI),
    ("repaid {a} to Meena", MEENA), ("I paid back {a} to Meena", MEENA), ("paid Meena {a}", MEENA),
    ("returned {a} to Meena", MEENA), ("gave {a} back to Meena", MEENA), ("paid {a} to Meena from canara bank", MEENA),
    ("paid {a} interest to Meena", MEENA), ("மீனாவுக்கு {a} திருப்பி கொடுத்தேன்", MEENA),
    ("மீனாவுக்கு {a} கட்டினேன்", MEENA), ("மீனா கடனுக்கு {a} கட்டினேன்", MEENA),
    ("மீனாவுக்கு {a} திருப்பி குடுத்தேன்", MEENA), ("மீனாவுக்கு {a} வட்டி கொடுத்தேன்", MEENA),
    ("Meena kku {a} thiruppi koduthen", MEENA), ("paid SBI home loan EMI {a}", SBI),
    ("SBI loan EMI {a} paid from canara bank", SBI), ("SBI லோன் EMI {a} கட்டினேன்", SBI),
]
# questions about one loan: (template, metric); each is asked about Ravi and Meena
ONE_LOAN_Q = [
    ("how much does {n} owe me", "owed"), ("how much do I owe {n}", "owed"), ("what is {n} loan balance", "owed"),
    ("{n} loan balance", "owed"), ("how much is pending with {n}", "owed"), ("what is left on {n} loan", "owed"),
    ("tell me {n} loan status", "owed"), ("how much interest on {n} loan", "interest"),
    ("how much interest has {n} loan earned", "interest"), ("interest on {n} loan so far", "interest"),
    ("when is {n} loan due", "due_date"), ("what is the due date of {n} loan", "due_date"), ("is {n} loan overdue", "overdue"),
    ("how much has {n} repaid so far", "repaid"), ("how much have I paid back to {n} so far", "repaid"),
    ("{ta} எவ்வளவு தரணும்", "owed"), ("{ta} கடன் பாக்கி எவ்வளவு", "owed"), ("{ta} கடன்ல எவ்வளவு மீதி இருக்கு", "owed"),
    ("{ta} கடன் நிலுவை என்ன", "owed"), ("{ta} கடனுக்கு எவ்வளவு வட்டி", "interest"), ("{ta} கடன் வட்டி எவ்வளவு ஆச்சு", "interest"),
    ("{ta} கடன் கடைசி தேதி என்ன", "due_date"), ("{n} evvalavu tharanum", "owed"), ("{n} loan baaki evvalavu", "owed"),
]
LOAN_NAMES = [("Ravi", "ரவி", RAVI), ("Meena", "மீனா", MEENA)]
INTEREST_METRICS = {"interest", "interest_paid", "interest_got", "interest_all"}
SUMMARY_Q = [
    ("how much do people owe me", "loans_summary"), ("how much do I owe in total", "loans_summary"),
    ("total loan balance", "loans_summary"), ("how much interest did I earn from loans this year", "loans_summary"),
    ("how much interest did I pay on loans", "loans_summary"), ("how much interest did I pay this year", "loans_summary"),
    ("how many loans do I have", "loans_summary"), ("which loans are overdue", "loans_summary"),
    ("any overdue loans", "loans_summary"), ("how much have I lent in total", "loans_summary"),
    ("how much loan interest did I get last month", "loans_summary"), ("what is my total debt", "loans_summary"),
    ("how much money is to come back from loans", "loans_summary"), ("when are my loans due", "loans_summary"),
    ("show my loans", "loan_list"), ("list all loans", "loan_list"), ("who owes me money", "loan_list"),
    ("whom did I lend money", "loan_list"), ("open the loans page", "loan_list"), ("my loans", "loan_list"),
    ("எனக்கு எவ்வளவு கடன் வர வேண்டும்", "loans_summary"), ("நான் எவ்வளவு கடன் தர வேண்டும்", "loans_summary"),
    ("மொத்த கடன் எவ்வளவு", "loans_summary"), ("இந்த மாதம் கடன் வட்டி எவ்வளவு வந்தது", "loans_summary"),
    ("கடன்களுக்கு எவ்வளவு வட்டி கட்டினேன்", "loans_summary"), ("எத்தனை கடன் இருக்கு", "loans_summary"),
    ("இந்த வருஷம் எவ்வளவு வட்டி கட்டினேன்", "loans_summary"), ("யார் யாருக்கு கடன் கொடுத்திருக்கேன்", "loan_list"),
    ("கடன் பட்டியல் காட்டு", "loan_list"), ("எல்லா கடன்களையும் காட்டு", "loan_list"),
]
CHANGE = [
    ("close {n} loan", "loan_close"), ("write off {n} loan", "loan_close"), ("{n} won't pay, write it off", "loan_close"),
    ("waive {n} loan", "loan_close"), ("close the loan of {n}", "loan_close"), ("mark {n} loan as settled", "loan_close"),
    ("{ta} கடனை மூடு", "loan_close"), ("{ta} கடனை தள்ளுபடி செய்", "loan_close"), ("{ta} கடன் வேண்டாம் விடு", "loan_close"),
    ("delete {n} loan", "loan_delete"), ("remove {n} loan", "loan_delete"), ("erase the loan of {n}", "loan_delete"),
    ("{ta} கடனை நீக்கு", "loan_delete"), ("{n} loan delete pannu", "loan_delete"),
    ("reopen {n} loan", "loan_reopen"), ("open {n} loan again", "loan_reopen"), ("{ta} கடனை மறுபடி திற", "loan_reopen"),
    ("change {n} loan interest to 3%", "loan_edit"), ("edit {n} loan", "loan_edit"), ("update {n} loan interest to 1.5% a month", "loan_edit"),
    ("set {n} loan interest to 12% per year", "loan_edit"), ("{ta} கடன் வட்டியை 3% ஆக மாத்து", "loan_edit"),
]
# transfers: (template, from, to)
TRANSFERS = [
    ("transfer {a} from bank to cash", BANK, CASH), ("moved {a} from canara bank to cash", BANK, CASH),
    ("transfer {a} from cash to bank", CASH, BANK), ("withdrew {a} from ATM", BANK, CASH),
    ("took {a} cash from ATM", BANK, CASH), ("withdrew {a} from canara bank", BANK, CASH),
    ("deposited {a} in bank", CASH, BANK), ("deposited {a} cash into canara bank", CASH, BANK),
    ("paid credit card bill {a}", BANK, CARD), ("paid hdfc card bill {a} from canara bank", BANK, CARD),
    ("put {a} cash into bank", CASH, BANK), ("shifted {a} from cash to canara bank", CASH, BANK),
    ("transferred {a} to cash from canara bank", BANK, CASH), ("moved {a} to bank from cash", CASH, BANK),
    ("பேங்க்ல இருந்து கேஷ்க்கு {a} மாத்தினேன்", BANK, CASH), ("ஏடிஎம்ல {a} எடுத்தேன்", BANK, CASH),
    ("பேங்க்ல இருந்து {a} எடுத்தேன்", BANK, CASH), ("கேஷ் {a} பேங்க்ல போட்டேன்", CASH, BANK),
    ("கிரெடிட் கார்டு பில் {a} கட்டினேன்", BANK, CARD), ("கனரா பேங்க்ல இருந்து கையில {a} மாத்தினேன்", BANK, CASH),
    ("bank la irundhu cash ku {a} maathinen", BANK, CASH), ("ATM la {a} eduthen", BANK, CASH),
]
OTHER_MONEY_Q = [
    ("how much did I transfer this month", "transfer_query"), ("show my transfers this month", "transfer_query"),
    ("how many transfers last month", "transfer_query"), ("இந்த மாதம் எவ்வளவு மாத்தினேன்", "transfer_query"),
    ("show statement of canara bank", "statement"), ("canara bank statement", "statement"), ("cash statement last month", "statement"),
    ("show me the passbook of canara bank", "statement"), ("hdfc card statement", "statement"), ("Ravi loan statement", "statement"),
    ("கனரா பேங்க் அறிக்கை காட்டு", "statement"), ("கேஷ் ஸ்டேட்மென்ட் காட்டு", "statement"), ("ரவி கடன் அறிக்கை", "statement"),
    ("what is my net worth", "net_worth"), ("tell me my net worth", "net_worth"), ("my total worth", "net_worth"),
    ("என் நிகர மதிப்பு என்ன", "net_worth"), ("மொத்த சொத்து எவ்வளவு", "net_worth"),
    ("when is my card bill due", "card_due"), ("how much is my credit card due", "card_due"),
]


def part_a() -> list[tuple[str, dict]]:
    out: list[tuple[str, dict]] = []
    for en, ta, to, frm in PEOPLE:
        for said, value in AMOUNTS:
            for tpl in LEND_EN + LEND_TANGLISH:
                out.append((tpl.format(a=said, n=en), dict(kind="loan_new", direction="LENT", name=en, amount=value, loan_id=None)))
            for tpl in BORROW_EN + BORROW_TANGLISH:
                out.append((tpl.format(a=said, n=en), dict(kind="loan_new", direction="BORROWED", name=en, amount=value, loan_id=None)))
        for said, value in TA_AMOUNTS:
            for tpl in LEND_TA:
                out.append((tpl.format(a=said, to=to), dict(kind="loan_new", direction="LENT", name=ta, amount=value, loan_id=None)))
            for tpl in BORROW_TA:
                out.append((tpl.format(a=said, ta=ta, frm=frm),
                            dict(kind="loan_new", direction="BORROWED", name=ta, amount=value, loan_id=None)))
    for said, value in AMOUNTS + TA_AMOUNTS[3:]:
        for tpl, loan in TOPUP:
            out.append((tpl.format(a=said), dict(kind="loan_new", loan_id=loan, amount=value)))
        for tpl, loan in PAY:
            out.append((tpl.format(a=said), dict(kind="loan_pay", loan_id=loan, amount=value)))
        for tpl, src, dst in TRANSFERS:
            out.append((tpl.format(a=said), dict(kind="transfer", from_id=src, to_id=dst, amount=value)))
    for en, ta, loan in LOAN_NAMES:
        for tpl, metric in ONE_LOAN_Q:
            out.append((tpl.format(n=en, ta=ta), dict(kind="loan_query", loan_id=loan, metric=metric)))
        for tpl, kind in CHANGE:
            out.append((tpl.format(n=en, ta=ta), dict(kind=kind, loan_id=loan)))
    for text, kind in SUMMARY_Q + OTHER_MONEY_Q:
        out.append((text, dict(kind=kind)))
    return out


# --- part B: books, sharing, the other screens -------------------------------------------------

BOOK_NAMES = [("Amma book", "அம்மா புத்தகம்", "அம்மா", 2), ("Kadai book", "கடை புத்தகம்", "கடை", 3),
              ("Thottam book", "தோட்டம் புத்தகம்", "தோட்டம்", 4)]
SWITCH_EN = ["switch to {b}", "go to {b}", "open {b}", "change book to {b}", "use {b}", "take me to {b}",
             "switch book to {b}", "move to {b}", "show {b}", "can you open {b}", "please switch to {b}", "I want to use {b}"]
SWITCH_TA = ["{t} புத்தகத்துக்கு மாறு", "{t} புத்தகத்தைத் திற", "{t} புத்தகத்தை திற", "{t} புக்குக்கு மாறு", "{t} புத்தகம் காட்டு",
             "{t} புத்தகத்துக்கு போ", "{t} book ku maaru", "{t} book open pannu"]
MODULE = [
    # which book / list / switch without a name
    ("which book am i in", "book_which"), ("what book is this", "book_which"), ("current book", "book_which"),
    ("which book is open", "book_which"), ("tell me the current book name", "book_which"),
    ("நான் எந்த புத்தகத்துல இருக்கேன்", "book_which"), ("இது எந்த புத்தகம்", "book_which"), ("இப்போ எந்த புக்", "book_which"),
    ("how many books do I have", "book_list"), ("list my books", "book_list"), ("show all books", "book_list"),
    ("what are my books", "book_list"), ("எத்தனை புத்தகங்கள் இருக்கு", "book_list"), ("எல்லா புத்தகங்களையும் காட்டு", "book_list"),
    ("switch book", "book_switch"), ("change the book", "book_switch"), ("i want to switch books", "book_switch"),
    ("வேற புத்தகத்துக்கு மாறு", "book_switch"), ("புத்தகம் மாத்து", "book_switch"),
    # new / rename / delete / leave
    ("create a new book", "book_new"), ("make a new book", "book_new"), ("start a new book for my shop", "book_new"),
    ("add a book", "book_new"), ("I want a separate book for the farm", "book_new"), ("new book", "book_new"),
    ("how do I create a new book", "book_new"), ("can I make another book", "book_new"),
    ("புதிய புத்தகம் உருவாக்கு", "book_new"), ("புது புத்தகம் தொடங்கு", "book_new"), ("இன்னொரு புத்தகம் வேணும்", "book_new"),
    ("கடைக்கு தனி புத்தகம் உருவாக்கு", "book_new"), ("pudhu book create pannu", "book_new"),
    ("rename this book", "book_manage"), ("delete this book", "book_manage"), ("remove the book", "book_manage"),
    ("change the book name", "book_manage"), ("edit the book", "book_manage"), ("புத்தகத்தை நீக்கு", "book_manage"),
    ("புத்தகத்தின் பெயர் மாத்து", "book_manage"), ("leave this book", "leave_book"), ("exit the shared book", "leave_book"),
    ("இந்த புத்தகத்திலிருந்து வெளியேறு", "leave_book"),
    # sharing
    ("share my book", "share"), ("how do I share my book with my wife", "share"), ("invite my son", "share"),
    ("add my husband to this book", "share"), ("share this book with amma", "share"), ("send an invite to my brother", "share"),
    ("how can my family see this", "share"), ("give access to my daughter", "share"), ("invite someone", "share"),
    ("share with family", "share"), ("can my wife also add entries", "share"), ("how to add family members", "share"),
    ("புத்தகத்தை பகிர்", "share"), ("என் மனைவியோட புத்தகத்தை எப்படி பகிர்வது", "share"), ("அம்மாவை அழை", "share"),
    ("என் மகனை புத்தகத்தில் சேர்", "share"), ("குடும்பத்தோட பகிர்", "share"), ("ஷேர் பண்ணு", "share"),
    ("book share pannu", "share"), ("family kooda share pannanum", "share"),
    ("who are the members in my book", "members"), ("who can see this book", "members"), ("list the members", "members"),
    ("who all are in this book", "members"), ("how many members", "members"), ("show family members", "members"),
    ("என் புத்தகத்துல யாரெல்லாம் இருக்காங்க", "members"), ("யார் யார் பார்க்க முடியும்", "members"),
    ("உறுப்பினர்கள் யார்", "members"), ("எத்தனை பேர் உறுப்பினர்", "members"),
    ("remove my son from the book", "book_manage"), ("make my wife a viewer", "book_manage"),
    ("change my daughter role to member", "book_manage"), ("மகனை புத்தகத்திலிருந்து நீக்கு", "book_manage"),
    # roles
    ("what is my role", "my_role"), ("am i the owner", "my_role"), ("can i edit this book", "my_role"),
    ("what are my permissions", "my_role"), ("என் உரிமை என்ன", "my_role"), ("நான் ஓனரா", "my_role"),
    ("what is a viewer", "roles_help"), ("difference between owner member and viewer", "roles_help"),
    ("explain the roles", "roles_help"), ("வியூவர் என்றால் என்ன", "roles_help"),
    # other screens
    ("how do I add a bank account", "open"), ("open the add account page", "open"), ("I want to add a new account", None),
    ("add a credit card account", None), ("how to create an upi account", "open"), ("புதிய கணக்கு சேர்", None),
    ("புது கணக்கு தொடங்கு", None), ("open the transfer page", "open"), ("move money between accounts", "open"),
    ("how do I rename an account", "open"), ("delete an account", "open"), ("change the default account", "open"),
    ("open settings", None), ("show my history", None), ("go home", None),
    ("export to excel", "unsupported"), ("download a pdf report", "unsupported"), ("can you print my statement", "unsupported"),
    ("set a budget for food", "unsupported"), ("remind me to pay rent", "unsupported"), ("backup my data", "unsupported"),
    ("how do I export my data", "unsupported"), ("டவுன்லோட் பண்ணு", "unsupported"), ("ரிமைண்டர் வை", "unsupported"),
    ("can I set a budget", "unsupported"),
    # help
    ("how do loans work", "help"), ("how do I add a loan", "help"), ("explain loans", "help"),
    ("கடன் எப்படி சேர்ப்பது", "help"),
]
MODULE_MORE = [
    # Tamil and Tanglish: books
    ("இப்போ எந்த புத்தகம் திறந்திருக்கு", "book_which"), ("இந்த புத்தகத்தோட பெயர் என்ன", "book_which"),
    ("எந்த புத்தகத்துல பதியுறேன்", "book_which"), ("current book enna", "book_which"), ("ippo endha book", "book_which"),
    ("என்கிட்ட எத்தனை புத்தகம் இருக்கு", "book_list"), ("என் புத்தகங்கள் என்னென்ன", "book_list"), ("புத்தகங்கள் பட்டியல்", "book_list"),
    ("எல்லா புத்தகமும் காட்டு", "book_list"), ("ethana books irukku", "book_list"), ("en books ellam kaatu", "book_list"),
    ("வேற புத்தகம் திற", "book_switch"), ("புத்தகம் மாறணும்", "book_switch"), ("இன்னொரு புத்தகத்துக்கு போ", "book_switch"),
    ("book maathu", "book_switch"), ("vera book ku maaru", "book_switch"), ("switch to another book", "book_switch"),
    ("go to my other book", "book_switch"), ("change to a different book", "book_switch"),
    ("கடைக்கு புதிய புத்தகம் வேணும்", "book_new"), ("தோட்டத்துக்கு தனி புத்தகம் தொடங்கு", "book_new"),
    ("புது புத்தகம் எப்படி உருவாக்குறது", "book_new"), ("ஒரு புது புத்தகம் சேர்", "book_new"), ("new book create pannanum", "book_new"),
    ("puthu book venum", "book_new"), ("i need a new book for office expenses", "book_new"), ("open a new book", "book_new"),
    ("set up a book for my parents", "book_new"), ("create another book for the farm", "book_new"),
    ("புத்தகத்தின் பெயரை மாத்து", "book_manage"), ("இந்த புத்தகத்தை டெலீட் பண்ணு", "book_manage"), ("book name maathu", "book_manage"),
    ("book delete pannu", "book_manage"), ("rename my book to family", "book_manage"), ("delete the old book", "book_manage"),
    ("புத்தகத்திலிருந்து விலகு", "leave_book"), ("இந்த புக்கிலிருந்து வெளியேறு", "leave_book"), ("quit this book", "leave_book"),
    ("leave the shared book", "leave_book"),
    # Tamil and Tanglish: sharing and people
    ("என் புத்தகத்தை அம்மாவோட பகிர்", "share"), ("அப்பாவை புத்தகத்துல சேர்", "share"), ("மனைவியை அழை", "share"),
    ("என் கணவருக்கு புத்தகம் பகிர்", "share"), ("மகளுக்கு அழைப்பு அனுப்பு", "share"), ("குடும்பத்தை சேர்த்துக்க", "share"),
    ("புத்தகத்தை எப்படி பகிர்வது", "share"), ("அழைப்பு லிங்க் அனுப்பு", "share"), ("amma va invite pannu", "share"),
    ("wife kooda share pannu", "share"), ("husband ah add pannu book la", "share"), ("invite link venum", "share"),
    ("share the book with my father", "share"), ("let my mother see the book", "share"), ("allow my son to add entries", "share"),
    ("send invite link to my sister", "share"), ("how do I invite family", "share"), ("add a member", "share"),
    ("invite a viewer", "share"), ("make an invite link", "share"),
    ("புத்தகத்துல யார் யார் இருக்காங்க", "members"), ("எத்தனை பேர் இந்த புத்தகத்தை பார்க்கிறாங்க", "members"),
    ("யாரெல்லாம் பார்க்க முடியும்", "members"), ("members yaar yaar", "members"), ("who is in my family book", "members"),
    ("who else uses this book", "members"), ("list members of this book", "members"), ("who has access", "members"),
    ("அம்மாவை புத்தகத்திலிருந்து நீக்கு", "book_manage"), ("மனைவியை வியூவர் ஆக்கு", "book_manage"),
    ("make my son an owner", "book_manage"), ("remove my brother from family", "book_manage"), ("change amma role to viewer", "book_manage"),
    ("set my husband as member", "book_manage"),
    # roles
    ("நான் என்ன பங்கு", "my_role"), ("எனக்கு என்ன அனுமதி இருக்கு", "my_role"), ("நான் மாற்ற முடியுமா என் உரிமை என்ன", "my_role"),
    ("am i a viewer", "my_role"), ("am i a member here", "my_role"), ("what can i do in this book", "my_role"),
    ("what is my permission here", "my_role"), ("can i delete entries in this book", "my_role"), ("my role enna", "my_role"),
    ("ஓனர் என்றால் என்ன", "roles_help"), ("மெம்பர் என்றால் என்ன", "roles_help"), ("what does a member do", "roles_help"),
    ("what is the difference between member and viewer", "roles_help"), ("explain owner and viewer roles", "roles_help"),
    ("roles explain pannu", "roles_help"),
    # other screens and things Voxpense doesn't do
    ("கணக்கை நீக்கு", "open"), ("கணக்கை மாத்து", "open"), ("default account மாத்து", "open"),
    ("how do i delete an account", "open"), ("change my default account to bank", "open"), ("rename the cash account", "open"),
    ("remove the hdfc card account", "open"), ("edit my bank account", "open"), ("where do i add a new account", "open"),
    ("open the new account form", "open"), ("how can i add a wallet account", "open"), ("புது கணக்கு எப்படி சேர்ப்பது", "open"),
    ("கணக்கு சேர்க்கும் பக்கம் திற", "open"), ("பணம் மாற்று பக்கம் திற", "open"), ("open the transfer form", "open"),
    ("i want to move money", "transfer"), ("move money from one account to another", "open"),
    ("excel la export pannu", "unsupported"), ("pdf download pannu", "unsupported"), ("print my entries", "unsupported"),
    ("export entries to csv", "unsupported"), ("take a backup", "unsupported"), ("remind me tomorrow to pay the bill", "unsupported"),
    ("set a reminder for rent", "unsupported"), ("set budget 5000 for food", None), ("can i export", "unsupported"),
    ("பதிவுகளை டவுன்லோட் செய்", "unsupported"), ("எக்செல்லுக்கு ஏற்றுமதி செய்", "unsupported"), ("நினைவூட்டு நாளை வாடகை", "unsupported"),
    ("மாதாந்திர பட்ஜெட் வை", None), ("budget set pannu", None), ("show my budget", "unsupported"),
    ("how do i use loans", "help"), ("how does interest work in loans", "help"), ("explain how to record a loan", "help"),
    ("கடன் எப்படி வேலை செய்யும்", "help"), ("லோன் எப்படி போடுவது", "help"), ("loan eppadi add panradhu", "help"),
    ("how can i record money i lent", "help"),
    ("அம்மா புத்தகத்துக்கு போகணும்", "book_switch_named"), ("கடை புக் திற", "book_switch_named"),
    ("என் தம்பியை அழை", "share"), ("அக்காவுக்கு புத்தகம் ஷேர் பண்ணு", "share"), ("பாட்டியை புத்தகத்தில் சேர்", "share"),
    ("இந்த புத்தகத்தை யார் யார் பாக்கலாம்", "members"), ("உறுப்பினர்கள் பட்டியல் காட்டு", "members"),
    ("நான் இந்த புத்தகத்தின் ஓனரா", "my_role"), ("பார்வையாளர் என்றால் என்ன", "roles_help"), ("எங்க கணக்கு சேர்க்கணும்", "open"),
    ("which books am i part of", "book_list"), ("who shared this book with me", "members"),
]
PREFIXES = ["", "please ", "hey ", "ok "]


def part_b() -> list[tuple[str, dict]]:
    out: list[tuple[str, dict]] = []
    for en, ta_full, ta, book_id in BOOK_NAMES:
        for tpl in SWITCH_EN:
            out.append((tpl.format(b=en), dict(kind="book_switch", book_id=book_id)))
        for tpl in SWITCH_TA:
            out.append((tpl.format(t=ta, bt=ta_full), dict(kind="book_switch", book_id=book_id)))
    for text, kind in MODULE:
        for pre in PREFIXES if text.isascii() else [""]:
            out.append((pre + text, dict(kind=kind)))
    for text, kind in MODULE_MORE:
        if kind == "book_switch_named":  # Amma / Kadai, said in Tamil
            out.append((text, dict(kind="book_switch", book_id=2 if "அம்மா" in text else 3)))
        else:
            out.append((text, dict(kind=kind)))
    return out


def _check(text: str, want: dict) -> str | None:
    plan = understand(text, CTX)
    if want["kind"] is None:
        return None if plan is None else f"{text!r}: wanted the usual handling, got {plan.kind} {plan.args}"
    if plan is None:
        return f"{text!r}: not understood, wanted {want}"
    if plan.kind != want["kind"]:
        return f"{text!r}: {plan.kind} {plan.args}, wanted {want}"
    for key, value in want.items():
        if key == "kind":
            continue
        got = plan.args.get(key)
        if key == "metric" and value == "interest":
            ok = got in INTEREST_METRICS
        elif key == "amount":
            ok = got is not None and abs(got - value) < 0.01
        else:
            ok = got == value
        if not ok:
            return f"{text!r}: {key}={got!r}, wanted {value!r} ({plan.kind} {plan.args})"
    return None


def _run(rows):
    misses = [m for m in (_check(t, w) for t, w in rows) if m]
    return misses


def test_part_a_loans_payments_transfers():
    rows = part_a()
    assert len({t for t, _ in rows}) >= 1000, len(rows)
    misses = _run(rows)
    assert not misses, f"{len(misses)} of {len(rows)} missed:\n" + "\n".join(misses[:40])


def test_part_b_books_sharing_screens():
    rows = part_b()
    assert len({t for t, _ in rows}) >= 300, len(rows)
    # 300+ without the "please / hey / ok" variants too
    assert len({t for t, _ in rows if not t.startswith(("please ", "hey ", "ok "))}) >= 300
    misses = _run(rows)
    assert not misses, f"{len(misses)} of {len(rows)} missed:\n" + "\n".join(misses[:40])


@pytest.mark.parametrize("text", [
    "lunch 200 cash", "bought a book 300", "FD interest 500 received", "home rent 5000", "paid EMI 5000",
    "home loan emi 18500", "rent 15000 by bank transfer", "atm withdrawal fee 21", "petrol 500", "salary 50000 came",
    "got interest of 1230 on my fixed deposit", "நகைக்கடன் வட்டி 3500 கட்டினேன்", "ATM charge 23 ரூபா", "முகப்புக்குப் போ",
    "shared the taxi 300", "family dinner 1200", "book fair 450", "school books 800", "member fee 500 for the club",
])
def test_everyday_entries_are_left_alone(text):
    plan = understand(text, TalkCtx(**{**CTX.__dict__, "loans": []}))
    assert plan is None, (text, plan)
