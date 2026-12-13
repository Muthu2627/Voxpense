"""Voice for loans, payments, transfers, statements, books and sharing (rule-based).

The fallback for these sentences: Gemini understands them first (the loan / transfer /
account_report / book tools in gemini.py). The rule-based parser calls understand()
here when Gemini failed or there is no key, and answer() while a loan or transfer is
being built. understand() returns a Plan, or None to let the sentence go on to the
usual entry / question / chat handling. Words in English, Tamil and Tanglish
("Ravi-kku 5000 kadan koduthen").

    understand("lent 5000 to Ravi at 2% a month", ctx)
        -> Plan("loan_new", {"direction": "LENT", "name": "Ravi", "amount": 5000, "rate": 2, ...})
    understand("ரவி 2000 திருப்பி கொடுத்தான்", ctx)   -> Plan("loan_pay", {"loan_id": 7, "amount": 2000})
    understand("how much interest did I pay this year", ctx) -> Plan("loan_query", {"metric": "interest_paid"})
    understand("switch to amma's book", ctx)       -> Plan("book_switch", {"book_id": 3})

The kinds (what routers/ai_money.py does with them):
    loan_new loan_pay loan_close loan_reopen loan_delete loan_edit loan_query loans_summary loan_list
    transfer transfer_query statement net_worth card_due
    book_switch book_which book_list book_new book_manage share members my_role roles_help leave_book
    open (a screen for something the voice can't do itself: settings, accounts, ...) and help
Nothing here touches the database: the route hands in what it needs (TalkCtx).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from difflib import SequenceMatcher

from . import parser as p
from .engine import AccountRef, Context


@dataclass
class LoanRef:
    id: int
    name: str
    direction: str  # "LENT" / "BORROWED"
    closed: bool = False


@dataclass
class BookRef:
    id: int
    name: str


@dataclass
class TalkCtx:
    today: date
    lang: str
    accounts: list[AccountRef]  # open cash / bank / card accounts (no loans)
    loans: list[LoanRef]
    books: list[BookRef] = field(default_factory=list)
    book_id: int | None = None
    default_account_id: int | None = None


@dataclass
class Plan:
    kind: str
    args: dict


# --- words -------------------------------------------------------------------------------

def _rx(*parts: str) -> re.Pattern:
    return re.compile("|".join(parts))


LOAN = _rx(r"\bloans?\b", r"\bloaned\b", r"\badvanced?\b.*\bto\b", r"\blend", r"\blent\b", r"\bborrow", r"\bkadan", r"\bkadha?n", r"கடன்", r"கடனா", r"கடனை",
           r"கடனு", r"கடனில", r"லோன்", r"\bdebt", r"\bowe[sd]?\b", r"\bowing\b", r"\binterest\b", r"வட்டி", r"\bvatti",
           r"\bvaddi", r"\brepa(y|id|yment)", r"\bpaid back\b", r"\bpay back\b", r"\bgave back\b", r"\bgive back\b",
           r"\bgot back\b", r"\bpaid me\b", r"\breturned\b", r"திருப்பி", r"திரும்ப", r"\bthiruppi", r"\bthirumba",
           r"\bsettle", r"\bwrite off\b", r"\bwritten off\b", r"\bwaive", r"\btop ?up\b", r"\bemi\b", r"தவணை",
           r"\badvance\b", r"\bhand ?loan\b", r"\bkai ?maathu\b", r"கைமாத்து", r"(?:^|\s)கை மாத்து", r"கைமாற்று", r"பாக்கி",
           r"\bbaaki\b", r"\bbaki\b", r"நிலுவை")
# "Ravi lent me 500", "Ravi gave me a loan": borrowed, though the verb is lending
LENT_ME = _rx(r"\b(lent|loaned|lends|gave|given|advanced) me\b", r"\bgave me (a |an )?(hand ?)?loan", r"\bfrom me\b")
LEND = _rx(r"\blent\b", r"\blend(ing)?\b", r"\bloaned\b", r"\bgave (a |him |her |them )?(hand ?)?loan", r"\bgive (a )?loan",
           r"\bgave\b.*\bloan\b", r"\badvanced?\b.*\bto\b",
           r"\bgiven (a )?loan", r"\badvanced?\b", r"கடன் (கொடு|குடு|தந்த|தர)", r"கடனா(க)? (கொடு|குடு|தந்த)",
           r"கடனாக் கொடு", r"(கொடு|குடு)த்த.*கடன்", r"kadan (kodu|kudu|koduth|kuduth|thanth)",
           r"kadan(a|aa)? (kodu|kudu)", r"(கைமாத்து|(?:^|\s)கை மாத்து|kai ?maathu) (கொடு|குடு|kodu|kudu)",
           r"லோன் (கொடு|குடு)", r"\bloan (koduth|kuduth)")
BORROW = _rx(r"\bborrow(ed|ing)?\b", r"\btook (a |an |the )?(hand ?)?loan\b", r"\btaken (a )?loan\b", r"\bgot (a )?loan\b",
             r"\btook .* (as|on) loan\b", r"\bloan from\b", r"\btook .* from .* (loan|kadan)", r"\btake (a )?loan\b",
             r"கடன் (வாங்க|வாங்கி|வாங்கு|பெற்ற|எடுத்த)", r"கடனா(க)? (வாங்க|வாங்கி|எடுத்த)",
             r"kadan (vaang|vang|eduth)", r"kadan(a|aa)? (vaang|vang)", r"லோன் (வாங்க|வாங்கி|எடுத்த|போட்ட)",
             r"\bloan (vaang|vang|eduth|potten)", r"(கைமாத்து|(?:^|\s)கை மாத்து|kai ?maathu) (வாங்க|வாங்கி|vaang)",
             r"\bi owe\b", r"\bowe (him|her|them)\b")
# money coming back to the lender: third person ("Ravi returned 2000", "ரவி திருப்பி கொடுத்தான்")
BACK_IN = _rx(r"\b(returned|repaid|paid back|gave back|paid)( me| us)?\b", r"\bgot back\b", r"\breceived back\b",
              r"\bgot .* back\b", r"\bcame back\b", r"\bpaid me\b", r"\bgave me\b", r"\bsent me\b", r"\breceived\b",
              r"\bgot\b", r"\bcollected\b", r"திருப்பி(க்)? ?(கொடுத்தா|குடுத்தா|தந்தா|தந்தா|அனுப்பினா|கொடுத்தாங்க|குடுத்தாங்க|கட்டினா)",
              r"திரும்ப (கொடுத்தா|குடுத்தா|தந்தா|வந்த)", r"திரும்பி வந்த", r"திருப்பி வந்த", r"(வந்துச்சு|வந்தது|கிடைச்சுது|கிடைத்தது)",
              r"(கொடுத்தான்|கொடுத்தார்|கொடுத்தாங்க|குடுத்தான்|குடுத்தாரு|தந்தான்|தந்தார்|தந்தாங்க|கொடுத்தாள்|தந்தாள்)",
              r"\bthiruppi (koduthan|kuduthan|koduthar|kuduthanga|thanthan|thanthar|thanthanga)",
              r"\b(koduthan|kuduthan|koduthaar|thanthan|thanthaan|vanthuchu|kidachuchu)\b", r"\bgave .* back\b", r"\bsent .* back\b",
              r"(கட்டினான்|கட்டினார்|கட்டினாங்க|கட்டினாள்|அனுப்பினான்|அனுப்பினார்|அனுப்பினாங்க|அடைச்சான்|அடைத்தார்)")
# money going back from the borrower: first person ("I repaid 2000 to Meena", "மீனாவுக்கு திருப்பி கொடுத்தேன்")
BACK_OUT = _rx(r"\bi (returned|repaid|paid back|gave back|paid|cleared|settled|sent)\b", r"\b(repaid|paid back|gave back|returned)\b",
               r"\bpaid\b", r"\bpay(ing)?\b", r"\bcleared\b", r"\bsettled\b",
               r"திருப்பி(க்)? ?(கொடுத்தேன்|குடுத்தேன்|தந்தேன்|கட்டினேன்|அனுப்பினேன்|செலுத்தினேன்)", r"திரும்ப (கொடுத்தேன்|குடுத்தேன்|கட்டினேன்)",
               r"(கட்டினேன்|கட்டிட்டேன்|செலுத்தினேன்|அடைச்சேன்|அடைத்தேன்|அடைச்சிட்டேன்|கொடுத்தேன்|குடுத்தேன்|தந்தேன்)",
               r"\bthiruppi (koduthen|kuduthen|kattinen|thanthen)", r"\b(kattinen|koduthen|kuduthen|adachen|adaichen|thanthen)\b",
               r"\bgave .* back\b", r"\bpaid .* back\b", r"\bsent .* back\b")
TOPUP = _rx(r"\bmore\b", r"\banother\b", r"\bextra\b", r"\btop ?up\b", r"\bagain\b", r"\badditional\b", r"இன்னும்", r"மேலும்",
            r"கூடுதல்", r"மறுபடியும்", r"திரும்பவும்", r"\binnum\b", r"\bmarupadiyum\b")
# Words that make a sentence about a loan on their own ("interest", "returned", "EMI" alone
# can be a normal entry: "FD interest 500", "EMI 5000").
STRONG = _rx(r"\bloans?\b", r"\bloaned\b", r"\badvanced?\b.*\bto\b", r"\blend", r"\blent\b", r"\bborrow", r"\bkadan", r"\bkadha?n", r"கடன்", r"கடனா", r"கடனை", r"கடனு",
             r"கடனில", r"லோன்", r"\bowe[sd]?\b", r"\bowing\b", r"\bhand ?loan\b", r"\bkai ?maathu\b", r"கைமாத்து", r"(?:^|\s)கை மாத்து",
             r"கைமாற்று", r"\bdebt", r"\bwrite off\b", r"\bwritten off\b")
QUESTION = _rx(r"\bhow much\b", r"\bhow many\b", r"\bwhat\b", r"\bwhats\b", r"\bwhich\b", r"\bwho\b", r"\bwhen\b", r"\bis there\b",
               r"\btell\b", r"\bshow\b", r"\bcheck\b", r"\bdo i\b", r"\bdoes\b", r"\bdid\b", r"\bhave i\b", r"\bam i\b", r"\blist\b",
               r"\bgive me\b", r"\bsee\b", r"\bview\b", r"\bany\b", r"எவ்வளவு", r"எத்தனை", r"என்ன", r"எப்போ", r"எப்ப(?:$|\s)", r"யார்",
               r"எந்த", r"சொல்லு", r"சொல்லுங்க", r"காட்டு", r"காட்டுங்க", r"காமி", r"பார்", r"பாக்க", r"இருக்கா", r"இருக்கு\?",
               r"\bevvalavu\b", r"\bethana\b", r"\benna\b", r"\bsollu\b", r"\bkaatu\b", r"\?$")
METRIC = [
    ("interest", _rx(r"\binterest\b", r"வட்டி", r"\bvatti\b", r"\bvaddi\b")),
    ("due_date", _rx(r"\bdue date\b", r"\bdeadline\b", r"\bwhen .*\b(due|return|pay back|repay|give back)\b", r"கடைசி தேதி",
                     r"எப்போ (தர|கொடுக்க|திருப்பி|திருப்ப)", r"எப்ப (தர|கொடுக்க|திருப்பி)", r"\bdue on\b")),
    ("overdue", _rx(r"\boverdue\b", r"\blate\b", r"\bpast due\b", r"தவணை (கடந்த|தாண்டி)", r"தாமத", r"லேட்")),
    ("repaid", _rx(r"\b(repaid|paid back|returned|given back|got back)\b.*\b(so far|total|till now|already)\b",
                   r"\bhow much (has|have|did) .* (repaid|paid back|returned|given back|paid)\b",
                   r"\bhow much (have i|did i) (repaid|paid back|returned|given back|got back|received)\b",
                   r"திருப்பி (கொடுத்தது|தந்தது|வந்தது|கட்டியது|கட்டினது)", r"இதுவரை (திருப்பி|கட்டின|கொடுத்த)")),
    ("given", _rx(r"\bhow much (did i|have i) (lend|lent|borrow|borrowed|give|gave|take|took)\b", r"\btotal (lent|borrowed|given)\b",
                  r"எவ்வளவு கடன் (கொடுத்தேன்|வாங்கினேன்|குடுத்தேன்)", r"மொத்தம் (கொடுத்த|வாங்கின) கடன்")),
    ("count", _rx(r"\bhow many (loans|people|persons)\b", r"\bnumber of loans\b", r"எத்தனை (கடன்|பேர்|பேருக்கு|லோன்)")),
    ("owed", _rx(r"\bowe", r"\bowed\b", r"\bowing\b", r"\bdue\b", r"\bpending\b", r"\bbalance\b", r"\boutstanding\b", r"\bleft\b",
                 r"\bremaining\b", r"\bto (get|receive|collect|give|pay|return)\b", r"\bstill\b", r"\bget back\b", r"\bgive back\b",
                 r"\bhow much (is|does|do)\b", r"பாக்கி", r"மீதி", r"நிலுவை", r"தர வேண்டி", r"தரணும்", r"கொடுக்க வேண்டி", r"கொடுக்கணும்",
                 r"குடுக்கணும்", r"வர வேண்டி", r"வரணும்", r"வரவேண்டி", r"திருப்பி (தரணும்|கொடுக்கணும்|வரணும்)", r"\bbaaki\b", r"\bbaki\b",
                 r"\btharanum\b", r"\bkodukkanum\b", r"\bvaranum\b", r"எவ்வளவு")),
]
LOAN_LIST = _rx(r"\b(list|show|all|my)\b.*\bloans\b", r"\bloans\b.*\b(list|page|screen)\b", r"\bwho (all )?(owes|owe)\b",
                r"\bwhom (did i|have i) (lend|lent)\b", r"யார் யாருக்கு", r"யார் யார்", r"எல்லா கடன்", r"கடன் (பட்டியல்|லிஸ்ட்)",
                r"கடன்கள்", r"\bopen loans\b", r"\bloans page\b", r"\bloan page\b")
CLOSE = _rx(r"\bclose\b", r"\bwrite (it |that )?off\b", r"\bwrite off\b", r"\bwaive", r"\bforget (it|the loan|about)\b",
            r"\bforgive\b", r"\bcancel the loan\b", r"\bwon ?t (pay|come back|return)\b", r"\bnot coming back\b",
            r"\bmark .* (settled|closed|done)\b", r"மூடு", r"முடிச்சிடு", r"முடித்துவிடு", r"தள்ளுபடி", r"விட்டுடு", r"விட்டுவிடு",
            r"வேண்டாம் விடு", r"திரும்ப வராது", r"\bmoodu\b", r"\bvittudu\b")
REOPEN = _rx(r"\breopen\b", r"\bopen\b.*\bagain\b", r"\bundo the (close|write off)\b",
             r"மறுபடி திற", r"மீண்டும் திற", r"திரும்ப திற", r"திரும்பத் திற")
DELETE = _rx(r"\bdelete\b", r"\bremove\b", r"\berase\b", r"நீக்கு", r"நீக்கிடு", r"அழி", r"டெலீட்", r"\bneekku\b")
EDIT = _rx(r"\bedit\b", r"\bchange\b", r"\bupdate\b", r"\bmodify\b", r"\bcorrect\b", r"\bset\b", r"மாத்து", r"மாற்று", r"திருத்து",
           r"\bmaathu\b", r"\bmaatru\b")
STATEMENT = _rx(r"\bstatement", r"\bpassbook\b", r"\bledger\b", r"\bhistory\b", r"\bmini statement\b", r"\baccount details\b",
                r"\bdetails of\b", r"\btransactions (of|in|on|for)\b", r"\bentries (of|in|on|for)\b", r"அறிக்கை", r"ஸ்டேட்மென்ட்",
                r"ஸ்டேட்மெண்ட்", r"கணக்கு விவரம்", r"கணக்கு விபரம்", r"பாஸ்புக்", r"\bstatment\b", r"\bstatemnt\b")
NET_WORTH = _rx(r"\bnet ?worth\b", r"\btotal worth\b", r"\bhow rich\b", r"\bnet assets?\b", r"\bnet balance\b", r"\bwhat am i worth\b",
                r"\boverall (money|position)\b", r"நிகர மதிப்பு", r"மொத்த சொத்து", r"நெட் வொர்த்", r"நிகர இருப்பு", r"சொத்து மதிப்பு")
TRANSFER = _rx(r"\btransfer", r"\bmoved?\b", r"\bmoving\b", r"\bshift(ed)?\b", r"\bwithdr[ae]w", r"\bwithdrawal\b", r"\bwithdrawn\b",
               r"\batm\b", r"\bdeposit", r"\btook out\b", r"\btook cash\b", r"\btake out\b", r"\bput (it |money )?(in|into)\b",
               r"\bcash out\b", r"\bpaid (my |the )?(credit )?card bill\b", r"\bcard bill\b", r"\bcredit card (bill|payment)\b",
               r"\bfrom .* to\b", r"மாற்றினேன்", r"மாத்தினேன்", r"மாற்று", r"மாத்து", r"டிரான்ஸ்ஃபர்", r"ட்ரான்ஸ்பர்", r"டிரான்ஸ்பர்",
               r"ஏடிஎம்", r"ஏ டி எம்", r"எடுத்தேன்", r"போட்டேன்", r"டெபாசிட்", r"கார்டு பில்", r"கார்ட் பில்", r"(இருந்து|லிருந்து|ல இருந்து)",
               r"\btransfr\b", r"\bmaathinen\b", r"\bbank.* (eduthen|potten)\b")
TRANSFER_Q = _rx(r"\bhow much .*\b(transferred|moved|withdrew|withdrawn|deposited)\b", r"\b(show|list|my|all)\b.*\btransfers\b",
                 r"\btransfers?\b.*\b(this|last|today|so far|month|week)\b", r"எவ்வளவு (மாற்றினேன்|மாத்தினேன்|எடுத்தேன்)",
                 r"\bhow many transfers\b")
WITHDRAW = _rx(r"\bwithdr[ae]w", r"\bwithdrawal\b", r"\bwithdrawn\b", r"\batm\b", r"\btook out\b", r"\btook cash\b", r"\bcash out\b",
               r"ஏடிஎம்", r"ஏ டி எம்", r"(பேங்க்|வங்கி|bank).*எடுத்தேன்", r"\bbank.* eduthen\b")
DEPOSIT = _rx(r"\bdeposited\b", r"\bdeposit (\d|rs|cash|money)", r"\bdeposit .*\b(in|into|to)\b", r"\bput (it |money |cash )?(in|into)( the)? bank\b", r"டெபாசிட்", r"(பேங்க்|வங்கி|bank)(ல|இல்|யில்)? போட்டேன்",
              r"\bbank(la|il)? potten\b")
CARD_BILL = _rx(r"\bcard bill\b", r"\bcredit card (bill|payment|due)\b", r"\bpaid (my |the )?card\b", r"கார்டு பில்", r"கார்ட் பில்",
                r"கிரெடிட் கார்டு (பில்|பணம்|கட்ட)")
# a transfer is said with one of these (not "rent 5000 by bank transfer": that is how a bill was paid)
TRANSFER_VERB = _rx(r"\btransfer(red)?\b", r"\bmoved?\b", r"\bshift(ed)?\b", r"\bput\b", r"\bsent\b", r"மாற்றினேன்", r"மாத்தினேன்",
                    r"மாத்திட்டேன்", r"மாற்றிட்டேன்", r"டிரான்ஸ்ஃபர்", r"ட்ரான்ஸ்பர்", r"டிரான்ஸ்பர்", r"போட்டேன்", r"எடுத்தேன்",
                    r"அனுப்பினேன்", r"\bmaathinen\b", r"\btransfer pannen\b", r"\bpotten\b", r"\beduthen\b")
NOT_TRANSFER = _rx(r"\b(by|through|via|using) (bank |online |neft |imps |upi )?transfer\b", r"\bbank transfer\b", r"\b(fee|fees|charge|charges)\b",
                   r"கட்டணம்", r"சார்ஜ்", r"\bfixed deposit\b", r"\bfd\b", r"\brd\b", r"\brecurring deposit\b", r"\bpost office\b",
                   r"\binterest\b", r"வட்டி", r",")
# a bank's loan (EMI, installment, "home loan"): a normal expense, unless a loan account by that name exists
BANK_LOAN = _rx(r"\bemi\b", r"\binstall?ments?\b", r"தவணை", r"\b(home|car|bike|gold|jewel|jewellery|personal|education|housing|vehicle|"
                r"two wheeler|business|mortgage|bank) loan", r"நகைக்கடன்", r"நகை கடன்", r"(ஹோம்|கார்|பைக்|பர்சனல்|வீட்டு|தங்க|நகை) லோன்",
                r"\bauto debit\b", r"\bdebited\b")
RETURN_WORDS = _rx(r"\b(returned|repaid|paid back|gave back|got back|give back|pay back)\b", r"\bgot .* back\b", r"\bpaid .* back\b",
                   r"\bgave .* back\b", r"\bsent .* back\b",
                   r"திருப்பி", r"திரும்ப", r"\bthiruppi\b", r"\bthirumba\b")
CARD_DUE = _rx(r"\bwhen\b.*\bcard\b.*\bdue\b", r"\bcard\b.*\bdue (date|on)\b", r"\bcard bill\b.*\b(when|due|how much)\b",
               r"\bhow much\b.*\bcard\b.*\b(due|owe|bill)\b", r"கார்டு.*(கடைசி தேதி|எப்போ கட்ட|பில் எவ்வளவு)")

BOOK = _rx(r"\bbooks?\b", r"\bnotebooks?\b", r"\bledgers?\b", r"புத்தக", r"(^|\s)புக்", r"நோட்புக்", r"\bputhagam\b", r"\bputhakam\b")
SWITCH = _rx(r"\bswitch", r"\bchange\b", r"\bgo to\b", r"\bgoto\b", r"\bmove to\b", r"\bopen\b", r"\buse\b", r"\bshow\b", r"\btake me to\b",
             r"மாற", r"மாத்து", r"மாற்று", r"திற", r"போ(?:$|\s)", r"போங்க", r"காட்டு", r"\bmaaru\b", r"\bmaathu\b")
NEW = _rx(r"\bnew\b", r"\bcreate\b", r"\bmake\b", r"\bstart\b", r"\badd\b", r"\banother\b", r"\bseparate\b", r"புதிய", r"புது",
          r"உருவாக்கு", r"தொடங்கு", r"ஆரம்பி", r"சேர்", r"இன்னொரு", r"தனி", r"\bpudhu\b", r"\bputhu\b")
WHICH = _rx(r"\bwhich\b", r"\bwhat\b", r"\bcurrent\b", r"\bam i in\b", r"\bthis\b", r"எந்த", r"இது என்ன", r"இப்போ", r"\benda\b", r"\bentha\b",
            r"\bendha\b", r"\bippo\b")
SHARE = _rx(r"\b(can|could|let|allow) (my )?(wife|husband|son|daughter|family|mother|father|mom|dad|brother|sister|amma|appa)\b",
            r"\bshare\b", r"\bsharing\b", r"\bshared\b", r"\binvit", r"\bmembers?\b", r"\bfamily\b", r"\bjoin\b", r"\baccess\b",
            r"\bpartner\b", r"பகிர்", r"பகிரு", r"ஷேர்", r"அழைப்பு", r"அழை", r"உறுப்பினர்", r"மெம்பர்", r"குடும்ப", r"சேர்த்துக்க",
            r"\bshare panna\b", r"\bkudumba\b")
PEOPLE = _rx(r"\bwife\b", r"\bhusband\b", r"\bson\b", r"\bdaughter\b", r"\bmother\b", r"\bfather\b", r"\bmom\b", r"\bdad\b", r"\bbrother\b",
             r"\bsister\b", r"\bamma\b", r"\bappa\b", r"\bpaati\b", r"\bthatha\b", r"மனைவி", r"கணவ", r"மகன", r"மகள", r"அம்மா",
             r"அப்பா", r"அண்ண", r"அக்கா", r"தம்பி", r"தங்கை", r"பாட்டி", r"தாத்தா", r"வீட்டுக்கார")
WHO = _rx(r"\bwho\b", r"\bwhom\b", r"\blist\b", r"\bshow\b", r"\bhow many\b", r"யார்", r"பட்டியல்", r"யாரெல்லாம்", r"எத்தனை பேர்", r"\byaar\b")
MEMBERS_Q = _rx(r"\bwho (all )?can (see|view|use|edit|add)\b", r"எத்தனை பேர்", r"\bwho has access\b", r"யார் யார் (பார்க்க|பாக்க|பயன்படுத்த|சேர்க்க)", r"யாரெல்லாம் (பார்க்க|பாக்க)")
ROLE = _rx(r"\broles?\b", r"\bpermission", r"\bwhat can i (do|change)\b", r"\bowner\b", r"\bviewer\b", r"\bmember\b", r"\bcan i (edit|add|change|delete)\b", r"\bam i (the )?(owner|admin)\b",
           r"\badmin\b", r"\bread only\b", r"\bview only\b", r"பங்கு", r"உரிமை", r"அனுமதி", r"ஓனர", r"வியூவர", r"மெம்பர", r"பார்வையாளர", r"உரிமையாளர")
REMOVE_MEMBER = _rx(r"\bremove\b", r"\bkick\b", r"\btake out\b", r"\brevoke\b", r"நீக்கு", r"எடுத்துவிடு")
LEAVE = _rx(r"\bleave\b", r"\bexit\b", r"\bquit\b", r"வெளியேறு", r"விலகு", r"\bvelila\b")

OPEN_SCREENS = [
    ("/settings", _rx(r"\bsettings?\b", r"\bpreferences?\b", r"அமைப்பு", r"செட்டிங்", r"\bvoice settings?\b", r"\bread (replies|aloud)\b",
                      r"\bauto ?listen", r"\btext to speech\b", r"\btts\b", r"\bvoice (type|engine|quality)\b", r"\bsample data\b",
                      r"\breset\b", r"\busage log\b", r"\bsign ?out\b", r"\blog ?out\b", r"\bprofile\b", r"\bmy name\b",
                      r"வெளியேறு", r"லாக் அவுட்", r"குரல் அமைப்பு", r"மாதிரி தரவு")),
    ("/accounts/new", _rx(r"\b(add|new|create|open) (a |an |another )?(bank|cash|upi|wallet|card|credit card|debit card|savings) account\b",
                          r"\badd (an )?account\b", r"\bnew account\b", r"புதிய கணக்கு", r"புது கணக்கு", r"கணக்கு (சேர்|தொடங்கு|உருவாக்கு)")),
    ("/accounts", _rx(r"\b(edit|rename|delete|remove|change)\b.*\baccount\b", r"\baccounts? (page|list|screen)\b", r"\bmy accounts\b",
                      r"\ball accounts\b", r"\bdefault account\b", r"கணக்குகள்", r"கணக்கை (மாத்து|நீக்கு|திருத்து)")),
    ("/accounts/transfer", _rx(r"\btransfer (page|form|screen)\b", r"\bmove money\b")),
    ("/entries", _rx(r"\b(all|my) (transactions|entries)\b", r"\btransactions page\b", r"\bhistory page\b", r"\bfilter\b", r"\bsearch\b",
                     r"பதிவுகள்", r"எல்லா பதிவு")),
    ("/", _rx(r"\bhome\b", r"\bdashboard\b", r"\bmain (page|screen)\b", r"முகப்பு", r"ஹோம்")),
]
UNSUPPORTED = _rx(r"\bexport\b", r"\bdownload\b", r"\bexcel\b", r"\bpdf\b", r"\bprint\b", r"\bbackup\b", r"\bgst\b", r"\btax\b",
                  r"\bstock", r"\bshares? (price|market)\b", r"\bmutual fund", r"\bsip\b", r"\bbudget", r"\breminder", r"\bremind me\b",
                  r"\bgoal", r"\bsavings goal\b", r"\bupi pay\b", r"\bpay (my )?bill online\b", r"\brecharge\b", r"ஏற்றுமதி", r"டவுன்லோட்",
                  r"பட்ஜெட்", r"நினைவூட்டு", r"ரிமைண்டர்")
UNSUPPORTED_VERB = _rx(r"\bexport", r"\bdownload", r"\bprint\b", r"\bbackup\b", r"\bback up\b", r"\bremind me\b", r"\bset (a )?reminder\b",
                      r"\brecharge\b", r"\bset (a )?budget\b", r"\bbudget for\b", r"ஏற்றுமதி", r"டவுன்லோட்", r"பதிவிறக்க", r"நினைவூட்டு", r"ரிமைண்டர் வை")
HELP = _rx(r"\bhow (do|can|to) i\b", r"\bhow does\b", r"\bwhat is\b", r"\bwhat are\b", r"\bexplain\b", r"\bhelp\b", r"\bhow it works\b",
           r"\bcan you\b", r"\bcan i\b", r"\bis it possible\b", r"எப்படி", r"என்றால் என்ன", r"னா என்ன", r"உதவி", r"முடியுமா", r"\beppadi\b")


# --- matching names (English names said in Tamil, and the other way) ----------------------

_TA_CONS = {"க": "k", "ங": "ng", "ச": "s", "ஞ": "nj", "ட": "t", "ண": "n", "த": "th", "ந": "n", "ப": "p", "ம": "m", "ய": "y",
            "ர": "r", "ல": "l", "வ": "v", "ழ": "zh", "ள": "l", "ற": "r", "ன": "n", "ஜ": "j", "ஷ": "sh", "ஸ": "s", "ஹ": "h",
            "க்ஷ": "ksh", "ஶ": "sh"}
_TA_VOW = {"அ": "a", "ஆ": "aa", "இ": "i", "ஈ": "ee", "உ": "u", "ஊ": "oo", "எ": "e", "ஏ": "e", "ஐ": "ai", "ஒ": "o", "ஓ": "o",
           "ஔ": "au"}
_TA_SIGN = {"ா": "aa", "ி": "i", "ீ": "ee", "ு": "u", "ூ": "oo", "ெ": "e", "ே": "e", "ை": "ai", "ொ": "o", "ோ": "o", "ௌ": "au",
            "்": ""}


def latin(word: str) -> str:
    """A rough Latin spelling of a Tamil word, for matching names: ரவி -> ravi, மீனா -> mina."""
    out = []
    for i, ch in enumerate(word):
        if ch in _TA_CONS:
            nxt = word[i + 1] if i + 1 < len(word) else ""
            out.append(_TA_CONS[ch] + ("" if nxt in _TA_SIGN else "a"))
        elif ch in _TA_VOW:
            out.append(_TA_VOW[ch])
        elif ch in _TA_SIGN:
            out.append(_TA_SIGN[ch])
        else:
            out.append(ch)
    return _plain("".join(out))


def _plain(s: str) -> str:
    s = s.lower()
    # Tamil script doesn't mark voicing (க = k/g, ட = t/d, ப = p/b): compare without it
    for a, b in (("aa", "a"), ("ee", "i"), ("oo", "u"), ("th", "t"), ("sh", "s"), ("zh", "l"), ("v", "w"), ("y", "i"),
                 ("dh", "d"), ("bh", "b"), ("ph", "p"), ("kh", "k"), ("gh", "g"), ("ck", "k"), ("c", "k"), ("z", "s"),
                 ("d", "t"), ("b", "p"), ("g", "k")):
        s = s.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", s)


# Tamil case endings on a name: ரவிக்கு, ரவியிடம், ரவிகிட்ட, ரவிட்ட, மீனாவுக்கு, Ravi-kku
_TA_NAME_TAILS = ("யிடமிருந்து", "இடமிருந்து", "விடமிருந்து", "ிடமிருந்து", "கிட்டருந்து", "கிட்ட இருந்து", "யிடம்", "இடம்", "விடம்", "ிடம்", "கிட்ட", "ட்ட", "வுக்கு", "யுக்கு",
                  "க்கு", "ுக்கு", "வோட", "யோட", "ோட", "வின்", "யின்", "ின்", "வை", "யை", "ை", "வ", "ய", "ு")
_EN_NAME_TAILS = ("kitta", "kku", "ku", "idam", "oda", "ode", "s")


def _name_forms(word: str) -> set[str]:
    forms = {word}
    for tail in _TA_NAME_TAILS:
        if word.endswith(tail) and len(word) > len(tail) + 1:
            forms.add(word[: -len(tail)])
    for tail in _EN_NAME_TAILS:
        if word.isascii() and word.endswith(tail) and len(word) > len(tail) + 2:
            forms.add(word[: -len(tail)])
    return forms


def _same_word(said: str, name: str) -> float:
    """How well a said word matches a name word, 0..1."""
    best = 0.0
    target = _plain(latin(name) if not name.isascii() else name)
    for form in _name_forms(said):
        cand = _plain(latin(form) if not form.isascii() else form)
        if not cand or not target:
            continue
        if cand == target:
            return 1.0
        if len(target) >= 3 and len(cand) >= 3:
            best = max(best, SequenceMatcher(None, cand, target).ratio())
    return best


# said words that sound like names ("காட்டு" ~ "Kadai"): never a name
_NOT_A_NAME = {"காட்டு", "காட்டுங்க", "காமி", "திற", "மாறு", "போ", "show", "open", "switch", "change", "use", "go", "to", "the",
               "my", "me", "kaatu", "maaru", "எல்லா", "எல்லாம்", "all", "list", "book", "loan", "account"}
_GENERIC = {"book", "books", "loan", "account", "புத்தகம்", "புக்", "கடன்", "லோன்", "கணக்கு", "notebook"}


def match_named(tokens: list[str], items, min_score: float = 0.84):
    """The item (loan, book, account) whose name is said. Returns (item, score) or (None, 0).
    Words like "book" / "loan" in a name don't count ("Amma book" is said "amma")."""
    best, best_score = None, 0.0
    tokens = [t for t in tokens if t not in _NOT_A_NAME]
    for item in items:
        words = [w for w in re.split(r"[\s,/()'’.-]+", item.name.lower()) if len(w) >= 2 and not w.isdigit()]
        words = [w for w in words if w not in _GENERIC] or words
        if not words:
            continue
        hits = 0.0
        for w in words:
            hits += max((_same_word(tok, w) for tok in tokens), default=0.0)
        score = hits / len(words)
        # a one-word match on a several-word name ("SBI" for "SBI home loan") still counts
        if len(words) > 1:
            score = max(score, max(max((_same_word(tok, w) for tok in tokens), default=0) for w in words[:1]) * 0.9)
        if score > best_score:
            best, best_score = item, score
    return (best, best_score) if best_score >= min_score else (None, 0.0)


# --- slots -----------------------------------------------------------------------------------

_RATE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:%|percent|per cent|percentage|pc|பர்சென்ட்|சதவீதம்|சதவிகிதம்|சதம்|வீதம்)"
    r"|(\d+(?:\.\d+)?)\s*(?:rs|rupees?|ரூபாய்|ரூபா|ரூ)\s*(?:interest|vatti|வட்டி)"
    r"|(?:interest|வட்டி|vatti)\s*(?:of|at|@|to|is|as|rate)?\s*(\d+(?:\.\d+)?)\b(?!\s*(?:rs|rupees|ரூபாய்|ரூ|thousand|ஆயிரம்|lakh|லட்சம்))"
    r"|(?:at|@)\s*(\d+(?:\.\d+)?)\b(?!\s*(?:rs|rupees|ரூபாய்|ரூ|thousand|ஆயிரம்))")
_YEARLY = _rx(r"\b(a|per|every|each) year\b", r"\byearly\b", r"\bannual(ly)?\b", r"\bp ?a\b", r"\bper annum\b", r"\byear\b", r"ஆண்டு",
              r"வருஷ", r"வருட", r"வருடத்துக்கு", r"\bvarusham\b")
_COMPOUND = _rx(r"\bcompound", r"கூட்டு வட்டி", r"சக்ர வட்டி", r"சக்கர வட்டி", r"\bcumulative\b", r"\binterest on interest\b",
                r"வட்டிக்கு வட்டி", r"\bkootu vatti\b")
_NO_INTEREST = _rx(r"\bno interest\b", r"\bwithout interest\b", r"\binterest free\b", r"\bzero interest\b", r"வட்டி இல்லா",
                   r"வட்டி இல்லாம", r"வட்டியில்லா", r"\bvatti illa")


def find_rate(s: str) -> tuple[float | None, str, str, tuple[int, int] | None]:
    """(rate, period MONTH/YEAR, SIMPLE/COMPOUND, span in s) when an interest rate is said."""
    kind = "COMPOUND" if _COMPOUND.search(s) else "SIMPLE"
    if _NO_INTEREST.search(s):
        return 0.0, "MONTH", kind, None
    m = _RATE.search(s)
    if not m:
        return None, "MONTH", kind, None
    value = float(next(g for g in m.groups() if g))
    if value > 100:
        return None, "MONTH", kind, None
    period = "YEAR" if _YEARLY.search(s) or value >= 6 and not re.search(r"\b(month|monthly)\b|மாத|மாச", s) else "MONTH"
    # "3000 at 2 percent": the span takes the percent word too, so 3000 is left as the amount
    tail = re.match(r"\s*(?:%|percent|per cent|percentage|pc|பர்சென்ட்|சதவீதம்|சதவிகிதம்|சதம்|வீதம்)", s[m.end():])
    return value, period, kind, (m.start(), m.end() + (tail.end() if tail else 0))


_NOT_NUMBER = ("லட்சுமி", "lakshmi", "laxmi")  # a name, not லட்சம் (lakh)


def _number_word(tok: str) -> bool:
    return bool(p._token_number(tok, None)) and not tok.startswith(_NOT_NUMBER)


def find_amount(s: str, skip: tuple[int, int] | None = None) -> float | None:
    if skip:
        s = s[: skip[0]] + " " + s[skip[1]:]
    tokens = [t for t in s.split() if not t.startswith(_NOT_NUMBER)]
    num = p.pick_amount(tokens, p.find_numbers(tokens))
    value = num["value"] if num else None
    return value if value and value > 0 else None


def _parser_ctx(ctx: TalkCtx) -> Context:
    return Context(today=ctx.today, lang=ctx.lang, accounts=ctx.accounts, categories=[], default_account_id=ctx.default_account_id)


def find_account(tokens: list[str], ctx: TalkCtx, skip: set[int] | None = None):
    account, span = p.match_account(tokens, _parser_ctx(ctx), skip)
    return account, span


def _accounts_in_order(tokens: list[str], ctx: TalkCtx) -> list[tuple[AccountRef, tuple[int, int]]]:
    found = []
    skip: set[int] = set()
    for _ in range(3):
        account, span = find_account(tokens, ctx, skip)
        if account is None:
            break
        skip |= set(range(*span))
        if all(a.id != account.id for a, _s in found):
            found.append((account, span))
    return sorted(found, key=lambda f: f[1][0])


_NAME_STOP = set("""
i me my we our you he she they him her them it the a an to from at of for on in by with and or is was are were be been
have has had do did does lent lend lending borrowed borrow borrowing loan loans took take taken got get gave give given
interest percent per month year monthly yearly annual rs rupees rupee money cash bank amount more another extra top up
paid pay returned repaid back new again today yesterday simple compound no without zero emi kadan vatti also some just
please add record note set put make create from his hers their friend friends who whom what how much
""".split()) | {"கடன்", "கடனா", "கடனாக", "வட்டி", "ரூபாய்", "ரூபா", "ரூ", "கொடுத்தேன்", "குடுத்தேன்", "வாங்கினேன்", "வாங்கிட்டேன்",
                 "நான்", "என்", "எனக்கு", "மாதம்", "மாசம்", "மாதத்துக்கு", "ஆண்டுக்கு", "வருஷத்துக்கு", "இன்னும்", "மேலும்", "லோன்",
                 "கொடுத்தான்", "கொடுத்தார்", "தந்தான்", "தந்தார்", "திருப்பி", "திரும்ப", "இன்று", "நேற்று", "கட்டினேன்", "எடுத்தேன்",
                 "பர்சென்ட்", "சதவீதம்", "கூட்டு", "தனி", "இல்லாம", "இல்லாமல்", "கைமாத்து", "கை", "மாத்து", "ஆயிரம்", "லட்சம்"}


def guess_name(text: str, s: str, direction: str) -> str | None:
    """The person's (or loan's) name in a new-loan sentence, as said: "lent 500 to Ravi" -> Ravi."""
    raw = re.sub(r"[^\w\s஀-௿]", " ", text)
    raw_tokens = raw.split()
    lower = [t.lower() for t in raw_tokens]
    candidates: list[int] = []
    for i, tok in enumerate(lower):
        prev = lower[i - 1] if i else ""
        nxt = lower[i + 1] if i + 1 < len(lower) else ""
        if prev in ("to", "from", "with", "for") and tok not in _NAME_STOP:
            candidates.append(i)
        elif nxt in ("kitta", "kita", "kitte", "kittae", "idam", "kku", "ku", "கிட்ட", "இடம்", "ட்ட", "க்கு") and tok not in _NAME_STOP:
            candidates.append(i)
    if not candidates:
        for i, tok in enumerate(lower):
            if any(tok.endswith(t) and len(tok) > len(t) + 1 for t in ("க்கு", "கிட்ட", "இடம்", "யிடம்", "ிடம்", "ட்ட", "கு", "kku", "kitta", "idam")):
                if tok not in _NAME_STOP and not re.match(r"^\d", tok) and (tok.startswith(_NOT_NUMBER) or not p._ta_number(tok)):
                    candidates.append(i)
    if not candidates:
        for i, tok in enumerate(lower):
            nxt = lower[i + 1] if i + 1 < len(lower) else ""
            if raw_tokens[i][:1].isupper() and tok not in _NAME_STOP and (i > 0 or nxt in ("lent", "gave", "loaned", "advanced", "lends")):
                candidates.append(i)
    for i in candidates:
        tok = raw_tokens[i]
        if re.match(r"^\d", tok) or _number_word(lower[i]):
            continue
        base = tok
        for tail in sorted(_TA_NAME_TAILS + ("கு",), key=len, reverse=True):
            if base.endswith(tail) and len(base) > len(tail) + 1:
                base = base[: -len(tail)]
                # சுரேஷ் + உக்கு = சுரேஷுக்கு, சுரேஷ் + இடம் = சுரேஷிடம்: a bare consonant again
                if tail[0] in "ுி" and base[-1] in _TA_CONS:
                    base += "்"
                break
        for tail in ("kitta", "kku", "idam"):
            if base.lower().endswith(tail) and len(base) > len(tail) + 2:
                base = base[: -len(tail)]
        name = [base]
        # "SBI home loan", "Ravi Kumar": take a following capitalised word too
        if i + 1 < len(raw_tokens) and raw_tokens[i + 1][:1].isupper() and lower[i + 1] not in _NAME_STOP:
            name.append(raw_tokens[i + 1])
        out = " ".join(name).strip()
        if out:
            return out[:1].upper() + out[1:] if out.isascii() else out
    return None


# --- the understanding ----------------------------------------------------------------------


def _period(s: str) -> str | None:
    if re.search(r"\bthis year\b|\bso far this year\b|இந்த (வருஷ|வருட|ஆண்டு)|\bindha varusham\b", s):
        return "year"
    if re.search(r"\blast year\b|போன (வருஷ|வருட|ஆண்டு)|கடந்த (வருட|ஆண்டு)", s):
        return "lastYear"
    return p.period_said(s)


def _is_question(s: str) -> bool:
    return bool(QUESTION.search(s))


def _metric(s: str) -> str | None:
    for name, rx in METRIC:
        if rx.search(s):
            return name
    return None


def _direction_said(s: str) -> str | None:
    if LENT_ME.search(s) and not re.search(r"\bfrom me\b", s):
        return "BORROWED"
    if re.search(r"\b(took|borrowed|taken) .*\bfrom me\b", s):
        return "LENT"
    lend, borrow = bool(LEND.search(s)), bool(BORROW.search(s))
    if lend and not borrow:
        return "LENT"
    if borrow and not lend:
        return "BORROWED"
    if re.search(r"\b(i gave|to get|to receive|to collect|owes me|owe me|they owe|people owe)\b|வர வேண்டி|வரணும்|தரணும்|கொடுத்த கடன்", s):
        return "LENT"
    if re.search(r"\b(i took|to give|to pay|i owe|do i owe)\b|கொடுக்க வேண்டி|கொடுக்கணும்|வாங்கின கடன்|நான் தர", s):
        return "BORROWED"
    return None


def understand(text: str, ctx: TalkCtx) -> Plan | None:
    s = p.normalise(text.replace("%", " percent "))
    if not s:
        return None
    tokens = s.split()
    question = _is_question(s)
    no_amount = find_amount(s) is None

    # 1. what Voxpense can't do (export, print, budgets, reminders)
    if UNSUPPORTED_VERB.search(s) and no_amount:
        return Plan("unsupported", {})

    # 2. roles: "what is my role", "am I the owner", "what is a viewer"; changing someone's role opens Family
    if ROLE.search(s) and no_amount and not STRONG.search(s) and not re.search(r"\baccount\b|கணக்க", s):
        if PEOPLE.search(s) and re.search(r"\b(make|change|set|give|turn|remove)\b|ஆக்கு|மாத்து|மாற்று", s):
            return Plan("book_manage", {"screen": "family"})
        if re.search(r"\b(what (is|are|does) (a |an |the )?(viewer|member|owner)s?|difference|explain|roles)\b|வித்தியாசம்|என்றால்|னா என்ன", s):
            return Plan("roles_help", {})
        if question or re.search(r"\bmy\b|\bcan i\b|\bam i\b|என்னோட|என்|நான்", s):
            return Plan("my_role", {})

    # 3. books and sharing (said with "book" / "share" / "member" words)
    plan = _books(s, tokens, ctx, question)
    if plan:
        return plan

    # 4. net worth, statements, card due
    if NET_WORTH.search(s):
        return Plan("net_worth", {})
    loan, loan_score = match_named(tokens, [l for l in ctx.loans]) if ctx.loans else (None, 0.0)
    if STATEMENT.search(s):
        account, _span = find_account(tokens, ctx)
        if loan is not None and (account is None or LOAN.search(s)):
            return Plan("statement", {"loan_id": loan.id, "period": _period(s) or "all"})
        if account is None:
            return None  # "show my history": the entries screen, as before
        return Plan("statement", {"account_id": account.id, "period": _period(s) or "month"})
    if CARD_DUE.search(s) and not LOAN.search(s):
        return Plan("card_due", {})

    loan_words = bool(LOAN.search(s))
    strong = bool(STRONG.search(s))

    # 5. transfers between own accounts
    if TRANSFER_Q.search(s) and not loan_words:
        return Plan("transfer_query", {"period": _period(s) or "month"})
    plan = _transfer(s, tokens, ctx, loan_words, question)
    if plan:
        return plan

    # 6. loans
    if loan is None and not strong:
        # "interest" / "returned" / "EMI" alone is a normal entry (or the usual question);
        # "how much interest did I pay" with loans in the book is about them (interest got is
        # income, which the usual question already counts)
        if question and ctx.loans and _metric(s) == "interest" and find_amount(s) is None and \
                re.search(r"\b(paid|pay|paying)\b|கட்டின|கட்டிய|செலுத்தின", s) and not re.search(r"\b(fd|deposit|savings|rd)\b|டெபாசிட்", s):
            return Plan("loans_summary", {"loan_id": None, "metric": "interest_paid", "direction": None,
                                          "period": _period(s) or "all"})
        return _open_or_help(s, ctx)
    if loan is None and BANK_LOAN.search(s) and not (question and not find_amount(s)):
        return None  # "home loan EMI 18500", "நகைக்கடன் வட்டி 3500 கட்டினேன்": an expense
    if not loan_words and loan is not None:
        # only the name of a loan: "Ravi returned 2000", "how much does Ravi owe"
        if not (BACK_IN.search(s) or BACK_OUT.search(s) or question or _metric(s)):
            return None
    return _loans(s, tokens, text, ctx, loan, question)


def _books(s: str, tokens: list[str], ctx: TalkCtx, question: bool) -> Plan | None:
    book_words = bool(BOOK.search(s))
    share_words = bool(SHARE.search(s))
    if MEMBERS_Q.search(s):
        return Plan("members", {})
    if not (book_words or share_words):
        return None
    if find_amount(s) is not None or re.search(r"\d", s):
        return None  # "bought a book 300", "shared the bill 500": entries
    if share_words or (PEOPLE.search(s) and book_words and re.search(r"\b(add|invite|give|with)\b|சேர்|அழை|கூட|நீக்கு", s)):
        if re.search(r"\brename\b|பெயர", s):
            return Plan("book_manage", {"screen": "books"})
        if LEAVE.search(s):
            return Plan("leave_book", {})
        if REMOVE_MEMBER.search(s) or re.search(r"\b(change|make)\b.*\b(role|viewer|owner|member)\b", s):
            return Plan("book_manage", {"screen": "family"})
        if WHO.search(s) and not re.search(r"\b(invite|add|share)\b|அழை|சேர்|பகிர்", s):
            return Plan("members", {})
        return Plan("share", {})
    # book words only
    book, _score = match_named(tokens, ctx.books, 0.8) if ctx.books else (None, 0)
    create = re.search(r"\b(new|create|make|start|add|set ?up|separate)\b|புதிய|புது|உருவாக்கு|தொடங்கு|தனி|\bpudhu\b|\bputhu\b", s)
    if create or (re.search(r"\banother\b|இன்னொரு", s) and not SWITCH.search(s)):
        return Plan("book_new", {})
    if re.search(r"\b(rename|delete|remove|edit)\b|நீக்கு|டெலீட்", s) or (re.search(r"\bname\b|பெயர", s) and not question):
        return Plan("book_manage", {"screen": "books"})
    if LEAVE.search(s):
        return Plan("leave_book", {})
    if re.search(r"\bhow many\b|\b(my|all|list)\b.*\bbooks\b|எத்தனை புத்தக|எல்லா புத்தக|புத்தகங்கள்|"
                 r"\b(ethana|ethanai|ellam|ella)\b.*\bbooks?\b|\bbooks?\b.*\b(ellam|list)\b|\bwhich books\b", s):
        return Plan("book_list", {})
    if book is not None and book.id != ctx.book_id and (SWITCH.search(s) or not question):
        return Plan("book_switch", {"book_id": book.id})
    if re.search(r"\bwho\b|\bwhom\b|யார", s):
        return Plan("members", {})
    if SWITCH.search(s) and not WHICH.search(s):
        return Plan("book_switch", {"book_id": None})
    if WHICH.search(s) or question:
        return Plan("book_which", {})
    return Plan("book_list", {})


_BARE_TRANSFER = _rx(r"\btransfer(red)?\b", r"\bmove\b", r"\bmoved\b", r"மாற்ற", r"மாத்த", r"டிரான்ஸ்ஃபர்", r"ட்ரான்ஸ்பர்", r"டிரான்ஸ்பர்")
_TRANSFER_FILLER = set("""
transfer transferred move moved money some amount cash rs rupees rupee i want to need please a an the do make can you my
பணம் பணத்தை மாற்று மாற்ற மாத்து மாத்த மாற்றணும் மாத்தணும் வேண்டும் வேணும் ரூபாய் ரூபா டிரான்ஸ்ஃபர் ட்ரான்ஸ்பர் டிரான்ஸ்பர் பண்ணு
பண்ணணும் கொஞ்சம் panam transfer pannu pannanum
""".split())


def _transfer(s: str, tokens: list[str], ctx: TalkCtx, loan_words: bool, question: bool) -> Plan | None:
    if question and not re.search(r"\b(can you|please)\b", s):
        return None
    if NOT_TRANSFER.search(s) and not CARD_BILL.search(s):
        return None
    if not (TRANSFER_VERB.search(s) or WITHDRAW.search(s) or DEPOSIT.search(s) or CARD_BILL.search(s)):
        return None
    found = _accounts_in_order(tokens, ctx)
    amount = find_amount(s)
    by_type = lambda kind: next((a for a in ctx.accounts if a.type == kind and a.is_default), None) or next(  # noqa: E731
        (a for a in ctx.accounts if a.type == kind), None)
    from_acc = to_acc = None
    if CARD_BILL.search(s):
        card = next((a for a, _ in found if a.type == "CREDIT_CARD"), None) or by_type("CREDIT_CARD")
        bank = next((a for a, _ in found if a.type != "CREDIT_CARD"), None) or by_type("BANK")
        if card is None:
            return None
        from_acc, to_acc = bank, card
    elif WITHDRAW.search(s) and len(found) < 2:
        from_acc = found[0][0] if found and found[0][0].type != "CASH" else by_type("BANK")
        to_acc = by_type("CASH")
    elif DEPOSIT.search(s) and len(found) < 2:
        from_acc = by_type("CASH")
        to_acc = found[0][0] if found and found[0][0].type != "CASH" else by_type("BANK")
    elif len(found) >= 2:
        (a, sa), (b, sb) = found[0], found[1]
        # "to A from B", "Bக்கு Aல இருந்து": the marker decides; otherwise the first said is the source
        before_a = tokens[sa[0] - 1] if sa[0] else ""
        after_a = tokens[sa[1]] if sa[1] < len(tokens) else ""
        a_is_to = before_a in ("to", "into") or tokens[sa[1] - 1].endswith(("க்கு", "kku")) or after_a in ("க்கு",)
        b_from = (tokens[sb[0] - 1] if sb[0] else "") == "from" or tokens[sb[1] - 1].endswith(("இருந்து", "லிருந்து")) or \
            (sb[1] < len(tokens) and tokens[sb[1]] in ("இருந்து", "லிருந்து"))
        from_acc, to_acc = (b, a) if a_is_to or b_from else (a, b)
    elif loan_words:
        return None  # a loan payment, handled with the loans
    elif not found and _BARE_TRANSFER.search(s) and all(
            t in _TRANSFER_FILLER or re.match(r"^\d", t) or _number_word(t) for t in tokens):
        # "transfer money", "move 500": nothing but the wish; the accounts are asked for
        return Plan("transfer", {"amount": amount, "from_id": None, "to_id": None, "complete": False})
    elif len(found) == 1 and re.search(r"\b(transfer|move|shift)( \d+| rs| money| some)* (to|into)\b", s):
        return Plan("transfer", {"amount": amount, "from_id": None, "to_id": found[0][0].id, "complete": False})
    else:
        return None
    if from_acc is None or to_acc is None or from_acc.id == to_acc.id:
        return Plan("transfer", {"amount": amount, "from_id": from_acc.id if from_acc else None,
                                 "to_id": to_acc.id if to_acc else None, "complete": False})
    date = p.entry_date(s, _parser_ctx(ctx))
    return Plan("transfer", {"amount": amount, "from_id": from_acc.id, "to_id": to_acc.id,
                             "date": date.isoformat() if date else None, "complete": amount is not None})


def _loans(s: str, tokens: list[str], text: str, ctx: TalkCtx, loan: LoanRef | None, question: bool) -> Plan | None:
    direction = _direction_said(s)
    metric = _metric(s)
    open_loans = [l for l in ctx.loans if not l.closed]

    amount_said = find_amount(s) is not None
    if not loan and not amount_said and re.search(r"\bhow (do|does|can|to)\b|\bexplain\b|\bwork|எப்படி|\beppadi\b", s) \
            and not re.search(r"\bhow much\b|\bhow many\b|எவ்வளவு|எத்தனை", s):
        return Plan("help", {"topic": "loans"})
    asks_detail = question and metric in ("due_date", "overdue", "interest", "count", "repaid", "given")
    if not loan and not asks_detail and (LOAN_LIST.search(s) or re.search(r"\b(loans|கடன்கள்)\b", s) and not question and not metric):
        return Plan("loan_list", {"direction": direction})

    # money coming back / going back on a loan not named: the one open loan that way, or ask
    new_loan = (LEND.search(s) or BORROW.search(s)) and not RETURN_WORDS.search(s) and \
        (find_rate(s)[0] is not None or not re.search(r"\binterest\b|வட்டி|\bvatti\b", s) or re.search(r"கடன் (கொடுத்தேன்|குடுத்தேன்)|கடனா (கொடுத்தேன்|குடுத்தேன்)", s))
    interest_paid = re.search(r"\binterest\b|வட்டி|\bvatti\b", s) and (BACK_IN.search(s) or BACK_OUT.search(s)) and not new_loan
    if loan is None and (RETURN_WORDS.search(s) or interest_paid) and amount_said and not question:
        guess = "LENT" if direction == "LENT" or (direction is None and BACK_IN.search(s) and not re.search(r"\bi (returned|repaid|paid)\b|ேன்\b", s)) else "BORROWED"
        candidates = [l for l in open_loans if l.direction == guess]
        if not candidates:
            return None  # no such loan in the book: a normal entry, as before
        rate, period, kind, span = find_rate(s)
        when = p.entry_date(s, _parser_ctx(ctx))
        account, _span = find_account(tokens, ctx)
        base = {"amount": find_amount(s, span), "account_id": account.id if account else None, "date": when.isoformat() if when else None}
        if len(candidates) == 1:
            return Plan("loan_pay", {**base, "loan_id": candidates[0].id})
        return Plan("loan_pay", {**base, "loan_id": None, "direction": guess})

    # questions: what is owed, interest, due dates, counts
    if question or (metric and not amount_said and not re.search(r"\d", s) and not (EDIT.search(s) and loan is not None)):
        if metric == "interest":
            if re.search(r"\b(paid|pay|paying|spent|gave)\b|கட்டின|கட்டிய|செலுத்தின|கொடுத்த வட்டி", s) or direction == "BORROWED":
                metric = "interest_paid"
            elif re.search(r"\b(got|received|earned|collected|get|receive|earn|income)\b|வந்த வட்டி|கிடைச்ச|கிடைத்த|வாங்கின வட்டி", s) or direction == "LENT":
                metric = "interest_got"
            else:
                metric = "interest_all"
        return Plan("loan_query" if loan else "loans_summary", {
            "loan_id": loan.id if loan else None, "metric": metric or "owed", "direction": direction,
            "period": _period(s) or "all",
        })

    if loan is not None and DELETE.search(s):
        return Plan("loan_delete", {"loan_id": loan.id})
    if REOPEN.search(s):
        return Plan("loan_reopen", {"loan_id": loan.id if loan else None})
    if CLOSE.search(s) and not amount_said:
        return Plan("loan_close", {"loan_id": loan.id if loan else None})
    if (EDIT.search(s) or RENAME.search(s)) and loan is not None and \
            not re.search(r"\b(paid|returned|repaid|gave|got)\b|கொடுத்த|தந்த", s):
        return Plan("loan_edit", {"loan_id": loan.id, **_edit_fields(text, s, ctx)})
    if DELETE.search(s) and loan is None:
        return Plan("loan_list", {"direction": direction})

    rate, period, kind, span = find_rate(s)
    amount = find_amount(s, span)
    when = p.entry_date(s, _parser_ctx(ctx))
    account, _span = find_account(tokens, ctx)
    base = {"amount": amount, "account_id": account.id if account else None, "date": when.isoformat() if when else None}

    # a payment on a known loan, or "more" on it
    if loan is not None:
        lent = loan.direction == "LENT"
        verb = "LENT" if LEND.search(s) and not LENT_ME.search(s) else "BORROWED" if BORROW.search(s) or LENT_ME.search(s) else None
        topup = (verb == loan.direction and not RETURN_WORDS.search(s)) or \
            (direction == loan.direction and not (BACK_IN.search(s) or BACK_OUT.search(s)))
        if topup and direction in (None, loan.direction):
            return Plan("loan_new", {**base, "direction": loan.direction, "name": loan.name, "loan_id": loan.id})
        if direction is not None and direction != loan.direction and not (BACK_IN.search(s) or BACK_OUT.search(s)):
            pass  # "borrowed from Ravi" while Ravi's loan is money lent: a new loan the other way
        elif (lent and (BACK_IN.search(s) or BACK_OUT.search(s))) or (not lent and (BACK_OUT.search(s) or BACK_IN.search(s))):
            return Plan("loan_pay", {**base, "loan_id": loan.id})

    if direction is None:
        # a payment with the person not found ("got 2000 back from someone"), or just "loan"
        if BACK_IN.search(s) or BACK_OUT.search(s):
            guess = "LENT" if BACK_IN.search(s) and not re.search(r"\bi (returned|repaid|paid)\b|ேன்\b", s) else "BORROWED"
            candidates = [l for l in open_loans if l.direction == guess]
            if len(candidates) == 1:
                return Plan("loan_pay", {**base, "loan_id": candidates[0].id})
            if not candidates:
                return None  # no such loan in the book: a normal entry
            return Plan("loan_pay", {**base, "loan_id": None, "direction": guess})
        return Plan("loan_list", {"direction": None}) if not amount else Plan("loan_new", {
            **base, "direction": None, "name": guess_name(text, s, "LENT")})

    name = guess_name(text, s, direction)
    same = None
    if name:
        named, _sc = match_named(name.lower().split(), [l for l in open_loans if l.direction == direction])
        same = named
    return Plan("loan_new", {
        **base, "direction": direction, "name": same.name if same else name, "loan_id": same.id if same else None,
        "rate": rate, "rate_period": period, "interest_kind": kind,
    })


RENAME = _rx(r"\brename\b", r"\bname\b.*\bto\b", r"பெயரை", r"பேரை", r"\bper(a|ai) maathu\b")
_DUE = _rx(r"\bdue\b", r"\bdeadline\b", r"\bby\b", r"\btill\b", r"\buntil\b", r"கடைசி தேதி", r"தவணை தேதி", r"க்குள்")


def _coming(day: date, today: date) -> date:
    """A due date is ahead: "the 15th" said on the 20th is next month's, "15 March" said in
    December is next year's (the date words give the latest one that has passed)."""
    if day >= today:
        return day
    try:
        if (today - day).days > 62:
            return day.replace(year=day.year + 1)
        while day < today:
            day = day.replace(year=day.year + day.month // 12, month=day.month % 12 + 1)
    except ValueError:  # the 31st of a short month, 29 February
        pass
    return day


def _edit_fields(text: str, s: str, ctx: TalkCtx) -> dict:
    """What a "change Ravi's loan ..." sentence changes: the interest, the due date, the name."""
    out: dict = {}
    rate, period, kind, _span = find_rate(s)
    if rate is not None:
        out.update(rate=rate, rate_period=period)
    if _COMPOUND.search(s):
        out["interest_kind"] = "COMPOUND"
    elif re.search(r"\bsimple\b|தனி வட்டி|சாதாரண வட்டி", s):
        out["interest_kind"] = "SIMPLE"
    if _DUE.search(s):
        days = p.day_dates(s.split(), _parser_ctx(ctx))
        if len(days) == 1:
            day = days[0][0]
            out["due_date"] = _coming(day, ctx.today).isoformat()
    m = re.search(r"\b(?:rename|name)\b.*?\b(?:to|as)\s+(.+)$", text.strip(), re.I)
    if m:
        new = re.sub(r"[^\w\s஀-௿]", " ", m.group(1)).strip()
        if new and not re.match(r"^\d", new):
            out["new_name"] = new[:60]
    return out


def talk_ctx(ctx: Context) -> TalkCtx:
    """The parser's Context as these rules use it."""
    return TalkCtx(today=ctx.today, lang=ctx.lang, accounts=ctx.accounts, loans=list(ctx.loans), books=list(ctx.books),
                   book_id=ctx.book_id, default_account_id=ctx.default_account_id)


_SAID_LENT = _rx(r"\b(lent|lend|gave|given|i gave)\b", r"கொடுத்தேன்", r"குடுத்தேன்", r"தந்தேன்", r"\b(koduthen|kuduthen)\b")
_SAID_BORROWED = _rx(r"\b(borrowed|borrow|took|taken|i took|got)\b", r"வாங்கினேன்", r"வாங்கிட்டேன்", r"\b(vaanginen|vanginen)\b")
_FROM = _rx(r"\bfrom\b", r"இருந்து", r"லிருந்து", r"\bfrom (the )?\w+$")
_ANSWER_STOP = _NAME_STOP | {"its", "it", "is", "was", "name", "called", "named", "person", "loan", "yes", "no", "ok", "okay",
                             "sir", "madam", "பெயர்", "பேர்", "அவர்", "அவன்", "அவள்", "கூட", "உடன்"}


def answer(text: str, ctx: Context) -> dict:
    """While a loan, payment or transfer is being built (ctx.money): what this sentence adds
    or corrects. "Ravi" -> {"name": "Ravi"}; "5000 from bank" -> {"amount": 5000, "account_id": 2};
    "no, I borrowed it" -> {"direction": "BORROWED"}. An empty dict: nothing for the draft."""
    draft = ctx.money or {}
    kind, have = draft.get("kind") or "", draft.get("args") or {}
    s = p.normalise(text.replace("%", " percent "))
    if not s:
        return {}
    tokens = s.split()
    talk = talk_ctx(ctx)
    out: dict = {}
    span = None
    if kind in ("loan_new", "loan_edit"):
        out.update(_edit_fields(text, s, talk) if kind == "loan_edit" else {})
        rate, period, rate_kind, span = find_rate(s)
        if rate is not None:
            out.update(rate=rate, rate_period=period)
            if kind == "loan_new":
                out["interest_kind"] = rate_kind
        elif kind == "loan_new" and _COMPOUND.search(s):
            out["interest_kind"] = "COMPOUND"
    if kind in ("loan_new", "loan_pay", "transfer"):
        amount = find_amount(s, span)
        if amount is not None:
            out["amount"] = amount
        when = p.entry_date(s, _parser_ctx(talk))
        if when:
            out["date"] = when.isoformat()
    if kind == "transfer":
        found = _accounts_in_order(tokens, talk)
        if len(found) >= 2:
            out.update(from_id=found[0][0].id, to_id=found[1][0].id)
        elif found:
            account = found[0][0]
            said_from = _FROM.search(s) and not re.search(r"\bto\b|க்கு", s)
            out["from_id" if said_from or (have.get("to_id") and not have.get("from_id")) else "to_id"] = account.id
    elif kind in ("loan_new", "loan_pay"):
        account, _span = find_account(tokens, talk)
        if account is not None:
            out["account_id"] = account.id
    if kind == "loan_new":
        direction = _direction_said(s) or ("BORROWED" if _SAID_BORROWED.search(s) and not _SAID_LENT.search(s) else
                                           "LENT" if _SAID_LENT.search(s) and not _SAID_BORROWED.search(s) else None)
        if direction and direction != have.get("direction"):
            out["direction"] = direction
    if kind.startswith("loan") and not have.get("loan_id"):
        open_loans = [l for l in talk.loans if not l.closed or kind in ("loan_reopen", "loan_delete")]
        loan, _score = match_named(tokens, open_loans) if open_loans else (None, 0.0)
        if loan is not None and kind != "loan_new":
            out["loan_id"] = loan.id
        elif kind == "loan_new" and not have.get("name") and p.control_intent(text, tokens=tokens) is None:
            name = guess_name(text, s, have.get("direction") or "LENT") if "account_id" not in out else None
            if not name and not out:
                words = [w for w in re.sub(r"[^\w\s஀-௿]", " ", text).split()
                         if w.lower() not in _ANSWER_STOP and not re.match(r"^\d", w) and not _number_word(w.lower())]
                name = " ".join(words[:3])
                name = name[:1].upper() + name[1:] if name.isascii() else name
            if name:
                out["name"] = name[:60]
    return out


_OPEN_VERB = _rx(r"\b(open|go to|goto|take me to|show|show me|navigate|launch|where is|where can i|how (do|can) i|how to|i want to|"
                r"i need to|help me|can i|let me)\b", r"திற", r"காட்டு", r"காமி", r"போ(?:$|\s)", r"போங்க", r"எங்க", r"எப்படி", r"வேணும்",
                r"\b(open pannu|kaatu|kaami|eppadi)\b")


def _open_or_help(s: str, ctx: TalkCtx) -> Plan | None:
    """Something about another part of the app: open that screen, or say it can't be done.
    Only with a verb that asks for it ("open settings", "how do I add an account"), so
    a normal entry that mentions a word ("home rent 5000") is left alone."""
    if find_amount(s) is not None:
        return None
    if UNSUPPORTED.search(s) and (_OPEN_VERB.search(s) or _is_question(s) or re.search(r"\b(can|want|need)\b", s)):
        return Plan("unsupported", {})
    # the accounts screens, said with what is to be done there
    if re.search(r"\bhow (do|can|to) i\b|\bhow to\b|\bwhere\b|\b(page|form|screen)\b|எப்படி|எங்க|பக்கம்|படிவம்|திற", s) and OPEN_SCREENS[1][1].search(s):
        return Plan("open", {"path": "/accounts/new"})  # a plain "add a bank account" is added by voice, as before
    if re.search(r"\bmove money\b|\btransfer (page|form|screen)\b|பணம் மாற்று", s):
        return Plan("open", {"path": "/accounts/transfer"})
    if re.search(r"\b(edit|rename|delete|remove|change)\b.*\baccount\b|\bdefault account\b|கணக்கை (மாத்து|மாற்று|நீக்கு|திருத்து)|கணக்கு பெயர", s) and \
            not re.search(r"\b(it|that|this entry|last entry|the entry)\b", s):
        return Plan("open", {"path": "/accounts"})
    if not _OPEN_VERB.search(s):
        return None
    if any(re.search(pattern, s) for _page, pattern in p._OPEN):
        return None  # home / history / accounts / settings: the usual "open" answer
    for path, rx in OPEN_SCREENS:
        if path != "/accounts/new" and rx.search(s):
            return Plan("open", {"path": path})
    return None
