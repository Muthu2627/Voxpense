"""Voice replies for loans, payments, transfers, statements, books and sharing.

app/ai/money_talk.py decides what was said (a Plan); this module answers it:
    - a question: action "info" with the figures from the ledger and buttons (`links`)
    - something to save (a loan, a payment, a transfer, close / reopen / delete a loan):
      action "confirm", op "call": the app shows it, and on "yes" calls the API route in
      `call`; nothing is saved here
    - something with a detail missing, or that only a screen can do (a new book, an invite):
      action "control", intent "open": the screen opens, with what was said filled in
Every sentence is fixed text from W below, in English or Tamil, with amounts in words.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import loans as engine
from ..ai import templates as tpl
from ..ai.engine import AccountRef
from ..ai.money_talk import BookRef, LoanRef, Plan, TalkCtx
from ..deps import BookCtx
from ..ledger import balances_paise, card_state, resolve_period
from ..models import (
    Account,
    AccountType,
    AiRequest,
    AutoEntry,
    BookMember,
    EntryKind,
    LoanDirection,
    Role,
    Transaction,
    Transfer,
)
from ..schemas import AiIn, AiOut, LoanIn, VoiceCall, VoiceLink, rupees
from .loans import loan_out, matching_loan

W = {
    "en": {
        "lent": "Lend {amount} to {name} from {account}{terms}{date}?",
        "borrowed": "Borrow {amount} from {name} into {account}{terms}{date}?",
        "lent_existing": "Record that {name} owes you {amount}{terms}{date}? No money moves now.",
        "borrowed_existing": "Record that you owe {name} {amount}{terms}{date}? No money moves now.",
        "topup_lent": "Add {amount} to {name}'s loan, from {account}{date}? Its interest terms stay the same.",
        "topup_borrowed": "Add {amount} to the loan from {name}, into {account}{date}? Its interest terms stay the same.",
        "same_lent": "{name} already has an open loan on the same terms, owing {owed}. Add {amount} to it, from {account}?",
        "same_borrowed": "You already have an open loan from {name} on the same terms, owing {owed}. Add {amount} to it, into {account}?",
        "terms": " at {rate}% a {period}{kind}",
        "kind_compound": ", compound",
        "month": "month",
        "year": "year",
        "on_date": ", on {date}",
        "say_yes": " Say yes to save.",
        "done_lent": "Saved. You lent {amount} to {name}.",
        "done_borrowed": "Saved. You borrowed {amount} from {name}.",
        "done_topup": "Saved. Added {amount} to {name}.",
        "ask_direction": "Did you lend this money or borrow it? I've opened the loan form; choose there.",
        "ask_name": "Who is the loan with? I've opened the loan form with what you said.",
        "ask_amount": "How much? I've opened the loan form with what you said.",
        "pay_in": "{name} paid back {amount} into {account}{date}: {interest} interest and {principal} loan. Left after this: {left}.",
        "pay_out": "Pay back {amount} to {name} from {account}{date}: {interest} interest and {principal} loan. Left after this: {left}.",
        "pay_in_plain": "{name} paid back {amount} into {account}{date}. Left after this: {left}.",
        "pay_out_plain": "Pay back {amount} to {name} from {account}{date}. Left after this: {left}.",
        "pay_settles": " That settles the loan.",
        "done_pay": "Saved {amount} on {name}'s loan.",
        "pay_too_much": "{name}'s loan has only {owed} owed. I can't record more than that.",
        "pay_amount": "How much was paid? I've opened {name}'s loan; enter it there.",
        "which_loan": "Which loan is it? Tap one.",
        "no_loans_lent": "You have no open loan given to anyone. Add one?",
        "no_loans_borrowed": "You have no open loan you took. Add one?",
        "no_loans": "You have no open loans yet. Say, for example, 'lent 5000 to Ravi'.",
        "closed_loan": "{name}'s loan is closed. Reopen it first.",
        "close": "Close {name}'s loan? {owed} is still owed; it will be written off as {effect}.",
        "close_zero": "Close {name}'s loan?",
        "effect_lent": "an expense",
        "effect_borrowed": "income",
        "done_close": "Closed {name}'s loan.",
        "reopen": "Reopen {name}'s loan? The write-off is removed and interest goes on.",
        "done_reopen": "Reopened {name}'s loan.",
        "not_written_off": "{name}'s loan isn't written off, so there is nothing to reopen.",
        "delete": "Delete {name}'s loan with all its payments and interest? This can't be undone.",
        "done_delete": "Deleted {name}'s loan.",
        "edit_rate": "Change {name}'s interest to {rate}% a {period}{kind}? All its interest is worked out again.",
        "done_edit": "Changed {name}'s loan.",
        "edit_open": "I've opened {name}'s loan for editing.",
        "not_yours": "Someone else added this loan, so only they or an owner can change it.",
        "owed_lent": "{name} owes you {total}: {principal} loan and {interest} interest.",
        "owed_borrowed": "You owe {name} {total}: {principal} loan and {interest} interest.",
        "owed_plain_lent": "{name} owes you {total}.",
        "owed_plain_borrowed": "You owe {name} {total}.",
        "settled": "{name}'s loan is settled; nothing is owed.",
        "written_off": "{name}'s loan was closed and written off.",
        "due_on": " It is due on {date}.",
        "overdue": " It was due on {date}, {days} days ago.",
        "no_due": "{name}'s loan has no due date.",
        "due_only": "{name}'s loan is due on {date}.",
        "interest_loan": "Interest on {name}'s loan so far: {total}. Not paid yet: {unpaid}.",
        "no_interest_loan": "{name}'s loan has no interest.",
        "repaid_loan": "{name} has paid back {amount} so far.",
        "repaid_loan_borrowed": "You have paid {name} back {amount} so far.",
        "given_loan": "You lent {name} {amount} in all.",
        "given_loan_borrowed": "You borrowed {amount} from {name} in all.",
        "summary": "People owe you {lent} on {n_lent} loans, and you owe {borrowed} on {n_borrowed} loans.",
        "summary_lent": "People owe you {lent} on {n_lent} loans.",
        "summary_borrowed": "You owe {borrowed} on {n_borrowed} loans.",
        "interest_paid": "You have paid {amount} interest on loans{period}.",
        "interest_got": "You have received {amount} interest on loans{period}.",
        "interest_all": "Loan interest{period}: {got} received and {paid} paid.",
        "count": "You have {n} open loans: {n_lent} given and {n_borrowed} taken.",
        "overdue_list": "{n} loans are overdue: {names}.",
        "no_overdue": "No loan is overdue.",
        "due_list": "Coming due: {items}.",
        "no_due_list": "None of your open loans has a due date.",
        "given_all": "You have lent {lent} in all and borrowed {borrowed} in all.",
        "repaid_all": "You have received {got} back on loans and paid back {paid}.",
        "so_far": "",
        "this_month": " this month",
        "last_month": " last month",
        "loan_list": "Your open loans: {items}.",
        "transfer": "Move {amount} from {from_} to {to}{date}?",
        "done_transfer": "Moved {amount} from {from_} to {to}.",
        "transfer_open": "I've opened the transfer form with what you said; choose the accounts there.",
        "transfers": "{count} transfers{period}, {amount} in all.",
        "no_transfers": "No transfers{period}.",
        "statement": "{name}: balance {balance}. {period_words}: {money_in} in, {money_out} out.",
        "statement_loan": "{name}: {owed} owed. Its statement is open below.",
        "statement_which": "Which account? Tap one to see its statement.",
        "net_worth": "Your net worth is {total}: {have} in your accounts, {get} people owe you, and {owe} you owe.",
        "card_due": "{name}: {amount} due on {date}.",
        "card_overdue": "{name}: {amount} was due on {date}.",
        "no_card_due": "No card bill is due.",
        "book_which": "You're in {name}, as {role}.",
        "book_which_shared": "You're in {name}, as {role}. {n} people share it.",
        "book_list": "You have {n} books: {names}.",
        "book_switch_which": "Which book? Tap one.",
        "book_switched": "Switching to {name}.",
        "book_already": "You're already in {name}.",
        "book_new": "I've opened Books. Type the new book's name there.",
        "book_manage": "I've opened Books; rename or delete it there.",
        "family_manage": "I've opened Family; change roles or remove people there.",
        "leave": "I've opened Books; you can leave a shared book there.",
        "share": "I've opened Family. Make an invite link and send it to them; they join with it.",
        "share_not_owner": "Only an owner can invite people. Ask the owner of {name}.",
        "members": "{n} people in {name}: {items}.",
        "role_OWNER": "an owner",
        "role_MEMBER": "a member",
        "role_VIEWER": "a viewer",
        "my_role_OWNER": "You're an owner of {name}: you can add and change anything, and invite people.",
        "my_role_MEMBER": "You're a member of {name}: you can add entries and change the ones you added.",
        "my_role_VIEWER": "You're a viewer of {name}: you can see everything and ask questions, but not add or change.",
        "roles_help": "An owner can do everything and invite people. A member adds entries and changes their own. A viewer only looks and asks.",
        "help_loans": "Each loan is an account. Say 'lent 5000 to Ravi at 2% a month', 'Ravi paid back 2000', 'how much does Ravi owe', or 'close Ravi's loan'.",
        "open": "Opening it.",
        "unsupported": "Voxpense can't do that yet.",
        "open_loans": "Loans",
        "open_loan": "Open {name}",
        "open_new_loan": "Add a loan",
        "open_statement": "Statement",
        "open_books": "Books",
        "open_family": "Family",
        "open_transfer": "Move money",
        "open_accounts": "Accounts",
        "today": "",
    },
    "ta": {
        "lent": "{account} கணக்கிலிருந்து {name}க்கு {amount} கடன் கொடுத்ததாகப் பதியவா{terms}{date}?",
        "borrowed": "{name}இடம் {amount} கடன் வாங்கி {account} கணக்கில் வந்ததாகப் பதியவா{terms}{date}?",
        "lent_existing": "{name} உங்களுக்கு {amount} தர வேண்டும் எனப் பதியவா{terms}{date}? இப்போது பணம் நகராது.",
        "borrowed_existing": "நீங்கள் {name}க்கு {amount} தர வேண்டும் எனப் பதியவா{terms}{date}? இப்போது பணம் நகராது.",
        "topup_lent": "{name} கடனில் {amount} சேர்க்கவா, {account} கணக்கிலிருந்து{date}? வட்டி விதிமுறைகள் மாறாது.",
        "topup_borrowed": "{name}இடம் வாங்கிய கடனில் {amount} சேர்க்கவா, {account} கணக்கில்{date}? வட்டி விதிமுறைகள் மாறாது.",
        "same_lent": "{name} உடன் இதே விதிமுறைகளில் ஒரு கடன் ஏற்கனவே உள்ளது, நிலுவை {owed}. அதில் {amount} சேர்க்கவா, {account} கணக்கிலிருந்து?",
        "same_borrowed": "{name}இடம் இதே விதிமுறைகளில் ஒரு கடன் ஏற்கனவே உள்ளது, நிலுவை {owed}. அதில் {amount} சேர்க்கவா, {account} கணக்கில்?",
        "terms": ", {period} {rate}% {kind}வட்டியில்",
        "kind_compound": "கூட்டு ",
        "month": "மாதம்",
        "year": "ஆண்டுக்கு",
        "on_date": ", {date} அன்று",
        "say_yes": " சேமிக்க ஆம் என்று சொல்லுங்கள்.",
        "done_lent": "சேமிக்கப்பட்டது. {name}க்கு {amount} கடன் கொடுத்தீர்கள்.",
        "done_borrowed": "சேமிக்கப்பட்டது. {name}இடம் {amount} கடன் வாங்கினீர்கள்.",
        "done_topup": "சேமிக்கப்பட்டது. {name} கடனில் {amount} சேர்க்கப்பட்டது.",
        "ask_direction": "இந்தப் பணத்தைக் கடனாகக் கொடுத்தீர்களா, வாங்கினீர்களா? கடன் படிவத்தைத் திறந்துள்ளேன்; அங்கே தேர்ந்தெடுங்கள்.",
        "ask_name": "யாருடன் இந்தக் கடன்? நீங்கள் சொன்னதுடன் கடன் படிவத்தைத் திறந்துள்ளேன்.",
        "ask_amount": "எவ்வளவு? நீங்கள் சொன்னதுடன் கடன் படிவத்தைத் திறந்துள்ளேன்.",
        "pay_in": "{name} {amount} திருப்பிக் கொடுத்தார், {account} கணக்கில்{date}: வட்டி {interest}, கடன் {principal}. இதற்குப் பின் மீதம் {left}.",
        "pay_out": "{name}க்கு {amount} திருப்பிக் கொடுக்கவா, {account} கணக்கிலிருந்து{date}: வட்டி {interest}, கடன் {principal}. இதற்குப் பின் மீதம் {left}.",
        "pay_in_plain": "{name} {amount} திருப்பிக் கொடுத்தார், {account} கணக்கில்{date}. இதற்குப் பின் மீதம் {left}.",
        "pay_out_plain": "{name}க்கு {amount} திருப்பிக் கொடுக்கவா, {account} கணக்கிலிருந்து{date}. இதற்குப் பின் மீதம் {left}.",
        "pay_settles": " இதோடு கடன் முடிகிறது.",
        "done_pay": "{name} கடனில் {amount} சேமிக்கப்பட்டது.",
        "pay_too_much": "{name} கடனில் நிலுவை {owed} மட்டுமே. அதற்கு மேல் பதிய முடியாது.",
        "pay_amount": "எவ்வளவு செலுத்தப்பட்டது? {name} கடனைத் திறந்துள்ளேன்; அங்கே உள்ளிடுங்கள்.",
        "which_loan": "எந்தக் கடன்? ஒன்றைத் தொடுங்கள்.",
        "no_loans_lent": "நீங்கள் யாருக்கும் கொடுத்த திறந்த கடன் இல்லை. ஒன்றைச் சேர்க்கவா?",
        "no_loans_borrowed": "நீங்கள் வாங்கிய திறந்த கடன் இல்லை. ஒன்றைச் சேர்க்கவா?",
        "no_loans": "இன்னும் திறந்த கடன்கள் இல்லை. உதாரணமாக, 'ரவிக்கு 5000 கடன் கொடுத்தேன்' என்று சொல்லுங்கள்.",
        "closed_loan": "{name} கடன் மூடப்பட்டுள்ளது. முதலில் மீண்டும் திறக்கவும்.",
        "close": "{name} கடனை மூடவா? இன்னும் {owed} நிலுவை உள்ளது; அது {effect} தள்ளுபடியாகும்.",
        "close_zero": "{name} கடனை மூடவா?",
        "effect_lent": "செலவாக",
        "effect_borrowed": "வருமானமாக",
        "done_close": "{name} கடன் மூடப்பட்டது.",
        "reopen": "{name} கடனை மீண்டும் திறக்கவா? தள்ளுபடி நீங்கும், வட்டி தொடரும்.",
        "done_reopen": "{name} கடன் மீண்டும் திறக்கப்பட்டது.",
        "not_written_off": "{name} கடன் தள்ளுபடி செய்யப்படவில்லை; திறக்க எதுவும் இல்லை.",
        "delete": "{name} கடனை அதன் எல்லாக் கட்டணங்கள், வட்டியுடன் நீக்கவா? இதைத் திரும்பப் பெற முடியாது.",
        "done_delete": "{name} கடன் நீக்கப்பட்டது.",
        "edit_rate": "{name} கடனின் வட்டியை {period} {rate}% {kind}ஆக மாற்றவா? எல்லா வட்டியும் மீண்டும் கணக்கிடப்படும்.",
        "done_edit": "{name} கடன் மாற்றப்பட்டது.",
        "edit_open": "{name} கடனைத் திருத்தத் திறந்துள்ளேன்.",
        "not_yours": "இந்தக் கடனை வேறொருவர் சேர்த்தார்; அவரோ உரிமையாளரோ மட்டுமே மாற்ற முடியும்.",
        "owed_lent": "{name} உங்களுக்கு {total} தர வேண்டும்: கடன் {principal}, வட்டி {interest}.",
        "owed_borrowed": "நீங்கள் {name}க்கு {total} தர வேண்டும்: கடன் {principal}, வட்டி {interest}.",
        "owed_plain_lent": "{name} உங்களுக்கு {total} தர வேண்டும்.",
        "owed_plain_borrowed": "நீங்கள் {name}க்கு {total} தர வேண்டும்.",
        "settled": "{name} கடன் முடிந்தது; நிலுவை இல்லை.",
        "written_off": "{name} கடன் மூடப்பட்டு தள்ளுபடி செய்யப்பட்டது.",
        "due_on": " கடைசி தேதி {date}.",
        "overdue": " கடைசி தேதி {date}, {days} நாட்கள் கடந்துவிட்டன.",
        "no_due": "{name} கடனுக்குக் கடைசி தேதி இல்லை.",
        "due_only": "{name} கடனின் கடைசி தேதி {date}.",
        "interest_loan": "{name} கடனில் இதுவரை வட்டி {total}. இன்னும் செலுத்தாதது {unpaid}.",
        "no_interest_loan": "{name} கடனுக்கு வட்டி இல்லை.",
        "repaid_loan": "{name} இதுவரை {amount} திருப்பிக் கொடுத்துள்ளார்.",
        "repaid_loan_borrowed": "நீங்கள் இதுவரை {name}க்கு {amount} திருப்பிக் கொடுத்துள்ளீர்கள்.",
        "given_loan": "நீங்கள் மொத்தம் {name}க்கு {amount} கடன் கொடுத்துள்ளீர்கள்.",
        "given_loan_borrowed": "நீங்கள் மொத்தம் {name}இடம் {amount} கடன் வாங்கியுள்ளீர்கள்.",
        "summary": "{n_lent} கடன்களில் மற்றவர்கள் உங்களுக்கு {lent} தர வேண்டும்; {n_borrowed} கடன்களில் நீங்கள் {borrowed} தர வேண்டும்.",
        "summary_lent": "{n_lent} கடன்களில் மற்றவர்கள் உங்களுக்கு {lent} தர வேண்டும்.",
        "summary_borrowed": "{n_borrowed} கடன்களில் நீங்கள் {borrowed} தர வேண்டும்.",
        "interest_paid": "கடன்களுக்கு{period} நீங்கள் {amount} வட்டி கட்டியுள்ளீர்கள்.",
        "interest_got": "கடன்களிலிருந்து{period} உங்களுக்கு {amount} வட்டி வந்துள்ளது.",
        "interest_all": "கடன் வட்டி{period}: வந்தது {got}, கட்டியது {paid}.",
        "count": "உங்களிடம் {n} திறந்த கடன்கள்: கொடுத்தது {n_lent}, வாங்கியது {n_borrowed}.",
        "overdue_list": "{n} கடன்கள் தவணை கடந்துவிட்டன: {names}.",
        "no_overdue": "எந்தக் கடனும் தவணை கடக்கவில்லை.",
        "due_list": "வரவிருக்கும் கடைசி தேதிகள்: {items}.",
        "no_due_list": "திறந்த கடன்கள் எதற்கும் கடைசி தேதி இல்லை.",
        "given_all": "நீங்கள் மொத்தம் {lent} கடன் கொடுத்துள்ளீர்கள், {borrowed} கடன் வாங்கியுள்ளீர்கள்.",
        "repaid_all": "கடன்களில் உங்களுக்கு {got} திரும்ப வந்துள்ளது, நீங்கள் {paid} திருப்பிக் கொடுத்துள்ளீர்கள்.",
        "so_far": "",
        "this_month": " இந்த மாதம்",
        "last_month": " போன மாதம்",
        "loan_list": "உங்கள் திறந்த கடன்கள்: {items}.",
        "transfer": "{from_} கணக்கிலிருந்து {to} கணக்குக்கு {amount} மாற்றவா{date}?",
        "done_transfer": "{from_} கணக்கிலிருந்து {to} கணக்குக்கு {amount} மாற்றப்பட்டது.",
        "transfer_open": "நீங்கள் சொன்னதுடன் பணப் பரிமாற்றப் படிவத்தைத் திறந்துள்ளேன்; அங்கே கணக்குகளைத் தேர்ந்தெடுங்கள்.",
        "transfers": "{period} {count} பரிமாற்றங்கள், மொத்தம் {amount}.",
        "no_transfers": "{period} பரிமாற்றங்கள் இல்லை.",
        "statement": "{name}: இருப்பு {balance}. {period_words}: வரவு {money_in}, செலவு {money_out}.",
        "statement_loan": "{name}: நிலுவை {owed}. அதன் அறிக்கை கீழே திறந்துள்ளது.",
        "statement_which": "எந்தக் கணக்கு? அறிக்கையைப் பார்க்க ஒன்றைத் தொடுங்கள்.",
        "net_worth": "உங்கள் நிகர மதிப்பு {total}: கணக்குகளில் {have}, மற்றவர்கள் தர வேண்டியது {get}, நீங்கள் தர வேண்டியது {owe}.",
        "card_due": "{name}: {amount} கட்ட வேண்டும், கடைசி தேதி {date}.",
        "card_overdue": "{name}: {amount} {date} அன்றே கட்டியிருக்க வேண்டும்.",
        "no_card_due": "கார்டு பில் எதுவும் நிலுவையில் இல்லை.",
        "book_which": "நீங்கள் {name} புத்தகத்தில் இருக்கிறீர்கள், {role}.",
        "book_which_shared": "நீங்கள் {name} புத்தகத்தில் இருக்கிறீர்கள், {role}. {n} பேர் இதைப் பகிர்கிறார்கள்.",
        "book_list": "உங்களிடம் {n} புத்தகங்கள்: {names}.",
        "book_switch_which": "எந்தப் புத்தகம்? ஒன்றைத் தொடுங்கள்.",
        "book_switched": "{name} புத்தகத்துக்கு மாறுகிறேன்.",
        "book_already": "நீங்கள் ஏற்கனவே {name} புத்தகத்தில் இருக்கிறீர்கள்.",
        "book_new": "புத்தகங்கள் பக்கத்தைத் திறந்துள்ளேன். புதிய புத்தகத்தின் பெயரை அங்கே உள்ளிடுங்கள்.",
        "book_manage": "புத்தகங்கள் பக்கத்தைத் திறந்துள்ளேன்; அங்கே பெயர் மாற்றலாம் அல்லது நீக்கலாம்.",
        "family_manage": "குடும்பம் பக்கத்தைத் திறந்துள்ளேன்; அங்கே பங்குகளை மாற்றலாம் அல்லது நீக்கலாம்.",
        "leave": "புத்தகங்கள் பக்கத்தைத் திறந்துள்ளேன்; பகிர்ந்த புத்தகத்திலிருந்து அங்கே வெளியேறலாம்.",
        "share": "குடும்பம் பக்கத்தைத் திறந்துள்ளேன். அழைப்பு இணைப்பை உருவாக்கி அனுப்புங்கள்; அதன் மூலம் அவர்கள் சேரலாம்.",
        "share_not_owner": "உரிமையாளர் மட்டுமே அழைக்க முடியும். {name} புத்தகத்தின் உரிமையாளரிடம் கேளுங்கள்.",
        "members": "{name} புத்தகத்தில் {n} பேர்: {items}.",
        "role_OWNER": "உரிமையாளர்",
        "role_MEMBER": "உறுப்பினர்",
        "role_VIEWER": "பார்வையாளர்",
        "my_role_OWNER": "நீங்கள் {name} புத்தகத்தின் உரிமையாளர்: எதையும் சேர்க்கலாம், மாற்றலாம், மற்றவர்களை அழைக்கலாம்.",
        "my_role_MEMBER": "நீங்கள் {name} புத்தகத்தின் உறுப்பினர்: பதிவுகளைச் சேர்க்கலாம், நீங்கள் சேர்த்தவற்றை மாற்றலாம்.",
        "my_role_VIEWER": "நீங்கள் {name} புத்தகத்தின் பார்வையாளர்: எல்லாவற்றையும் பார்க்கலாம், கேள்வி கேட்கலாம்; சேர்க்கவோ மாற்றவோ முடியாது.",
        "roles_help": "உரிமையாளர் எல்லாம் செய்யலாம், மற்றவர்களை அழைக்கலாம். உறுப்பினர் பதிவுகளைச் சேர்த்து தன்னுடையதை மாற்றலாம். பார்வையாளர் பார்க்கவும் கேட்கவும் மட்டுமே.",
        "help_loans": "ஒவ்வொரு கடனும் ஒரு கணக்கு. 'ரவிக்கு 5000 கடன் கொடுத்தேன் மாதம் 2% வட்டி', 'ரவி 2000 திருப்பி கொடுத்தான்', 'ரவி எவ்வளவு தரணும்', 'ரவி கடனை மூடு' என்று சொல்லலாம்.",
        "open": "திறக்கிறேன்.",
        "unsupported": "Voxpense-ல் இது இன்னும் இல்லை.",
        "open_loans": "கடன்கள்",
        "open_loan": "{name} திற",
        "open_new_loan": "கடன் சேர்",
        "open_statement": "அறிக்கை",
        "open_books": "புத்தகங்கள்",
        "open_family": "குடும்பம்",
        "open_transfer": "பணம் மாற்று",
        "open_accounts": "கணக்குகள்",
        "today": "",
    },
}


def w(key: str, lang: str, **params) -> str:
    table = W.get(lang, W["en"])
    return table.get(key, W["en"][key]).format(**params)


def talk_context(db: Session, body: AiIn, who: BookCtx, today: date, accounts: list[AccountRef]) -> TalkCtx:
    loans = db.scalars(select(Account).where(Account.type == AccountType.LOAN).order_by(Account.id)).all()
    books = [BookRef(m.book.id, m.book.name) for m in db.scalars(select(BookMember).where(BookMember.user_id == who.user.id)).all()]
    return TalkCtx(
        today=today,
        lang=body.lang,
        accounts=accounts,
        loans=[LoanRef(a.id, a.name, engine.direction(a).value, a.is_closed) for a in loans],
        books=books,
        book_id=who.book.id,
        default_account_id=next((a.id for a in accounts if a.is_default), accounts[0].id if accounts else None),
    )


class Reply:
    """Builds the AiOut for one Plan."""

    WRITES = {"loan_new", "loan_pay", "loan_close", "loan_reopen", "loan_delete", "loan_edit", "transfer"}

    def __init__(self, db: Session, req: AiRequest, body: AiIn, who: BookCtx, ctx: TalkCtx, engine_name: str):
        self.db, self.req, self.body, self.who, self.ctx = db, req, body, who, ctx
        self.lang = body.lang
        self.engine = engine_name

    # --- small helpers ---------------------------------------------------------------------

    def say(self, paise_or_rupees: float, paise: bool = True) -> str:
        value = rupees(paise_or_rupees) if paise else paise_or_rupees
        return tpl.say_amount(value, self.lang)

    def when(self, iso: str | None) -> str:
        if not iso:
            return ""
        d = date.fromisoformat(iso)
        if d == self.ctx.today:
            return ""
        return w("on_date", self.lang, date=tpl.say_date(d, self.ctx.today, self.lang))

    def day(self, d: date) -> str:
        return tpl.say_full_date(d, self.lang)

    def out(self, action: str, text: str, **kw) -> AiOut:
        return AiOut(action=action, request_id=self.req.id, engine=self.engine, speak_text=text, **kw)

    def info(self, text: str, links: list[VoiceLink] | None = None) -> AiOut:
        self.req.action = self.req.action or "question"
        from ..models import RequestOutcome

        self.req.outcome = RequestOutcome.ANSWERED
        return self.out("info", text, links=links or [])

    def open(self, path: str, text: str, prefill: dict | None = None) -> AiOut:
        self.req.action = self.req.action or "open"
        return self.out("control", text, intent="open", target=path, prefill=prefill)

    def confirm(self, text: str, call: VoiceCall) -> AiOut:
        self.req.action = "create"
        return self.out("confirm", text + w("say_yes", self.lang), op="call", call=call)

    def refused(self, code: str, text: str) -> AiOut:
        self.req.action = self.req.action or "unknown"
        return self.out("error", text, error_code=code)

    def account_name(self, account_id: int | None) -> str:
        account = self.db.get(Account, account_id) if account_id else None
        return tpl.name_of(account, self.lang) if account else ""

    def money_account(self, said: int | None) -> int | None:
        return said or self.ctx.default_account_id

    def loan(self, loan_id: int | None) -> Account | None:
        account = self.db.get(Account, loan_id) if loan_id else None
        return account if account is not None and account.is_loan else None

    def loan_link(self, account: Account) -> VoiceLink:
        return VoiceLink(label=w("open_loan", self.lang, name=account.name), to=f"/accounts/loans/{account.id}")

    def loans_link(self) -> VoiceLink:
        return VoiceLink(label=w("open_loans", self.lang), to="/accounts/loans")

    def pick_loan(self, direction: str | None) -> AiOut:
        rows = [a for a in self.db.scalars(select(Account).where(Account.type == AccountType.LOAN)).all() if not a.is_closed]
        if direction:
            rows = [a for a in rows if engine.direction(a).value == direction]
        if not rows:
            key = {"LENT": "no_loans_lent", "BORROWED": "no_loans_borrowed"}.get(direction or "", "no_loans")
            return self.info(w(key, self.lang), [VoiceLink(label=w("open_new_loan", self.lang), to="/accounts/loans/new")])
        return self.info(w("which_loan", self.lang), [self.loan_link(a) for a in rows[:8]])

    def may_change(self, account: Account) -> bool:
        return self.who.may_change(account.created_by)

    # --- the plan ---------------------------------------------------------------------------

    def answer(self, plan: Plan) -> AiOut:
        if plan.kind in self.WRITES and not self.who.can_write:
            return self.refused("read_only", tpl.t("read_only", self.lang))
        return getattr(self, f"_{plan.kind}")(**plan.args)

    # loans ----------------------------------------------------------------------------------

    def _terms(self, rate, rate_period, interest_kind) -> str:
        if not rate:
            return ""
        return w("terms", self.lang, rate=f"{rate:g}", period=w("year" if rate_period == "YEAR" else "month", self.lang),
                 kind=w("kind_compound", self.lang) if interest_kind == "COMPOUND" else "")

    def _loan_new(self, amount=None, account_id=None, date=None, direction=None, name=None, loan_id=None,
                  rate=None, rate_period="MONTH", interest_kind="SIMPLE") -> AiOut:
        prefill = {k: v for k, v in dict(direction=direction, name=name, amount=amount, rate=rate, rate_period=rate_period,
                                         interest_kind=interest_kind, date=date, account_id=account_id,
                                         loan_account_id=loan_id).items() if v not in (None, "")}
        if direction is None:
            return self.open("/accounts/loans/new", w("ask_direction", self.lang), prefill)
        if not name and loan_id is None:
            return self.open("/accounts/loans/new", w("ask_name", self.lang), prefill)
        if not amount:
            return self.open("/accounts/loans/new", w("ask_amount", self.lang), prefill)
        money = self.money_account(account_id)
        lent = direction == "LENT"
        existing = self.loan(loan_id)
        body = {"direction": direction, "name": existing.name if existing else name, "amount": amount,
                "date": date or self.ctx.today.isoformat(), "account_id": money}
        params = dict(amount=self.say(amount, paise=False), name=existing.name if existing else name,
                      account=self.account_name(money), date=self.when(date))
        if existing is None:
            body.update(rate=rate or 0, rate_period=rate_period, interest_kind=interest_kind)
            try:
                same = matching_loan(self.db, LoanIn(**{**body, "date": self.ctx.today}))
            except Exception:  # noqa: BLE001 - a bad value: let the save report it
                same = None
            if same is not None:
                existing = same
                text = w("same_lent" if lent else "same_borrowed", self.lang, **{**params, "name": same.name},
                         owed=self.say(engine.state(self.db, same).owed))
                body = {**body, "loan_account_id": same.id, "name": same.name}
                return self.confirm(text, VoiceCall(method="POST", path="/loans", body=body, open="/accounts/loans/{id}",
                                                    done_text=w("done_topup", self.lang, amount=params["amount"], name=same.name)))
            text = w("lent" if lent else "borrowed", self.lang, **params,
                     terms=self._terms(rate, rate_period, interest_kind))
            done = w("done_lent" if lent else "done_borrowed", self.lang, amount=params["amount"], name=name)
            return self.confirm(text, VoiceCall(method="POST", path="/loans", body=body, open="/accounts/loans/{id}", done_text=done))
        if existing.close_kind is not None and existing.close_kind.value == "WRITTEN_OFF":
            return self.info(w("closed_loan", self.lang, name=existing.name), [self.loan_link(existing)])
        body = {**body, "loan_account_id": existing.id}
        text = w("topup_lent" if lent else "topup_borrowed", self.lang, **params)
        return self.confirm(text, VoiceCall(method="POST", path="/loans", body=body, open="/accounts/loans/{id}",
                                            done_text=w("done_topup", self.lang, amount=params["amount"], name=existing.name)))

    def _loan_pay(self, amount=None, account_id=None, date=None, loan_id=None, direction=None) -> AiOut:
        account = self.loan(loan_id)
        if account is None:
            return self.pick_loan(direction)
        if account.close_kind is not None and account.close_kind.value == "WRITTEN_OFF":
            return self.info(w("closed_loan", self.lang, name=account.name), [self.loan_link(account)])
        if not amount:
            return self.open(f"/accounts/loans/{account.id}", w("pay_amount", self.lang, name=account.name),
                             {"kind": "PAYMENT", "account_id": account_id, "date": date})
        day = __import__("datetime").date.fromisoformat(date) if date else self.ctx.today
        events = [e for e in engine.events_of(self.db, account) if e.day <= day]
        try:
            before = engine.run(engine.terms_of(account), events + [engine.Event(day, 0, None, 10**9)], day)
        except engine.LoanProblem:
            before = engine.Result()
        pay = round(amount * 100)
        if pay > before.owed:
            return self.info(w("pay_too_much", self.lang, name=account.name, owed=self.say(before.owed)), [self.loan_link(account)])
        interest = min(pay, before.unpaid)
        principal = pay - interest
        left = before.owed - pay
        money = self.money_account(account_id)
        lent = engine.direction(account) == LoanDirection.LENT
        params = dict(name=account.name, amount=self.say(amount, paise=False), account=self.account_name(money),
                      date=self.when(date), left=self.say(left))
        if interest:
            text = w("pay_in" if lent else "pay_out", self.lang, **params, interest=self.say(interest), principal=self.say(principal))
        else:
            text = w("pay_in_plain" if lent else "pay_out_plain", self.lang, **params)
        if left == 0:
            text += w("pay_settles", self.lang)
        body = {"amount": amount, "account_id": money, "date": day.isoformat(), "kind": "PAYMENT"}
        return self.confirm(text, VoiceCall(method="POST", path=f"/loans/{account.id}/payments", body=body,
                                            open=f"/accounts/loans/{account.id}",
                                            done_text=w("done_pay", self.lang, amount=params["amount"], name=account.name)))

    def _loan_close(self, loan_id=None) -> AiOut:
        account = self.loan(loan_id)
        if account is None:
            return self.pick_loan(None)
        if not self.may_change(account):
            return self.refused("not_your_entry", w("not_yours", self.lang))
        now = engine.state(self.db, account)
        owed = now.owed + now.pending
        lent = engine.direction(account) == LoanDirection.LENT
        text = w("close", self.lang, name=account.name, owed=self.say(owed),
                 effect=w("effect_lent" if lent else "effect_borrowed", self.lang)) if owed else w("close_zero", self.lang, name=account.name)
        return self.confirm(text, VoiceCall(method="POST", path=f"/loans/{account.id}/close", body={"date": self.ctx.today.isoformat()},
                                            open=f"/accounts/loans/{account.id}", done_text=w("done_close", self.lang, name=account.name)))

    def _loan_reopen(self, loan_id=None) -> AiOut:
        account = self.loan(loan_id)
        if account is None:
            closed = [a for a in self.db.scalars(select(Account).where(Account.type == AccountType.LOAN)).all()
                      if a.close_kind is not None and a.close_kind.value == "WRITTEN_OFF"]
            if not closed:
                return self.info(w("no_loans", self.lang), [self.loans_link()])
            return self.info(w("which_loan", self.lang), [self.loan_link(a) for a in closed[:8]])
        if account.close_kind is None or account.close_kind.value != "WRITTEN_OFF":
            return self.info(w("not_written_off", self.lang, name=account.name), [self.loan_link(account)])
        if not self.may_change(account):
            return self.refused("not_your_entry", w("not_yours", self.lang))
        return self.confirm(w("reopen", self.lang, name=account.name),
                            VoiceCall(method="POST", path=f"/loans/{account.id}/reopen", open=f"/accounts/loans/{account.id}",
                                      done_text=w("done_reopen", self.lang, name=account.name)))

    def _loan_delete(self, loan_id=None) -> AiOut:
        account = self.loan(loan_id)
        if account is None:
            return self.pick_loan(None)
        if not self.may_change(account):
            return self.refused("not_your_entry", w("not_yours", self.lang))
        return self.confirm(w("delete", self.lang, name=account.name),
                            VoiceCall(method="DELETE", path=f"/loans/{account.id}", open="/accounts/loans",
                                      done_text=w("done_delete", self.lang, name=account.name)))

    def _loan_edit(self, loan_id=None, rate=None, rate_period="MONTH", interest_kind="SIMPLE") -> AiOut:
        account = self.loan(loan_id)
        if account is None:
            return self.pick_loan(None)
        if not self.may_change(account):
            return self.refused("not_your_entry", w("not_yours", self.lang))
        if rate is None:
            return self.open(f"/accounts/loans/{account.id}/edit", w("edit_open", self.lang, name=account.name))
        body = {"name": account.name, "rate": rate, "rate_period": rate_period, "interest_kind": interest_kind,
                "interest_day": account.interest_day, "due_date": account.loan_due.isoformat() if account.loan_due else None,
                "note": account.note or ""}
        text = w("edit_rate", self.lang, name=account.name, rate=f"{rate:g}",
                 period=w("year" if rate_period == "YEAR" else "month", self.lang),
                 kind=w("kind_compound", self.lang) if interest_kind == "COMPOUND" else "")
        return self.confirm(text, VoiceCall(method="PUT", path=f"/loans/{account.id}", body=body, open=f"/accounts/loans/{account.id}",
                                            done_text=w("done_edit", self.lang, name=account.name)))

    def _loan_query(self, loan_id=None, metric="owed", direction=None, period="all") -> AiOut:
        account = self.loan(loan_id)
        if account is None:
            return self._loans_summary(metric=metric, direction=direction, period=period)
        out = loan_out(self.db, account)
        lent = out.direction == LoanDirection.LENT
        name = account.name
        links = [self.loan_link(account)]
        if metric in ("owed", "overdue", "count", "given") and metric != "given":
            if out.closed:
                return self.info(w("written_off" if out.close_kind and out.close_kind.value == "WRITTEN_OFF" else "settled",
                                   self.lang, name=name), links)
            total = round(out.total_due * 100)
            interest = round((out.interest_unpaid + out.interest_pending) * 100)
            key = ("owed_lent" if lent else "owed_borrowed") if interest else ("owed_plain_lent" if lent else "owed_plain_borrowed")
            text = w(key, self.lang, name=name, total=self.say(total), principal=self.say(round(out.principal * 100)),
                     interest=self.say(interest))
            if out.overdue:
                text += w("overdue", self.lang, date=self.day(out.due_date), days=out.days_overdue)
            elif out.due_date:
                text += w("due_on", self.lang, date=self.day(out.due_date))
            return self.info(text, links)
        if metric == "due_date":
            if not out.due_date:
                return self.info(w("no_due", self.lang, name=name), links)
            text = w("due_only", self.lang, name=name, date=self.day(out.due_date))
            if out.overdue:
                text += w("overdue", self.lang, date=self.day(out.due_date), days=out.days_overdue)
            return self.info(text, links)
        if metric in ("interest_paid", "interest_got", "interest_all", "interest"):
            if not out.rate:
                return self.info(w("no_interest_loan", self.lang, name=name), links)
            total = round((out.interest_total + out.interest_pending) * 100)
            unpaid = round((out.interest_unpaid + out.interest_pending) * 100)
            return self.info(w("interest_loan", self.lang, name=name, total=self.say(total), unpaid=self.say(unpaid)), links)
        if metric == "repaid":
            return self.info(w("repaid_loan" if lent else "repaid_loan_borrowed", self.lang, name=name,
                               amount=self.say(round(out.repaid_total * 100))), links)
        if metric == "given":
            return self.info(w("given_loan" if lent else "given_loan_borrowed", self.lang, name=name,
                               amount=self.say(round(out.given_total * 100))), links)
        return self._loan_query(loan_id, "owed", direction, period)

    def _open_loans(self) -> list[Account]:
        return [a for a in self.db.scalars(select(Account).where(Account.type == AccountType.LOAN).order_by(Account.id)).all()
                if not a.is_closed]

    def _period_words(self, period: str) -> tuple[str, date | None, date | None]:
        today = self.ctx.today
        if period in ("month", "lastMonth"):
            start, end = resolve_period(period, today=today)
            return w("this_month" if period == "month" else "last_month", self.lang), start, end
        if period in ("year", "lastYear"):
            year = today.year if period == "year" else today.year - 1
            start, end = date(year, 1, 1), (today if period == "year" else date(year, 12, 31))
        elif period in (None, "", "all"):
            return w("so_far", self.lang), None, None
        else:
            start, end = resolve_period(period, today=today)
        return " " + tpl.say_range(start, end, today, self.lang), start, end

    def _interest_sum(self, kind: EntryKind, start, end) -> int:
        stmt = select(func.sum(Transaction.amount_paise)).select_from(Transaction).where(
            Transaction.auto == AutoEntry.INTEREST, Transaction.type == kind)
        if start is not None:
            stmt = stmt.where(Transaction.date >= start)
        if end is not None:
            stmt = stmt.where(Transaction.date <= end)
        rows = self.db.execute(stmt.execution_options(book_checked=False).add_columns(Transaction.id).group_by(Transaction.id)).all()
        return sum(int(r[0] or 0) for r in rows)

    def _loans_summary(self, loan_id=None, metric="owed", direction=None, period="all") -> AiOut:
        loans = self._open_loans()
        links = [self.loans_link()]
        states = {a.id: engine.state(self.db, a) for a in loans}
        lent = [a for a in loans if engine.direction(a) == LoanDirection.LENT]
        borrowed = [a for a in loans if engine.direction(a) != LoanDirection.LENT]
        owed = lambda rows: sum(states[a.id].owed + states[a.id].pending for a in rows)  # noqa: E731
        if metric in ("interest_paid", "interest_got", "interest_all", "interest"):
            words, start, end = self._period_words(period)
            got = self._interest_sum(EntryKind.INCOME, start, end)
            paid = self._interest_sum(EntryKind.EXPENSE, start, end)
            if metric == "interest_paid":
                return self.info(w("interest_paid", self.lang, amount=self.say(paid), period=words), links)
            if metric == "interest_got":
                return self.info(w("interest_got", self.lang, amount=self.say(got), period=words), links)
            return self.info(w("interest_all", self.lang, got=self.say(got), paid=self.say(paid), period=words), links)
        if not loans:
            return self.info(w("no_loans", self.lang), [VoiceLink(label=w("open_new_loan", self.lang), to="/accounts/loans/new")])
        if metric == "count":
            return self.info(w("count", self.lang, n=len(loans), n_lent=len(lent), n_borrowed=len(borrowed)), links)
        if metric == "overdue":
            late = [a for a in loans if states[a.id].overdue]
            if not late:
                return self.info(w("no_overdue", self.lang), links)
            return self.info(w("overdue_list", self.lang, n=len(late), names=tpl.join_options([a.name for a in late], self.lang)),
                             [self.loan_link(a) for a in late[:6]])
        if metric == "due_date":
            due = sorted((a for a in loans if a.loan_due), key=lambda a: a.loan_due)
            if not due:
                return self.info(w("no_due_list", self.lang), links)
            items = tpl.join_options([f"{a.name} {self.day(a.loan_due)}" for a in due[:5]], self.lang)
            return self.info(w("due_list", self.lang, items=items), [self.loan_link(a) for a in due[:6]])
        if metric == "given":
            return self.info(w("given_all", self.lang, lent=self.say(sum(states[a.id].lent_total for a in lent)),
                               borrowed=self.say(sum(states[a.id].lent_total for a in borrowed))), links)
        if metric == "repaid":
            return self.info(w("repaid_all", self.lang, got=self.say(sum(states[a.id].repaid_total for a in lent)),
                               paid=self.say(sum(states[a.id].repaid_total for a in borrowed))), links)
        if direction == "LENT" or (direction is None and lent and not borrowed):
            return self.info(w("summary_lent", self.lang, lent=self.say(owed(lent)), n_lent=len(lent)),
                             [self.loan_link(a) for a in lent[:6]] or links)
        if direction == "BORROWED" or (direction is None and borrowed and not lent):
            return self.info(w("summary_borrowed", self.lang, borrowed=self.say(owed(borrowed)), n_borrowed=len(borrowed)),
                             [self.loan_link(a) for a in borrowed[:6]] or links)
        return self.info(w("summary", self.lang, lent=self.say(owed(lent)), n_lent=len(lent), borrowed=self.say(owed(borrowed)),
                           n_borrowed=len(borrowed)), links)

    def _loan_list(self, direction=None) -> AiOut:
        loans = self._open_loans()
        if direction:
            loans = [a for a in loans if engine.direction(a).value == direction]
        if not loans:
            return self.pick_loan(direction)
        items = tpl.join_options([f"{a.name} {self.say(engine.state(self.db, a).owed)}" for a in loans[:6]], self.lang)
        return self.info(w("loan_list", self.lang, items=items), [self.loan_link(a) for a in loans[:6]] + [self.loans_link()])

    def _help(self, topic="loans") -> AiOut:
        return self.info(w("help_loans", self.lang), [VoiceLink(label=w("open_new_loan", self.lang), to="/accounts/loans/new"),
                                                       self.loans_link()])

    # transfers, statements ---------------------------------------------------------------------

    def _transfer(self, amount=None, from_id=None, to_id=None, date=None, complete=False) -> AiOut:
        if not complete or not amount or not from_id or not to_id:
            prefill = {k: v for k, v in dict(amount=amount, from_account_id=from_id, to_account_id=to_id, date=date).items() if v}
            return self.open("/accounts/transfer", w("transfer_open", self.lang), prefill)
        params = dict(amount=self.say(amount, paise=False), from_=self.account_name(from_id), to=self.account_name(to_id))
        body = {"amount": amount, "from_account_id": from_id, "to_account_id": to_id,
                "date": date or self.ctx.today.isoformat(), "note": ""}
        return self.confirm(w("transfer", self.lang, **params, date=self.when(date)),
                            VoiceCall(method="POST", path="/transfers", body=body, done_text=w("done_transfer", self.lang, **params)))

    def _transfer_query(self, period="month") -> AiOut:
        words, start, end = self._period_words(period)
        stmt = select(Transfer)
        if start is not None:
            stmt = stmt.where(Transfer.date >= start, Transfer.date <= end)
        rows = self.db.scalars(stmt).all()
        link = [VoiceLink(label=w("open_transfer", self.lang), to="/accounts/transfer")]
        if not rows:
            return self.info(w("no_transfers", self.lang, period=words), link)
        return self.info(w("transfers", self.lang, count=len(rows), amount=self.say(sum(r.amount_paise for r in rows)),
                           period=words), link)

    def _statement(self, account_id=None, loan_id=None, period="month") -> AiOut:
        if loan_id:
            account = self.loan(loan_id)
            now = engine.state(self.db, account)
            return self.info(w("statement_loan", self.lang, name=account.name, owed=self.say(now.owed + now.pending)),
                             [VoiceLink(label=w("open_statement", self.lang), to=f"/accounts/loans/{account.id}")])
        if not account_id:
            return self.info(w("statement_which", self.lang),
                             [VoiceLink(label=a.name, to=f"/accounts/{a.id}") for a in self.ctx.accounts[:8]])
        from .statement import lines

        account = self.db.get(Account, account_id)
        words, start, end = self._period_words(period if period in ("month", "lastMonth") else "month")
        rows = [(key, row) for key, row, _b in lines(self.db, account)
                if row.kind != "OPENING" and (start is None or start <= key[0] <= end)]
        money_in = sum(round(r.amount * 100) for _k, r in rows if r.amount > 0)
        money_out = -sum(round(r.amount * 100) for _k, r in rows if r.amount < 0)
        balance = balances_paise(self.db).get(account.id, account.opening_paise)
        text = w("statement", self.lang, name=tpl.name_of(account, self.lang), balance=self.say(balance),
                 period_words=(words.strip() or w("so_far", self.lang)).capitalize() or "This month",
                 money_in=self.say(money_in), money_out=self.say(money_out))
        return self.info(text, [VoiceLink(label=w("open_statement", self.lang), to=f"/accounts/{account.id}")])

    def _net_worth(self) -> AiOut:
        bal = balances_paise(self.db)
        accounts = self.db.scalars(select(Account)).all()
        have = sum(bal[a.id] for a in accounts if not a.is_loan and bal[a.id] > 0)
        owe_cards = -sum(bal[a.id] for a in accounts if not a.is_loan and bal[a.id] < 0)
        get = sum(bal[a.id] for a in accounts if a.is_loan and bal[a.id] > 0)
        owe = owe_cards - sum(bal[a.id] for a in accounts if a.is_loan and bal[a.id] < 0)
        total = sum(bal.values())
        text = w("net_worth", self.lang, total=("minus " if total < 0 and self.lang == "en" else "") + self.say(abs(total)),
                 have=self.say(have), get=self.say(get), owe=self.say(owe))
        return self.info(text, [VoiceLink(label=w("open_accounts", self.lang), to="/accounts")])

    def _card_due(self) -> AiOut:
        bal = balances_paise(self.db)
        parts = []
        for a in self.db.scalars(select(Account).where(Account.type == AccountType.CREDIT_CARD)).all():
            due_date, overdue, bill = card_state(self.db, a, bal[a.id])
            owed = bill.unpaid if bill is not None else -bal[a.id]
            if due_date and bal[a.id] < 0 and owed > 0:
                parts.append(w("card_overdue" if overdue else "card_due", self.lang, name=a.name, amount=self.say(owed),
                               date=self.day(due_date)))
        return self.info(" ".join(parts) if parts else w("no_card_due", self.lang),
                         [VoiceLink(label=w("open_accounts", self.lang), to="/accounts")])

    # books and sharing --------------------------------------------------------------------------

    def _book_links(self) -> list[VoiceLink]:
        return [VoiceLink(label=b.name, book_id=b.id) for b in self.ctx.books if b.id != self.ctx.book_id][:8]

    def _book_switch(self, book_id=None) -> AiOut:
        if book_id is None:
            links = self._book_links()
            if not links:
                return self._book_which()
            return self.info(w("book_switch_which", self.lang), links)
        book = next((b for b in self.ctx.books if b.id == book_id), None)
        if book is None:
            return self._book_list()
        if book.id == self.ctx.book_id:
            return self.info(w("book_already", self.lang, name=book.name))
        self.req.action = "open"
        return self.out("control", w("book_switched", self.lang, name=book.name), intent="switch_book", target_id=book.id)

    def _book_which(self) -> AiOut:
        count = len(self.who.book.members)
        role = w(f"role_{self.who.role.value}", self.lang)
        key = "book_which_shared" if count > 1 else "book_which"
        return self.info(w(key, self.lang, name=self.who.book.name, role=role, n=count), self._book_links())

    def _book_list(self) -> AiOut:
        names = tpl.join_options([b.name for b in self.ctx.books], self.lang)
        return self.info(w("book_list", self.lang, n=len(self.ctx.books), names=names),
                         self._book_links() + [VoiceLink(label=w("open_books", self.lang), to="/settings/books")])

    def _book_new(self) -> AiOut:
        return self.open("/settings/books", w("book_new", self.lang))

    def _book_manage(self, screen="books") -> AiOut:
        if screen == "family":
            return self.open("/settings/family", w("family_manage", self.lang))
        return self.open("/settings/books", w("book_manage", self.lang))

    def _leave_book(self) -> AiOut:
        return self.open("/settings/books", w("leave", self.lang))

    def _share(self) -> AiOut:
        if not self.who.is_owner:
            return self.info(w("share_not_owner", self.lang, name=self.who.book.name))
        return self.open("/settings/family", w("share", self.lang))

    def _members(self) -> AiOut:
        members = self.who.book.members
        items = tpl.join_options([f"{m.user.name} ({w(f'role_{m.role.value}', self.lang)})" for m in members], self.lang)
        return self.info(w("members", self.lang, n=len(members), name=self.who.book.name, items=items),
                         [VoiceLink(label=w("open_family", self.lang), to="/settings/family")])

    def _my_role(self) -> AiOut:
        return self.info(w(f"my_role_{self.who.role.value}", self.lang, name=self.who.book.name))

    def _roles_help(self) -> AiOut:
        return self.info(w("roles_help", self.lang), [VoiceLink(label=w("open_family", self.lang), to="/settings/family")])

    # anything else -----------------------------------------------------------------------------

    def _open(self, path="/") -> AiOut:
        return self.open(path, w("open", self.lang))

    def _unsupported(self) -> AiOut:
        return self.info(w("unsupported", self.lang))


def reply(db: Session, req: AiRequest, plan: Plan, body: AiIn, who: BookCtx, ctx: TalkCtx, engine_name: str) -> AiOut:
    return Reply(db, req, body, who, ctx, engine_name).answer(plan)


__all__ = ["reply", "talk_context", "W", "Role"]
