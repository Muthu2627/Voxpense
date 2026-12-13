"""Gemini function-calling understander. OWNER: Muthu.

Contract (see engine.py): understand(text, ctx) -> ToolCall | None.

The model gets the sentence, today's date, the book's accounts and categories
(ids, names, keywords) and, during a follow-up, the draft card. It must answer
with exactly one tool call:

    create_transaction(type, amount, account_id, category_id, date, note)
    fetch_report(metric, period, account_id, category_id)
    loan(...) / transfer(...) / account_report(...) / book(...)   -> ToolCall("money", {kind, args})
    not_understood(reason)                   -> returned as None

It never calculates totals and never writes reply text: routers/ai.py checks
every id against the database and builds the reply from templates.py.

engine.get_understander() chains: Gemini -> backup Gemini -> rule-based parser. A model
that times out, is rate limited (HTTP 429) or errors raises, and the chain
moves on to the next one.
"""

from __future__ import annotations

import json
import logging
import re
from functools import lru_cache
from typing import Any

from .engine import Context, ToolCall

log = logging.getLogger("voxpense.ai")

PERIODS = ["today", "yesterday", "week", "prevWeek", "month", "lastMonth", "all", "custom"]
METRICS = ["total_expense", "total_income", "balance", "total_balance", "left", "top_category", "lowest_category",
           "largest_expense", "smallest_expense", "count", "top_income_category", "lowest_income_category",
           "largest_income", "smallest_income"]
ACCOUNT_TYPES = ["CASH", "BANK", "DEBIT_CARD", "UPI", "CREDIT_CARD", "LOAN", "INVESTMENT", "OTHER"]
CHAT_TOPICS = ["greeting", "how_are_you", "thanks", "who_are_you", "help", "bye", "praise", "sorry", "date"]
INTENTS = ["confirm", "cancel", "undo", "close", "list_options"]
PAGES = ["add", "history", "home", "accounts", "settings"]
LOAN_ACTIONS = {"new": "loan_new", "pay": "loan_pay", "close": "loan_close", "reopen": "loan_reopen",
                "delete": "loan_delete", "edit": "loan_edit", "ask": "loan_query", "list": "loan_list", "help": "help"}
LOAN_METRICS = ["owed", "interest", "interest_paid", "interest_got", "due_date", "overdue", "repaid", "given", "count"]
MONEY_PERIODS = PERIODS[:-1] + ["year", "lastYear"]
REPORTS = {"statement": "statement", "net_worth": "net_worth", "card_due": "card_due"}
BOOK_ACTIONS = {"switch": "book_switch", "which": "book_which", "list": "book_list", "new": "book_new",
                "rename_or_delete": "book_manage", "share": "share", "members": "members", "my_role": "my_role",
                "roles_help": "roles_help", "leave": "leave_book", "change_member": "book_manage"}


class AiBusy(Exception):
    """Every model refused (rate limit or outage). Kept for routers/ai.py; the
    chain in engine.py falls back to the parser instead of raising it."""


class ModelFailed(Exception):
    """This model could not answer; the chain tries the next understander."""


# --- tools ---------------------------------------------------------------------
# Plain JSON Schema. Fields that were not said are simply left out.

TOOLS: list[dict[str, Any]] = [
    {
        "name": "create_transaction",
        "description": (
            "Add a new expense or income entry, or change fields of the draft entry. "
            "Include only the fields the user actually said; leave the others out."
        ),
        "parameters_json_schema": {
            "type": "object",
            "properties": {
                "type": {"type": "string", "enum": ["EXPENSE", "INCOME"],
                         "description": "Only when the words say it: EXPENSE for spent / paid / gave, INCOME for "
                                        "got / received / earned / credited. Otherwise leave it out."},
                "amount": {"type": "number",
                           "description": "Rupees as a number. 'two fifty' = 250, 'ஒன்றரை லட்சம்' = 150000."},
                "account_id": {"type": "integer", "description": "id from the Accounts list."},
                "category_id": {"type": "integer", "description": "id from the Categories list."},
                "category_said": {"type": "string",
                                  "description": "The user named a category that is NOT in the list (or one of the "
                                                 "other kind, e.g. food as income): their word for it."},
                "account_said": {"type": "string",
                                 "description": "The user named an account that is NOT in the list: their word."},
                "date": {"type": "string", "description": "YYYY-MM-DD. Leave out for today."},
                "note": {"type": "string",
                         "description": "2 to 4 words in English saying what it was for, e.g. 'Lunch', 'Bus ticket'."},
                "item": {"type": "integer",
                         "description": "Only when there are several draft entries: the number of the draft this "
                                        "sentence changes (1, 2, ...)."},
            },
        },
    },
    {
        "name": "create_transactions",
        "description": "Two or more separate entries said in one sentence ('lunch 200 cash, petrol 500 card, "
                       "milk 40'). One item per entry, each with only the fields said for it.",
        "parameters_json_schema": {
            "type": "object",
            "properties": {
                "items": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "type": {"type": "string", "enum": ["EXPENSE", "INCOME"]},
                            "amount": {"type": "number"},
                            "account_id": {"type": "integer"},
                            "category_id": {"type": "integer"},
                            "date": {"type": "string", "description": "YYYY-MM-DD. Leave out for today."},
                            "note": {"type": "string"},
                        },
                    },
                },
            },
            "required": ["items"],
        },
    },
    {
        "name": "fetch_report",
        "description": "The user asks a question about their money: how much was spent or received, or a balance.",
        "parameters_json_schema": {
            "type": "object",
            "properties": {
                "metric": {"type": "string", "enum": METRICS,
                           "description": "total_expense = money spent; total_income = money received; "
                                          "balance = money in ONE named account now; total_balance = all accounts "
                                          "together now ('overall balance', 'மொத்த இருப்பு', 'how much money do I "
                                          "have'); left = income minus spending in the period ('how much did I "
                                          "save', 'மீதம் எவ்வளவு'); top_category = which category had the most "
                                          "spending ('highest spending category', 'எதுக்கு அதிகம் செலவு'); "
                                          "lowest_category = which category had the least spending ('lowest', "
                                          "'lesser expense', 'least spent', 'குறைவா'); largest_expense = the "
                                          "single biggest entry; smallest_expense = the single smallest entry, only "
                                          "when they ask for one entry or transaction; count = how many entries; "
                                          "top_income_category = which income source brought the most ('highest "
                                          "income', 'where did most money come from', 'அதிக வருமானம்'); "
                                          "lowest_income_category = which income source brought the least ('lowest "
                                          "income', 'குறைந்த வருமானம்'); largest_income / smallest_income = the single "
                                          "biggest / smallest income entry ('biggest salary credit', 'பெரிய வரவு'). "
                                          "When the question is about income, earnings or money received (income, "
                                          "earned, got, வருமானம், வரவு), use the *_income metrics, never the spending "
                                          "ones. Words like less, lesser, lowest, least, minimum, smallest, குறைவு, "
                                          "கம்மி NEVER mean top_category or largest_expense."},
                "period": {"type": "string", "enum": PERIODS,
                           "description": "week = this week, prevWeek = last week, month = this month, "
                                          "lastMonth = last month, custom = the dates in from_date / to_date "
                                          "('from 12 to 20 November', 'on the 14th', '14ஆம் தேதி', '12 முதல் 20 "
                                          "வரை'). Default month."},
                "from_date": {"type": "string", "description": "YYYY-MM-DD, only with period custom."},
                "to_date": {"type": "string", "description": "YYYY-MM-DD, only with period custom (same as from_date "
                                                              "for one day)."},
                "account_id": {"type": "integer"},
                "category_id": {"type": "integer"},
            },
            "required": ["metric"],
        },
    },
    {
        "name": "change_transaction",
        "description": "Change or delete an entry that is ALREADY SAVED ('delete the last entry', 'remove "
                       "yesterday's lunch', 'change the petrol to 600', 'நேத்து லஞ்ச 250 ஆக மாத்து', 'கடைசி "
                       "பதிவை நீக்கு'). find_* describe which entry; new_* the new values (edit only).",
        "parameters_json_schema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["edit", "delete"]},
                "which": {"type": "string", "enum": ["last", "match", "shown"],
                          "description": "last = the most recently added entry; match = the one fitting find_*; "
                                         "shown = the entry the app just read out ('delete it', 'change it to 300', "
                                         "'அதை நீக்கு')."},
                "find_category_id": {"type": "integer"},
                "find_account_id": {"type": "integer"},
                "find_amount": {"type": "number"},
                "find_date": {"type": "string", "description": "YYYY-MM-DD"},
                "new_amount": {"type": "number"},
                "new_account_id": {"type": "integer"},
                "new_category_id": {"type": "integer"},
                "new_date": {"type": "string", "description": "YYYY-MM-DD"},
                "new_note": {"type": "string"},
            },
            "required": ["action", "which"],
        },
    },
    {
        "name": "control",
        "description": "The user answers the app instead of giving an entry: confirm = yes / save / okay "
                       "(சரி, ஆமா, சேமி, போடு, ok pannu, save pannunga); cancel = no / don't save (வேண்டாம், "
                       "இல்லை, ரத்து); undo = take back the entry just saved, right after 'Saved' (அழி, அழிச்சிடு, "
                       "அதை நீக்கு, undo பண்ணு, remove it, தப்பா போட்டுட்டேன்); close = close the panel (மூடு); "
                       "list_options = asks what the choices are (என்னென்ன இருக்கு, list, options).",
        "parameters_json_schema": {
            "type": "object",
            "properties": {"intent": {"type": "string", "enum": INTENTS}},
            "required": ["intent"],
        },
    },
    {
        "name": "app_action",
        "description": "The user asks the app to do something rather than record money: open a page "
                       "('open the form', 'படிவத்தைத் திற', 'show history', 'show transactions', 'பதிவுகளைக் காட்டு', 'go home', "
                       "'open accounts', 'settings') or change the app language ('switch to English', "
                       "'தமிழ்ல பேசு', 'change language to Tamil').",
        "parameters_json_schema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["open", "set_language"]},
                "page": {"type": "string", "enum": PAGES,
                         "description": "add = the form to add an entry; history = the list of entries (the Transactions page)."},
                "language": {"type": "string", "enum": ["en", "ta"]},
            },
            "required": ["action"],
        },
    },
    {
        "name": "create_account",
        "description": "Add a NEW account (a bank, card, wallet, UPI app or loan) to the book: 'add a bank account "
                       "called SBI', 'new credit card ICICI, 12000 due', 'புது கணக்கு சேர் இந்தியன் பேங்க்', 'புதுசா "
                       "ஒரு அக்கவுண்ட் கிரியேட் பண்ணு', 'account create pannu'. Creating an account is this tool, "
                       "never opening the Accounts page. Not for money going into an existing account.",
        "parameters_json_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "The account's name as the user said it ('SBI Savings')."},
                "type": {"type": "string", "enum": ACCOUNT_TYPES,
                         "description": "BANK for a savings/current account; CREDIT_CARD; DEBIT_CARD; UPI for "
                                        "GPay/PhonePe/Paytm wallets; CASH for a cash box or purse; LOAN; INVESTMENT."},
                "opening": {"type": "number",
                            "description": "Starting balance in rupees; for a credit card or loan, the amount owed."},
            },
        },
    },
    {
        "name": "find_entries",
        "description": "The user wants to hear saved ENTRIES themselves, not a total: 'what was my last entry', "
                       "'read yesterday's entries', 'when did I last buy milk', 'details of today's petrol', "
                       "'கடைசி பதிவு என்ன', 'நேத்து என்னென்ன செலவு பண்ணேன்'.",
        "parameters_json_schema": {
            "type": "object",
            "properties": {
                "which": {"type": "string", "enum": ["last", "all"],
                          "description": "last = only the newest matching entry ('last entry', 'when did I last'); "
                                         "all = every matching entry in the period."},
                "period": {"type": "string", "enum": PERIODS},
                "date": {"type": "string", "description": "YYYY-MM-DD for one day."},
                "category_id": {"type": "integer"},
                "account_id": {"type": "integer"},
                "type": {"type": "string", "enum": ["EXPENSE", "INCOME"]},
            },
        },
    },
    {
        "name": "loan",
        "description": "Money lent to or borrowed from a person (or a loan kept in the Loans list): a new loan "
                       "('lent 5000 to Ravi at 2% a month', 'ரவிக்கு 5000 கடன் கொடுத்தேன்', 'Kumar kitta 20000 kadan "
                       "vaanginen'), more money on a loan, money paid back ('Ravi returned 2000', 'மீனாவுக்கு 5000 "
                       "திருப்பி கொடுத்தேன்'), closing / writing off, reopening, deleting or changing a loan, and "
                       "questions about loans ('how much does Ravi owe', 'how much interest did I pay on loans', "
                       "'which loans are overdue', 'ரவி எவ்வளவு தரணும்'). Include only what the user said.",
        "parameters_json_schema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": list(LOAN_ACTIONS),
                           "description": "new = money lent or borrowed now (also more money on a loan in the list); "
                                          "pay = money paid back on a loan, either way; close = close or write off; "
                                          "reopen; delete; edit = change the loan's interest, due date or name; "
                                          "ask = a question about one loan or all loans; list = read the open loans "
                                          "out; help = how loans work. Leave out when the sentence only answers "
                                          "the app's question about a draft."},
                "loan_id": {"type": "integer", "description": "id from the Loans list, when the person or loan is in it."},
                "name": {"type": "string",
                         "description": "The person's (or loan's) name as said, without case endings: 'Ravi', "
                                        "'சுரேஷ்'. Needed for a person who is not in Loans."},
                "direction": {"type": "string", "enum": ["LENT", "BORROWED"],
                              "description": "LENT = the user gave the money; BORROWED = the user took it "
                                             "('Ravi lent me 500' is BORROWED). Only when the words say it."},
                "amount": {"type": "number", "description": "Rupees. Never the interest percentage."},
                "account_id": {"type": "integer",
                               "description": "id from Accounts: where the money came from or went into."},
                "date": {"type": "string", "description": "YYYY-MM-DD. Leave out for today."},
                "rate": {"type": "number", "description": "Interest percent ('2%' = 2, 'no interest' = 0)."},
                "rate_period": {"type": "string", "enum": ["MONTH", "YEAR"],
                                "description": "Percent a month or a year; leave out if not said."},
                "interest_kind": {"type": "string", "enum": ["SIMPLE", "COMPOUND"], "description": "Only when said."},
                "due_date": {"type": "string", "description": "YYYY-MM-DD the loan must be paid back by."},
                "new_name": {"type": "string", "description": "edit only: the loan's new name."},
                "metric": {"type": "string", "enum": LOAN_METRICS,
                           "description": "ask only. owed = what is still owed (default); interest_paid / "
                                          "interest_got = interest the user paid / received; interest = both, or "
                                          "the interest on one loan; due_date = when it is due; overdue = which "
                                          "are late; repaid = how much came back so far; given = how much was "
                                          "lent or borrowed in all; count = how many loans."},
                "period": {"type": "string", "enum": MONEY_PERIODS, "description": "ask only, for interest."},
            },
        },
    },
    {
        "name": "transfer",
        "description": "Money moved between the user's OWN accounts, never an expense or income: 'moved 2000 from "
                       "bank to cash', 'withdrew 5000 from ATM' (bank to cash), 'deposited 3000 in the bank' (cash to "
                       "bank), 'paid the credit card bill 8000 from SBI' (bank to card), 'பேங்க்ல இருந்து 2000 "
                       "எடுத்தேன்'. Also the question 'how much did I transfer this month' (action ask). 'Rent 5000 by "
                       "bank transfer' is an expense, not this.",
        "parameters_json_schema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["move", "ask"]},
                "amount": {"type": "number"},
                "from_account_id": {"type": "integer", "description": "id from Accounts the money leaves."},
                "to_account_id": {"type": "integer", "description": "id from Accounts the money goes into."},
                "date": {"type": "string", "description": "YYYY-MM-DD. Leave out for today."},
                "period": {"type": "string", "enum": MONEY_PERIODS, "description": "ask only."},
            },
        },
    },
    {
        "name": "account_report",
        "description": "statement = the statement / passbook / history of ONE account or loan ('show the Canara "
                       "statement', 'ரவி கடன் அறிக்கை'); net_worth = everything owned minus everything owed ('what "
                       "is my net worth', 'நிகர மதிப்பு'); card_due = when or how much the credit card bill is due.",
        "parameters_json_schema": {
            "type": "object",
            "properties": {
                "what": {"type": "string", "enum": list(REPORTS)},
                "account_id": {"type": "integer"},
                "loan_id": {"type": "integer"},
                "period": {"type": "string", "enum": MONEY_PERIODS},
            },
            "required": ["what"],
        },
    },
    {
        "name": "book",
        "description": "Books (separate notebooks, e.g. home and shop) and the people who share them: switch = go "
                       "to another book ('switch to amma's book', 'கடை புத்தகத்துக்கு மாறு'); which = which book "
                       "is open; list = the user's books; new = make a book; rename_or_delete = rename or delete a "
                       "book; share = invite someone ('share this with my wife'); members = who can see this book; "
                       "my_role = what the user may do here; roles_help = what owner / member / viewer mean; "
                       "change_member = change someone's role or remove them; leave = leave a shared book.",
        "parameters_json_schema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": list(BOOK_ACTIONS)},
                "book_id": {"type": "integer", "description": "switch only: id from the Books list."},
            },
            "required": ["action"],
        },
    },
    {
        "name": "chat",
        "description": "Small talk with the assistant, not about recording money: greeting (hi, hello, vanakkam, "
                       "வணக்கம்), how_are_you (how are you, எப்படி இருக்கீங்க, சௌக்கியமா), thanks (thank you, நன்றி), "
                       "who_are_you (who are you, your name, நீ யாரு), help (what can you do, how to use this, உதவி), "
                       "bye (bye, good night, போயிட்டு வரேன்), praise (good job, super, சூப்பர்), sorry (sorry, my "
                       "mistake, மன்னிக்கவும்), date (what is today's date or day, இன்னைக்கு என்ன தேதி).",
        "parameters_json_schema": {
            "type": "object",
            "properties": {"topic": {"type": "string", "enum": CHAT_TOPICS}},
            "required": ["topic"],
        },
    },
    {
        "name": "not_understood",
        "description": "The sentence is noise, off-topic, or has nothing about money or the app.",
        "parameters_json_schema": {"type": "object", "properties": {"reason": {"type": "string"}}},
    },
]


def build_instruction(ctx: Context) -> str:
    accounts = [{"id": a.id, "name": a.name, "type": a.type, "words": a.keywords} for a in ctx.accounts]
    categories = [{"id": c.id, "kind": c.kind, "name": c.name, "words": c.keywords} for c in ctx.categories]
    # (keywords already carry the category's name in every app language: routers/ai.py _words)
    lines = [
        "You turn one sentence from an Indian household money app into exactly one tool call.",
        "Users speak Tamil, English or a mix, written in Tamil script, English letters, or English words "
        "spelt in Tamil script (லஞ்ச் = lunch, கேஷ் = cash, பேங்க் = bank, கார்டு = card).",
        "They say numbers as words in either language ('two fifty' = 250, 'இருநூறு' = 200, 'ஐநூறு' = 500).",
        f"Today is {ctx.today.isoformat()} ({ctx.today.strftime('%A')}), Asia/Kolkata. "
        "Turn 'yesterday' (நேற்று, நேத்து), 'day before yesterday' or a weekday into YYYY-MM-DD.",
        "Speech recognition sometimes misspells words, especially Tamil (சப்பாடு for சாப்பாடு, கேஸ் for கேஷ், "
        "பெட்ரல் for பெட்ரோல்). Read for the meaning and match the closest account or category.",
        "Two or more entries in one sentence ('lunch 200 cash, petrol 500 card'): call create_transactions "
        "with one item per entry. An account said once ('all from cash') applies to every item.",
        "Use only ids from the lists below. If unsure which account or category, leave it out; never guess.",
        "If the user names an account (a bank, card, wallet or UPI app) that is not in Accounts, you MUST put "
        "their words in account_said ('sbi card', 'ICICI'), never leave it out. Same for a category that is not in "
        "Categories, or one of the other kind (food as income): put their words in category_said.",
        "Never calculate totals and never write reply text.",
        "Money lent to or borrowed from people, and what comes back on it, is the `loan` tool, never "
        "create_transaction. A bank's EMI or instalment ('home loan EMI 18500', 'நகைக்கடன் வட்டி 3500 "
        "கட்டினேன்') is a normal expense, unless a loan by that name is in Loans. 'Interest' with no loan or "
        "person ('FD interest 500') is a normal entry.",
        "Money moved between the user's own accounts is the `transfer` tool, never create_transaction.",
        "Accounts: " + json.dumps(accounts, ensure_ascii=False),
        "Categories: " + json.dumps(categories, ensure_ascii=False),
        "Loans: " + json.dumps([{"id": l.id, "name": l.name, "direction": l.direction, "closed": l.closed}
                                for l in ctx.loans], ensure_ascii=False),
    ]
    if ctx.books:
        lines.append("Books: " + json.dumps([{"id": b.id, "name": b.name, "open_now": b.id == ctx.book_id}
                                             for b in ctx.books], ensure_ascii=False))
    if ctx.money:
        tool = "transfer" if ctx.money.get("kind") == "transfer" else "loan"
        lines.append(
            f"The user is in the middle of this ({ctx.money.get('kind')}): "
            + json.dumps(ctx.money.get("args") or {}, ensure_ascii=False)
            + f". The sentence answers the app's last question or corrects it ('Ravi', '5000', 'from bank', "
              f"'no, I borrowed it', 'at 2 percent'): call `{tool}` with no action and only the fields this "
              "sentence gives. A yes, no or close is control. Only a clearly different request is another tool.")
    if ctx.pending_items:
        drafts = [{"item": i + 1, **d} for i, d in enumerate(ctx.pending_items)]
        lines += [
            "There are several draft entries: " + json.dumps(drafts, ensure_ascii=False),
            "If the sentence answers yes/no, call control. If it changes one draft ('make the petrol 600'), "
            "call create_transaction with `item` set to that draft's number and only the changed fields.",
        ]
    elif ctx.pending:
        missing = [k for k in ("amount", "account_id", "category_id") if ctx.pending.get(k) in (None, "")]
        lines += [
            "There is a draft entry: " + json.dumps(ctx.pending, ensure_ascii=False),
            ("Still missing: " + ", ".join(missing) + ". " if missing else "")
            + "The sentence answers the app's question or corrects the draft (e.g. 'make it 250', 'from bank'). "
            "Call create_transaction with only the fields this sentence gives or changes. "
            "If it is a yes, no, undo, close or 'what are the options', call control.",
        ]
    if ctx.focus:
        lines.append("The entry the app just read out (call it 'shown' in change_transaction when the user says "
                      "it / that / அதை): " + json.dumps(ctx.focus, ensure_ascii=False))
    if ctx.new_account is not None:
        lines.append("The user is adding a new account; the draft so far: " + json.dumps(ctx.new_account, ensure_ascii=False)
                     + ". If the sentence gives its name, type or starting balance, call create_account with only "
                       "those fields. A yes / no is control.")
    if ctx.history:
        turns = [f"{h.get('role', 'user')}: {h.get('text', '')}" for h in ctx.history[-6:]]
        lines.append("Conversation so far:\n" + "\n".join(turns))
    return "\n".join(lines)


# --- turning a model reply into a ToolCall ---------------------------------------


def _int(value: Any) -> int | None:
    try:
        return int(value) if value is not None and value != "" else None
    except (TypeError, ValueError):
        return None


def _money_fields(args: dict[str, Any]) -> dict[str, Any]:
    """amount, date and period, as loan and transfer calls share them."""
    out: dict[str, Any] = {}
    try:
        if args.get("amount") is not None and float(args["amount"]) > 0:
            out["amount"] = float(args["amount"])
    except (TypeError, ValueError):
        pass
    if args.get("date") and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(args["date"])):
        out["date"] = str(args["date"])
    if args.get("period") in MONEY_PERIODS:
        out["period"] = args["period"]
    return out


def to_tool_call(name: str, args: dict[str, Any] | None) -> ToolCall | None:
    args = dict(args or {})
    if name == "create_transaction":
        out: dict[str, Any] = {}
        if args.get("type") in ("EXPENSE", "INCOME"):
            out["type"] = args["type"]
        try:
            if args.get("amount") is not None and float(args["amount"]) > 0:
                out["amount"] = float(args["amount"])
        except (TypeError, ValueError):
            pass
        for key in ("account_id", "category_id"):
            if _int(args.get(key)) is not None:
                out[key] = _int(args[key])
        if args.get("date") and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(args["date"])):
            out["date"] = str(args["date"])
        if args.get("note"):
            out["note"] = str(args["note"])[:200]
        if _int(args.get("item")) is not None:
            out["item"] = _int(args["item"])
        for key in ("category_said", "account_said"):
            if args.get(key):
                out[key] = str(args[key])[:60]
        return ToolCall("create_transaction", out) if out else None
    if name == "create_transactions":
        items = [to_tool_call("create_transaction", it) for it in (args.get("items") or []) if isinstance(it, dict)]
        items = [c.args for c in items if c is not None]
        if len(items) > 1:
            return ToolCall("create_many", {"items": items})
        return ToolCall("create_transaction", items[0]) if items else None
    if name == "change_transaction":
        if args.get("action") not in ("edit", "delete"):
            return None
        find = {k[5:]: args[k] for k in ("find_category_id", "find_account_id", "find_amount", "find_date")
                if args.get(k) not in (None, "")}
        new = {k[4:]: args[k] for k in ("new_amount", "new_account_id", "new_category_id", "new_date", "new_note")
               if args.get(k) not in (None, "")}
        which = args.get("which") if args.get("which") in ("last", "shown") else "match"
        return ToolCall("change_transaction", {"action": args["action"],
                                               "which": which,
                                               "find": find, "changes": new})
    if name == "app_action":
        if args.get("action") == "set_language" and args.get("language") in ("en", "ta"):
            return ToolCall("control", {"intent": "set_language", "target": args["language"]})
        if args.get("action") == "open" and args.get("page") in PAGES:
            return ToolCall("control", {"intent": "open", "target": args["page"]})
        return None
    if name == "control":
        return ToolCall("control", {"intent": args["intent"]}) if args.get("intent") in INTENTS else None
    if name == "create_account":
        out = {}
        if args.get("name"):
            out["name"] = str(args["name"]).strip()[:60]
        if args.get("type") in ACCOUNT_TYPES:
            out["type"] = args["type"]
        try:
            if args.get("opening") is not None and float(args["opening"]) >= 0:
                out["opening"] = float(args["opening"])
        except (TypeError, ValueError):
            pass
        return ToolCall("create_account", out)
    if name == "find_entries":
        out = {"which": args.get("which") if args.get("which") in ("last", "all") else "all"}
        if args.get("period") in PERIODS:
            out["period"] = args["period"]
        if args.get("date") and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(args["date"])):
            out["date"] = str(args["date"])
        for key in ("category_id", "account_id"):
            if _int(args.get(key)) is not None:
                out[key] = _int(args[key])
        if args.get("type") in ("EXPENSE", "INCOME"):
            out["type"] = args["type"]
        return ToolCall("find_entries", out)
    if name == "loan":
        out = _money_fields(args)
        for key in ("loan_id", "account_id"):
            if _int(args.get(key)) is not None:
                out[key] = _int(args[key])
        if args.get("name"):
            out["name"] = str(args["name"]).strip()[:60]
        if args.get("new_name"):
            out["new_name"] = str(args["new_name"]).strip()[:60]
        if args.get("direction") in ("LENT", "BORROWED"):
            out["direction"] = args["direction"]
        try:
            if args.get("rate") is not None and 0 <= float(args["rate"]) <= 100:
                out["rate"] = float(args["rate"])
        except (TypeError, ValueError):
            pass
        if args.get("rate_period") in ("MONTH", "YEAR"):
            out["rate_period"] = args["rate_period"]
        if args.get("interest_kind") in ("SIMPLE", "COMPOUND"):
            out["interest_kind"] = args["interest_kind"]
        if args.get("due_date") and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(args["due_date"])):
            out["due_date"] = str(args["due_date"])
        if args.get("metric") in LOAN_METRICS:
            out["metric"] = args["metric"]
        kind = LOAN_ACTIONS.get(args.get("action"), "loan")
        if kind == "loan_query" and "loan_id" not in out and "name" not in out:
            kind = "loans_summary"
        return ToolCall("money", {"kind": kind, "args": out})
    if name == "transfer":
        out = _money_fields(args)
        if args.get("action") == "ask":
            return ToolCall("money", {"kind": "transfer_query", "args": {"period": out.get("period") or "month"}})
        for key, to in (("from_account_id", "from_id"), ("to_account_id", "to_id")):
            if _int(args.get(key)) is not None:
                out[to] = _int(args[key])
        out.pop("period", None)
        return ToolCall("money", {"kind": "transfer", "args": out})
    if name == "account_report":
        if args.get("what") not in REPORTS:
            return None
        out = {}
        if args["what"] == "statement":
            for key in ("account_id", "loan_id"):
                if _int(args.get(key)) is not None:
                    out[key] = _int(args[key])
            if args.get("period") in MONEY_PERIODS:
                out["period"] = args["period"]
        return ToolCall("money", {"kind": REPORTS[args["what"]], "args": out})
    if name == "book":
        if args.get("action") not in BOOK_ACTIONS:
            return None
        out = {}
        if args["action"] == "switch":
            out["book_id"] = _int(args.get("book_id"))
        elif args["action"] in ("rename_or_delete", "change_member"):
            out["screen"] = "family" if args["action"] == "change_member" else "books"
        return ToolCall("money", {"kind": BOOK_ACTIONS[args["action"]], "args": out})
    if name == "chat":
        return ToolCall("chat", {"topic": args.get("topic") if args.get("topic") in CHAT_TOPICS else "greeting"})
    if name == "fetch_report":
        out = {
            "metric": args.get("metric") if args.get("metric") in METRICS else "total_expense",
            "period": args.get("period") if args.get("period") in PERIODS else "month",
            "account_id": _int(args.get("account_id")),
            "category_id": _int(args.get("category_id")),
        }
        dates = [str(args.get(k)) for k in ("from_date", "to_date")
                 if args.get(k) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(args.get(k)))]
        if out["period"] == "custom":
            if not dates:
                out["period"] = "month"
            else:
                out["from_date"], out["to_date"] = min(dates), max(dates)
        return ToolCall("fetch_report", out)
    return None  # not_understood, or a tool we don't know


def parse_json_reply(text: str) -> ToolCall | None:
    """For a model that answered in text instead of a tool call:
    {"tool": "create_transaction", "args": {...}}"""
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        raise ModelFailed("no tool call and no JSON in the reply")
    try:
        data = json.loads(m.group())
    except json.JSONDecodeError as exc:
        raise ModelFailed(f"bad JSON: {exc}") from exc
    return to_tool_call(str(data.get("tool") or data.get("name") or ""), data.get("args") or data.get("arguments"))


# --- the understanders -------------------------------------------------------------


@lru_cache(maxsize=4)
def _client(api_key: str, timeout_ms: int):
    from google import genai
    from google.genai import types

    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=timeout_ms, retry_options=types.HttpRetryOptions(attempts=1)),
    )


class GeminiUnderstander:
    """One Google model with function calling."""

    def __init__(self, api_key: str, model: str = "gemini-3.5-flash-lite", name: str = "gemini",
                 timeout_ms: int = 10000, system_instruction: bool = True) -> None:
        if not api_key:
            raise ValueError("GEMINI_API_KEY is empty")
        self.api_key = api_key
        self.model = model
        self.name = name
        self.timeout_ms = timeout_ms
        # Gemma rejects a separate system instruction; set False to send it inside the message.
        self.system_instruction = system_instruction

    def understand(self, text: str, ctx: Context) -> ToolCall | None:
        from google.genai import types

        instruction = build_instruction(ctx)
        config = types.GenerateContentConfig(
            temperature=0,
            tools=[types.Tool(function_declarations=TOOLS)],
            tool_config=types.ToolConfig(function_calling_config=types.FunctionCallingConfig(mode="ANY")),
            system_instruction=instruction if self.system_instruction else None,
        )
        contents = text if self.system_instruction else f"{instruction}\n\nSentence: {text}"
        try:
            reply = _client(self.api_key, self.timeout_ms).models.generate_content(
                model=self.model, contents=contents, config=config
            )
        except Exception as exc:  # noqa: BLE001 - 429, 5xx, timeout, bad model name: try the next one
            raise ModelFailed(f"{self.model}: {type(exc).__name__}: {exc}") from exc

        return _reply_to_tool_call(reply)


def _reply_to_tool_call(reply) -> ToolCall | None:
    """The model's function call(s) -> one ToolCall. Several create_transaction calls become
    create_many. A text-only reply is read as JSON."""
    calls = [c for c in (reply.function_calls or []) if c.name]
    if not calls:
        return parse_json_reply(reply.text or "")
    creates = [to_tool_call(c.name, c.args) for c in calls if c.name == "create_transaction"]
    creates = [c for c in creates if c is not None]
    if len(creates) > 1:
        return ToolCall("create_many", {"items": [c.args for c in creates]})
    return to_tool_call(calls[0].name, calls[0].args)
