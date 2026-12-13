"""POST /api/ai: the voice loop.

    text -> [understander: Gemini -> backup Gemini -> parser] -> ToolCall -> validate against the DB
         -> ask (something missing) | confirm (complete card or cards) | answer (a question)
            | control (yes / no / undo / close said in words) | error

Loans, payments, transfers, statements, books and sharing take the same road: the
understander answers with the "money" tool and routers/ai_money.py builds the reply. A
loan or transfer with something missing is asked about by voice; the draft travels as
`money`, like `pending` does for an entry.

Nothing here writes a transaction. The frontend saves a confirmed card with
POST /api/transactions, passing request_id so the usage log closes the loop.

Follow-ups and corrections: the frontend sends back `pending` (the card so far)
and the same `request_id`. The new sentence is merged into the card. If the
card was already complete (a correction after the confirm step), the request is
marked `edited`.

Several entries in one sentence ("lunch 200 cash, petrol 500 card"): the reply
carries `cards`. Missing details are asked card by card (`item_index`), then all
cards are confirmed together. The frontend sends them back as `pending_items`.
"""

from __future__ import annotations

import logging
import re
import time
from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..ai import templates as tpl
from ..ai.engine import AccountRef, CategoryRef, Context, ToolCall, get_understander
from ..ai.wording import get_answer_writer, spoken
from ..db import get_db
from . import ai_money
from ..deps import BookCtx, book_ctx
from ..i18n import CATEGORY_NAMES, category_label
from ..ledger import (
    _conditions,
    balance_problem,
    balances_paise,
    median_amount_paise,
    resolve_period,
    spend_by,
    totals_paise,
    with_shares,
)
from ..models import Account, AccountType, AiRequest, Category, EntryKind, RequestMode, RequestOutcome, Role, Transaction
from ..schemas import AiIn, AiOut, Answer, Card, DateRange, EntryRow, NewAccount, Option, SpendRow, paise, rupees

router = APIRouter(prefix="/api", tags=["ai"], dependencies=[Depends(book_ctx)])
log = logging.getLogger("voxpense.ai")

# a tapped button while a loan, payment or transfer is being built -> the detail it fills
_MONEY_PICKS = {"loan": "loan_id", "to_account": "to_id", "from_account": "from_id", "account": "account_id"}
UNUSUAL_FACTOR = 10  # amount > 10x the category's median -> extra "Is that right?"
_TAMIL = re.compile(r"[஀-௿]")
_LATIN = re.compile(r"[A-Za-z]")


def detect_lang(text: str) -> str:
    """Script of the spoken text, for the usage log only: en, ta or mixed."""
    has_ta, has_en = bool(_TAMIL.search(text)), bool(_LATIN.search(text))
    return "mixed" if has_ta and has_en else "ta" if has_ta else "en"


def _is_complete(card: Card) -> bool:
    return card.amount is not None and card.account_id is not None and card.category_id is not None


def _cap(text: str) -> str:
    """Templates may start with a period name ("this month ..."): capitalise the sentence."""
    return text[:1].upper() + text[1:] if text else text


def _words(category: Category) -> list[str]:
    """The category's keywords plus its name in every app language, so "மளிகை" or
    "Groceries" picks it whatever language the app is in."""
    words = list(category.keywords or [])
    for lang in ["en", *CATEGORY_NAMES]:
        label = category_label(category, lang).lower()
        if label not in words:
            words.append(label)
    return words


def _context(db: Session, body: AiIn, today: date) -> Context:
    # loans and closed accounts are not for entries: the loan words handle loans (ai_money)
    accounts = [a for a in db.scalars(select(Account).order_by(Account.id)).all() if not a.is_loan and not a.is_closed]
    categories = db.scalars(select(Category).order_by(Category.sort_order, Category.id)).all()
    default_id = next((a.id for a in accounts if a.is_default), accounts[0].id if accounts else None)
    return Context(
        today=today,
        lang=body.lang,
        accounts=[AccountRef(a.id, a.name, a.type.value, list(a.keywords or []), a.is_default) for a in accounts],
        categories=[CategoryRef(c.id, c.kind.value, c.name, _words(c), c.key) for c in categories],
        default_account_id=default_id,
        pending=body.pending.model_dump(mode="json") if body.pending else None,
        pending_items=[c.model_dump(mode="json") for c in body.pending_items] if body.pending_items else None,
        history=body.history,
        focus=_focus_of(db, body.focus_id),
        new_account=body.new_account.model_dump(mode="json") if body.new_account else None,
        money=body.money if body.money and body.money.get("kind") in ai_money.DRAFTS else None,
    )


def _focus_of(db: Session, focus_id: int | None) -> dict | None:
    """The entry the last answer was about, as the understander sees it."""
    row = db.get(Transaction, focus_id) if focus_id else None
    if row is None:
        return None
    return {"id": row.id, "type": row.type.value, "amount": rupees(row.amount_paise), "account_id": row.account_id,
            "category_id": row.category_id, "date": row.date.isoformat(), "note": row.note or ""}


def _get_or_create_request(db: Session, body: AiIn, engine: str) -> AiRequest:
    req = db.get(AiRequest, body.request_id) if body.request_id else None
    if req is None:
        req = AiRequest(
            mode=RequestMode.SPEECH if body.mode == "speech" else RequestMode.TEXT,
            lang=detect_lang(body.text),
            engine=engine,
            misses=0,
        )
        db.add(req)
        db.flush()
    else:
        req.followups += 1
        if req.lang != detect_lang(body.text):
            req.lang = "mixed"
    # Exactly as heard or typed; a tapped option button is marked.
    req.add_turn(f"[tap] {body.text}" if body.pick is not None else body.text)
    return req


def _default_account(db: Session) -> Account | None:
    return db.scalars(select(Account).order_by(Account.is_default.desc(), Account.id).limit(1)).first()


def _other_category(db: Session, kind: str) -> Category | None:
    """"Other expenses" / "Other income": where an unknown or wrong-type category goes."""
    key = "other_income" if kind == "INCOME" else "other_expenses"
    return db.scalars(select(Category).where(Category.key == key)).first()


def _merge(card: Card, args: dict, db: Session, today: date, lang: str = "en") -> Card:
    """Apply a tool call's args to the card, keeping only ids that exist and fit the type.

    - No account said: the default account, marked `account_default` so the confirm says so.
    - An account said that doesn't exist (`account_said`): the default account, and the confirm says why.
    - A category of the other kind ("got 500 for food"), or one that doesn't exist (`category_said`):
      "Other income" / "Other expenses", and the confirm says why. The type the user said wins.
    """
    data = card.model_dump()
    said_type = args.get("type") if args.get("type") in ("EXPENSE", "INCOME") else None
    if said_type:
        data["type"] = said_type
    if args.get("amount") is not None and 0 < float(args["amount"]) <= 10_000_000:
        data["amount"] = float(args["amount"])
    if args.get("account_id") is not None and db.get(Account, int(args["account_id"])) is not None:
        data.update(account_id=int(args["account_id"]), account_default=False, account_said=None)
    elif args.get("account_said"):
        fallback = _default_account(db)
        data.update(account_id=fallback.id if fallback else None, account_default=True,
                    account_said=str(args["account_said"]))
    if args.get("category_id") is not None:
        cat = db.get(Category, int(args["category_id"]))
        if cat is not None and said_type and cat.kind.value != said_type:
            other = _other_category(db, said_type)
            data.update(category_id=other.id if other else None, category_said=category_label(cat, lang))
        elif cat is not None:
            data.update(category_id=cat.id, type=cat.kind.value, category_said=None)
    elif args.get("category_said") and data.get("amount") is not None:
        other = _other_category(db, data["type"].value if hasattr(data["type"], "value") else data["type"])
        data.update(category_id=other.id if other else None, category_said=str(args["category_said"]))
    if args.get("date"):
        try:
            data["date"] = date.fromisoformat(str(args["date"]))
        except ValueError:
            pass
    if args.get("note"):
        data["note"] = str(args["note"])[:200]
    merged = Card(**data)
    # A category of the wrong kind (e.g. Food on an income) is dropped, not saved.
    if merged.category_id is not None:
        cat = db.get(Category, merged.category_id)
        if cat is None or cat.kind.value != merged.type.value:
            merged.category_id = None
    if merged.date is None:
        merged.date = today
    if merged.account_id is None and merged.amount is not None:
        fallback = _default_account(db)
        if fallback is not None:
            merged.account_id, merged.account_default = fallback.id, True
    return merged


def _account_words(db: Session, card: Card, lang: str) -> str:
    """The account as spoken: "Cash", or "Cash (your default account)" when none was said."""
    name = tpl.name_of(db.get(Account, card.account_id), lang)
    return tpl.t("default_account", lang, account=name) if card.account_default else name


def _fallback_notes(db: Session, card: Card, lang: str) -> str:
    """"There is no income category called Food, so I'll use Other income." and the like."""
    notes = []
    if card.category_said and card.category_id:
        notes.append(tpl.t("no_such_category", lang, said=card.category_said,
                           kind=tpl.t(f"kind_{card.type.value.lower()}", lang),
                           name=tpl.name_of(db.get(Category, card.category_id), lang)))
    if card.account_said:
        notes.append(tpl.t("no_such_account", lang, said=card.account_said))
    return " ".join(notes)


# --- replies -------------------------------------------------------------------


def _options(card: Card, ctx: Context) -> tuple[str | None, list[Option]]:
    """What the card still needs, and the choices for it."""
    lang = ctx.lang
    if card.amount is None:
        return "amount", []
    if card.account_id is None:
        return "account", [Option(id=a.id, label=tpl.name_of(a, lang)) for a in ctx.accounts]
    if card.category_id is None:
        cats = [c for c in ctx.categories if c.kind == card.type.value]
        return "category", [Option(id=c.id, label=tpl.name_of(c, lang)) for c in cats]
    return None, []


def _item_label(db: Session, card: Card, lang: str) -> str:
    """How one card of several is named in a question: "Petrol, ₹500" -> "பெட்ரோல் ஐநூறு ரூபாய்"."""
    cat = db.get(Category, card.category_id) if card.category_id else None
    name = tpl.name_of(cat, lang) if cat else (card.note or "")
    amount = tpl.say_amount(card.amount, lang) if card.amount is not None else ""
    return " ".join(p for p in (name, amount) if p)


def _ask(db: Session, req: AiRequest, card: Card, ctx: Context, engine: str,
         cards: list[Card] | None = None, index: int | None = None) -> AiOut:
    """One short question. The choices are shown as buttons and only read out when the
    user asks for them ("list"), so a long account or category list isn't recited."""
    lang = ctx.lang
    missing, opts = _options(card, ctx)
    speak = tpl.t(f"ask_{missing}", lang)
    if cards and len(cards) > 1 and index is not None:
        speak = tpl.t("ask_item", lang, item=_item_label(db, card, lang)) + speak
    if opts and req.followups == 0:
        speak += " " + tpl.t("options_hint", lang)
    return AiOut(action="ask", request_id=req.id, engine=engine, card=card, missing=missing, options=opts,
                 speak_text=speak, cards=cards or [], item_index=index)


def _list_options(req: AiRequest, card: Card, ctx: Context, engine: str,
                  cards: list[Card] | None, index: int | None) -> AiOut:
    """"What are the choices?": read them out, keep asking the same thing."""
    missing, opts = _options(card, ctx)
    speak = tpl.join_options([o.label for o in opts], ctx.lang) or tpl.t(f"ask_{missing or 'amount'}", ctx.lang)
    return AiOut(action="ask", request_id=req.id, engine=engine, card=card, missing=missing or "amount",
                 options=opts, speak_text=speak, cards=cards or [], item_index=index)


def _balance_words(db: Session, card: Card, problem: tuple[str, int], lang: str) -> str:
    """"Cash has only four thousand rupees, so an expense of five thousand would take it below zero." """
    code, balance = problem
    account = tpl.name_of(db.get(Account, card.account_id), lang)
    shown = max(balance, 0) if code == "not_enough_balance" else -min(balance, 0)
    return tpl.t(code, lang, account=account, balance=tpl.say_amount(rupees(shown), lang),
                 amount=tpl.say_amount(card.amount, lang))


def _ask_other_account(db: Session, req: AiRequest, card: Card, problem, ctx: Context, engine: str,
                       cards: list[Card] | None = None, index: int | None = None) -> AiOut:
    """The account can't take this entry: say why, and ask for another one."""
    why = _balance_words(db, card, problem, ctx.lang)
    blocked = card.account_id
    card = card.model_copy(update={"account_id": None, "account_default": False, "account_said": None})
    if cards is not None and index is not None:
        cards = list(cards)
        cards[index] = card
    opts = [Option(id=a.id, label=tpl.name_of(a, ctx.lang)) for a in ctx.accounts if a.id != blocked]
    if not opts:  # a new book with only Cash at zero: nothing else to choose
        return AiOut(action="error", request_id=req.id, engine=engine, error_code="balance",
                     speak_text=_cap(f"{why} {tpl.t('balance_only_account', ctx.lang)}"))
    speak = f"{why} {tpl.t('ask_account', ctx.lang)}"
    return AiOut(action="ask", request_id=req.id, engine=engine, card=card, missing="account", options=opts,
                 speak_text=speak, cards=cards or [], item_index=index)


def _is_unusual(db: Session, card: Card, usual_paise: int) -> bool:
    """More than 10x the category's usual amount. An income category with no entries yet has
    no usual amount: a first salary or pension is large, and that is not a misheard number."""
    if card.type == EntryKind.INCOME:
        seen = db.scalar(select(func.count(Transaction.id)).where(Transaction.category_id == card.category_id))
        if not seen:
            return False
    return paise(card.amount) > UNUSUAL_FACTOR * usual_paise


def _confirm(db: Session, req: AiRequest, card: Card, ctx: Context, engine: str) -> AiOut:
    lang = ctx.lang
    problem = balance_problem(db, card.account_id, card.type, paise(card.amount))
    if problem:
        return _ask_other_account(db, req, card, problem, ctx, engine)
    account = db.get(Account, card.account_id)
    category = db.get(Category, card.category_id)
    usual = median_amount_paise(db, card.category_id)
    unusual = _is_unusual(db, card, usual)
    key = "confirm_income" if card.type == EntryKind.INCOME else "confirm_expense"
    speak = tpl.t(key, lang, amount=tpl.say_amount(card.amount, lang), category=tpl.name_of(category, lang),
                  account=_account_words(db, card, lang), date=tpl.say_date(card.date, ctx.today, lang))
    notes = _fallback_notes(db, card, lang)
    if notes:
        speak = f"{notes} {_cap(speak)}"
    if unusual:
        speak = tpl.t("unusual", lang, amount=tpl.say_amount(card.amount, lang)) + " " + speak
    return AiOut(action="confirm", request_id=req.id, engine=engine, card=card, speak_text=_cap(speak),
                 unusual=unusual, usual_amount=rupees(usual))


def _confirm_many(db: Session, req: AiRequest, cards: list[Card], ctx: Context, engine: str) -> AiOut:
    lang = ctx.lang
    parts, unusual_amount = [], None
    for c in cards:
        key = "item_income" if c.type == EntryKind.INCOME else "item_expense"
        parts.append(tpl.t(key, lang, amount=tpl.say_amount(c.amount, lang),
                           category=tpl.name_of(db.get(Category, c.category_id), lang),
                           account=_account_words(db, c, lang)))
        note = _fallback_notes(db, c, lang)
        if note:
            parts[-1] = f"{parts[-1]} ({note})"
        if unusual_amount is None and _is_unusual(db, c, median_amount_paise(db, c.category_id)):
            unusual_amount = c.amount
    speak = tpl.t("confirm_many", lang, count=len(cards), items="; ".join(parts))
    if unusual_amount is not None:
        speak = tpl.t("unusual", lang, amount=tpl.say_amount(unusual_amount, lang)) + " " + speak
    return AiOut(action="confirm", request_id=req.id, engine=engine, cards=cards, speak_text=speak,
                 unusual=unusual_amount is not None)


def _batch(db: Session, req: AiRequest, cards: list[Card], ctx: Context, engine: str) -> AiOut:
    """Ask for the first missing detail of any card, else confirm them all (if every account can
    take its entries, counted together)."""
    for i, c in enumerate(cards):
        if not _is_complete(c):
            return _ask(db, req, c, ctx, engine, cards=cards, index=i)
    earlier: list[tuple[int, EntryKind, int]] = []
    for i, c in enumerate(cards):
        problem = balance_problem(db, c.account_id, c.type, paise(c.amount), also=earlier)
        if problem:
            return _ask_other_account(db, req, c, problem, ctx, engine, cards=cards, index=i)
        earlier.append((c.account_id, c.type, paise(c.amount)))
    return _confirm_many(db, req, cards, ctx, engine)


# --- answers -----------------------------------------------------------------------


def _answer(db: Session, req: AiRequest, args: dict, ctx: Context, engine: str) -> AiOut:
    """Questions are answered by the ledger. The AI only told us *what* was asked.

    The numbers are computed here and a template sentence is built; then, with a key,
    Gemini may reword that answer from the same facts (app/ai/wording.py), and the
    template stays as the fallback."""
    lang = ctx.lang
    metric = args.get("metric") or "total_expense"
    period = period_name = None  # set for period questions (spending, income, ...)
    account_id = args.get("account_id")
    category_id = args.get("category_id")
    if account_id is not None and db.get(Account, int(account_id)) is None:
        account_id = None
    if category_id is not None and db.get(Category, int(category_id)) is None:
        category_id = None
    say = lambda paise_amount: tpl.say_amount(abs(rupees(paise_amount)), lang)  # noqa: E731

    if metric == "balance" and account_id is None:
        metric = "total_balance"  # "what's my balance?" with no account: all of them

    if metric == "balance":
        account = db.get(Account, account_id)
        bal = balances_paise(db)[account.id]
        key = "answer_owed" if account.is_owed else "answer_balance"
        speak = tpl.t(key, lang, account=tpl.name_of(account, lang), amount=say(bal))
        answer = Answer(metric="balance", amount=rupees(bal), account_id=account.id)
    elif metric == "total_balance":
        bal = balances_paise(db)
        total = sum(bal.values())
        speak = tpl.t("answer_total_balance" if total >= 0 else "answer_total_owed", lang, amount=say(total))
        rows = sorted(bal.items(), key=lambda kv: -abs(kv[1]))
        answer = Answer(metric="total_balance", amount=rupees(total),
                        breakdown=[SpendRow(id=i, amount=rupees(p), share=0) for i, p in rows])
    else:
        period = args.get("period") or "month"
        try:
            if period == "custom" and args.get("from_date"):
                start, end = resolve_period("custom", date.fromisoformat(str(args["from_date"])),
                                            date.fromisoformat(str(args.get("to_date") or args["from_date"])))
            else:
                start, end = resolve_period(period)
        except ValueError:
            period, (start, end) = "month", resolve_period("month")
        period_name = tpl.PERIOD_NAMES.get(lang, tpl.PERIOD_NAMES["en"]).get(period, period)
        if period == "custom":
            period_name = tpl.say_range(start, end, ctx.today, lang)
        rng = DateRange(from_=start, to=end)
        income, expense, count = totals_paise(db, start, end, account_id, category_id)

        if metric == "total_income":
            speak = tpl.t("answer_income", lang, amount=say(income), period=period_name)
            answer = Answer(metric=metric, period=period, range=rng, amount=rupees(income), account_id=account_id)
        elif metric == "left":
            left = income - expense
            left_part = tpl.t("left_saved" if left >= 0 else "left_over", lang, amount=say(left))
            speak = tpl.t("answer_left", lang, period=period_name, income=say(income), expense=say(expense),
                          left_part=left_part)
            answer = Answer(metric=metric, period=period, range=rng, amount=rupees(left), account_id=account_id)
        elif metric == "count":
            speak = tpl.t("answer_count", lang, period=period_name, count=count)
            answer = Answer(metric=metric, period=period, range=rng, amount=0, count=count)
        elif metric in ("top_category", "lowest_category", "top_income_category", "lowest_income_category"):
            kind = EntryKind.INCOME if "income" in metric else EntryKind.EXPENSE
            rows = with_shares(spend_by(db, Transaction.category_id, start, end, kind))
            if metric.startswith("lowest"):
                rows = list(reversed(rows))  # smallest first (only categories with any entries)
            if not rows:
                speak = tpl.t("answer_no_income" if kind == EntryKind.INCOME else "answer_nothing", lang,
                              period=period_name)
                answer = Answer(metric=metric, period=period, range=rng, amount=0)
            else:
                top_id, top_paise, _ = rows[0]
                speak = tpl.t(f"answer_{metric}", lang, period=period_name, amount=say(top_paise),
                              category=tpl.name_of(db.get(Category, top_id), lang))
                answer = Answer(metric=metric, period=period, range=rng, amount=rupees(top_paise),
                                category_id=top_id,
                                breakdown=[SpendRow(id=i, amount=rupees(p), share=s) for i, p, s in rows[:5]])
        elif metric in ("largest_expense", "smallest_expense", "largest_income", "smallest_income"):
            kind = EntryKind.INCOME if metric.endswith("income") else EntryKind.EXPENSE
            size = Transaction.amount_paise.desc() if metric.startswith("largest") else Transaction.amount_paise.asc()
            row = db.scalars(
                select(Transaction)
                .where(*_conditions(start, end, account_id, category_id, kind))
                .order_by(size, Transaction.date.desc())
                .limit(1)
            ).first()
            if row is None:
                speak = tpl.t("answer_no_income" if kind == EntryKind.INCOME else "answer_nothing", lang,
                              period=period_name)
                answer = Answer(metric=metric, period=period, range=rng, amount=0)
            else:
                key = {"largest_expense": "answer_largest", "smallest_expense": "answer_smallest",
                       "largest_income": "answer_largest_income", "smallest_income": "answer_smallest_income"}[metric]
                speak = tpl.t(key, lang, period=period_name, amount=say(row.amount_paise),
                              category=tpl.name_of(row.category, lang),
                              date=tpl.say_date(row.date, ctx.today, lang))
                answer = Answer(metric=metric, period=period, range=rng, amount=rupees(row.amount_paise),
                                category_id=row.category_id, account_id=row.account_id, date=row.date,
                                note=row.note or None)
        else:
            metric = "total_expense"
            if category_id is not None:
                speak = tpl.t("answer_expense_cat", lang, amount=say(expense), period=period_name,
                              category=tpl.name_of(db.get(Category, category_id), lang))
                breakdown: list[SpendRow] = []
            else:
                speak = tpl.t("answer_expense", lang, amount=say(expense), period=period_name)
                rows = with_shares(spend_by(db, Transaction.category_id, start, end))
                if account_id is not None:  # spend_by has no account filter; recompute narrowly
                    rows = with_shares([
                        (cid, totals_paise(db, start, end, account_id, cid)[1]) for cid, _, _ in rows
                    ])
                    rows = [r for r in rows if r[1] > 0]
                breakdown = [SpendRow(id=i, amount=rupees(p), share=s) for i, p, s in rows[:5]]
            answer = Answer(metric=metric, period=period, range=rng, amount=rupees(expense),
                            account_id=account_id, category_id=category_id, breakdown=breakdown)

    req.action = "fetch"
    req.outcome = RequestOutcome.ANSWERED
    speak, wording = _cap(speak), "template"
    writer = get_answer_writer()
    if writer is not None:
        try:
            facts = _answer_facts(db, answer, ctx, period, period_name, account_id, category_id, speak)
            written = writer.write(facts, lang)
        except Exception as exc:  # noqa: BLE001 - the wording is a nicety: never lose the answer
            log.warning("answer wording failed: %s: %s", type(exc).__name__, exc)
            written = None
        if written:
            speak, wording = _cap(spoken(written, lang)), "ai"
    return AiOut(action="answer", request_id=req.id, engine=engine, speak_text=speak, answer=answer, wording=wording)


# The previous period of each period, for "more than last month" style comparisons.
_PREVIOUS = {"today": "yesterday", "week": "prevWeek", "month": "lastMonth"}
_COMPARED = ("total_expense", "total_income", "left", "count")


def _answer_facts(db: Session, answer: Answer, ctx: Context, period: str | None, period_name: str | None,
                  account_id: int | None, category_id: int | None, plain: str) -> dict:
    """What Gemini may say, and nothing else: the computed answer, names in the user's
    language, and (for totals) the same figure for the previous period."""
    lang = ctx.lang
    names = tpl.PERIOD_NAMES.get(lang, tpl.PERIOD_NAMES["en"])
    cat_name = lambda cid: tpl.name_of(db.get(Category, cid), lang)  # noqa: E731
    acc_name = lambda aid: tpl.name_of(db.get(Account, aid), lang)  # noqa: E731
    facts: dict = {"language": "Tamil" if lang == "ta" else "English", "question": answer.metric,
                   "plain_answer": plain}
    if period_name:
        facts["period"] = period_name
    metric = answer.metric
    if metric == "balance":
        facts["account"] = acc_name(answer.account_id)
        facts["owed_rupees" if answer.amount < 0 else "balance_rupees"] = abs(answer.amount)
    elif metric == "total_balance":
        facts["owed_rupees" if answer.amount < 0 else "total_balance_rupees"] = abs(answer.amount)
        facts["accounts"] = [{"account": acc_name(r.id), ("owed_rupees" if r.amount < 0 else "balance_rupees"): abs(r.amount)}
                             for r in answer.breakdown[:4]]
    elif metric == "count":
        facts["entries"] = answer.count
    elif metric == "left":
        facts["left_rupees" if answer.amount >= 0 else "overspent_rupees"] = abs(answer.amount)
    else:
        facts["amount_rupees"] = abs(answer.amount)
        if answer.category_id and metric not in ("largest_expense", "smallest_expense", "largest_income",
                                                 "smallest_income"):
            facts["category"] = cat_name(answer.category_id)
    if metric in ("largest_expense", "smallest_expense", "largest_income", "smallest_income") and answer.amount:
        facts["category"] = cat_name(answer.category_id) if answer.category_id else None
        facts["account"] = acc_name(answer.account_id) if answer.account_id else None
        facts["date"] = tpl.say_date(answer.date, ctx.today, lang) if answer.date else None
        facts["note"] = answer.note
    if metric in ("total_expense", "total_income", "left", "count") and account_id:
        facts["account"] = acc_name(account_id)
    if metric in ("total_expense", "top_category", "lowest_category", "top_income_category",
                  "lowest_income_category") and answer.breakdown:
        facts["top_categories"] = [{"category": cat_name(r.id), "amount_rupees": r.amount, "share_percent": r.share}
                                   for r in answer.breakdown[:3]]
    # The same figure for the previous period: the one comparison worth saying out loud.
    if metric in _COMPARED and period in _PREVIOUS and answer.range is not None:
        start, end = resolve_period(_PREVIOUS[period])
        income, expense, count = totals_paise(db, start, end, account_id, category_id)
        previous = {"total_expense": rupees(expense), "total_income": rupees(income),
                    "left": rupees(income - expense), "count": count}[metric]
        current = answer.count if metric == "count" else answer.amount
        facts["previous_period"] = names[_PREVIOUS[period]]
        facts["previous_entries" if metric == "count" else "previous_amount_rupees"] = abs(previous)
        if metric == "left":
            facts["previous_result"] = "saved" if previous >= 0 else "overspent"
        diff = round(current - previous, 2)
        facts["difference" if metric == "count" else "difference_rupees"] = abs(diff)
        facts["change"] = "more" if diff > 0 else "less" if diff < 0 else "same"
    return {k: v for k, v in facts.items() if v is not None}


# --- changing or deleting a saved entry ------------------------------------------------


def _card_of(row: Transaction) -> Card:
    return Card(type=row.type, amount=rupees(row.amount_paise), account_id=row.account_id,
                category_id=row.category_id, date=row.date, note=row.note or "")


def _describe(db: Session, card: Card, ctx: Context) -> str:
    """"Food & dining two hundred rupees on yesterday" style, for edit/delete questions."""
    cat = db.get(Category, card.category_id) if card.category_id else None
    return tpl.t("entry_desc", ctx.lang, category=tpl.name_of(cat, ctx.lang) if cat else "",
                 amount=tpl.say_amount(card.amount or 0, ctx.lang), date=tpl.say_date(card.date, ctx.today, ctx.lang))


def _find_entry(db: Session, which: str, find: dict) -> Transaction | None:
    """The entry the user means: the newest one added, or the newest one matching what they said."""
    conds = []
    if find.get("category_id") is not None:
        conds.append(Transaction.category_id == int(find["category_id"]))
    if find.get("account_id") is not None:
        conds.append(Transaction.account_id == int(find["account_id"]))
    if find.get("amount") is not None:
        conds.append(Transaction.amount_paise == paise(float(find["amount"])))
    if find.get("date"):
        try:
            conds.append(Transaction.date == date.fromisoformat(str(find["date"])))
        except ValueError:
            pass
    newest_added = which == "last" and not conds
    order = (Transaction.created_at.desc(), Transaction.id.desc()) if newest_added else (Transaction.date.desc(), Transaction.id.desc())
    return db.scalars(select(Transaction).where(*conds).order_by(*order).limit(1)).first()


def _confirm_change(db: Session, req: AiRequest, row: Transaction, op: str, new: Card | None, ctx: Context,
                    engine: str) -> AiOut:
    old = _card_of(row)
    req.action = op
    # A Member changes only what they added; an Owner anything. (The save itself is
    # checked again by PUT / DELETE /api/transactions.)
    if db.info.get("role") not in (None, Role.OWNER) and row.created_by != db.info.get("user_id"):
        return AiOut(action="error", request_id=req.id, engine=engine, error_code="not_your_entry",
                     speak_text=tpl.t("not_your_entry", ctx.lang))
    if op == "delete":
        speak = tpl.t("confirm_delete", ctx.lang, old=_describe(db, old, ctx))
        card = old
    else:
        card = new or old
        problem = balance_problem(db, card.account_id, card.type, paise(card.amount or 0), replacing=row)
        if problem:
            speak = _balance_words(db, card, problem, ctx.lang) + " " + tpl.t("balance_not_changed", ctx.lang)
            return AiOut(action="error", request_id=req.id, engine=engine, error_code="balance",
                         speak_text=_cap(speak))
        account = db.get(Account, card.account_id)
        new_desc = _describe(db, card, ctx) + (f", {tpl.name_of(account, ctx.lang)}" if account else "")
        speak = tpl.t("confirm_edit", ctx.lang, old=_describe(db, old, ctx), new=new_desc)
    return AiOut(action="confirm", request_id=req.id, engine=engine, op=op, target_id=row.id, card=card,
                 original=old, source=row.source.value, speak_text=_cap(speak))


def _not_found(req: AiRequest, ctx: Context, engine: str) -> AiOut:
    req.action = req.action or "unknown"
    return AiOut(action="error", request_id=req.id, engine=engine, error_code="not_understood",
                 speak_text=tpl.t("not_found_entry", ctx.lang))


# --- adding an account ------------------------------------------------------------------


def _merge_account(draft: NewAccount, args: dict, text: str | None = None) -> NewAccount:
    data = draft.model_dump()
    if args.get("name"):
        data["name"] = str(args["name"]).strip()[:60] or None
    elif text is not None and not data.get("name"):
        from ..ai.parser import account_name_from

        data["name"] = account_name_from(text, answer=True) or None
    if args.get("type") in {t.value for t in AccountType}:
        data["type"] = args["type"]
    try:
        if args.get("opening") is not None and 0 <= float(args["opening"]) <= 100_000_000:
            data["opening"] = float(args["opening"])
    except (TypeError, ValueError):
        pass
    return NewAccount(**data)


def _account_reply(db: Session, req: AiRequest, draft: NewAccount, ctx: Context, engine: str) -> AiOut:
    """Ask for the name, or read the new account back for a yes."""
    lang = ctx.lang
    req.action = "account"
    if not draft.name:
        return AiOut(action="ask", request_id=req.id, engine=engine, missing="account_name", new_account=draft,
                     speak_text=tpl.t("ask_account_name", lang))
    taken = db.scalars(select(Account).where(func.lower(Account.name) == draft.name.lower())).first()
    if taken is not None:
        return AiOut(action="ask", request_id=req.id, engine=engine, missing="account_name",
                     new_account=draft.model_copy(update={"name": None}),
                     speak_text=tpl.t("account_exists", lang, name=draft.name))
    owed = draft.type in (AccountType.CREDIT_CARD, AccountType.LOAN)
    kind = tpl.ACCOUNT_TYPE_NAMES.get(lang, tpl.ACCOUNT_TYPE_NAMES["en"])[draft.type.value]
    speak = tpl.t("confirm_new_account_owed" if owed else "confirm_new_account", lang, type=kind, name=draft.name,
                  amount=tpl.say_amount(draft.opening, lang))
    return AiOut(action="confirm", op="add_account", request_id=req.id, engine=engine, new_account=draft,
                 speak_text=speak)


# --- reading entries out -------------------------------------------------------------------


def _row_words(db: Session, row: Transaction, ctx: Context, short: bool = False) -> str:
    lang = ctx.lang
    cat = tpl.name_of(row.category, lang) if row.category else ""
    amount = tpl.say_amount(rupees(row.amount_paise), lang)
    if short:
        return f"{cat} {amount}".strip()
    key = "entry_row_income" if row.type == EntryKind.INCOME else "entry_row"
    return tpl.t(key, lang, category=cat, amount=amount, account=tpl.name_of(row.account, lang),
                 date=tpl.say_date(row.date, ctx.today, lang))


def _entries(db: Session, req: AiRequest, args: dict, ctx: Context, engine: str) -> AiOut:
    """"What was my last entry?", "yesterday's entries", "when did I last buy milk?"."""
    lang = ctx.lang
    which = args.get("which") if args.get("which") in ("last", "all") else "all"
    account_id = args.get("account_id") if args.get("account_id") and db.get(Account, int(args["account_id"])) else None
    category_id = args.get("category_id") if args.get("category_id") and db.get(Category, int(args["category_id"])) else None
    kind = EntryKind(args["type"]) if args.get("type") in ("EXPENSE", "INCOME") else None
    names = tpl.PERIOD_NAMES.get(lang, tpl.PERIOD_NAMES["en"])
    start = end = None
    period = args.get("period")
    period_name = names["all"]
    if args.get("date"):
        try:
            start = end = date.fromisoformat(str(args["date"]))
            period_name = tpl.say_date(start, ctx.today, lang)
            period = "custom"
        except ValueError:
            pass
    elif period in ("today", "yesterday", "week", "prevWeek", "month", "lastMonth"):
        start, end = resolve_period(period)
        period_name = names[period]
    elif which == "all":
        period = "today"
        start, end = resolve_period("today")
        period_name = names["today"]
    rows = db.scalars(
        select(Transaction)
        .where(*_conditions(start, end, account_id, int(category_id) if category_id else None, kind))
        .order_by(Transaction.date.desc(), Transaction.created_at.desc(), Transaction.id.desc())
        .limit(1 if which == "last" else 50)
    ).all()
    req.action = "find"
    req.outcome = RequestOutcome.ANSWERED
    rng = DateRange(from_=start, to=end) if start else None
    as_rows = [EntryRow(id=r.id, type=r.type, amount=rupees(r.amount_paise), account_id=r.account_id,
                        category_id=r.category_id, date=r.date, note=r.note or "",
                        created_by=r.creator.name if r.creator else None) for r in rows]
    if not rows:
        speak = tpl.t("answer_no_entries", lang, period=period_name)
        answer = Answer(metric="entries", period=period, range=rng, amount=0, count=0)
        return AiOut(action="answer", request_id=req.id, engine=engine, speak_text=_cap(speak), answer=answer)
    if len(rows) == 1:
        key = "answer_entry_last" if which == "last" else "answer_entry_one"
        speak = tpl.t(key, lang, desc=_row_words(db, rows[0], ctx)) + " " + tpl.t("entry_hint", lang)
        answer = Answer(metric="entries", period=period, range=rng, amount=rupees(rows[0].amount_paise), count=1,
                        entries=as_rows, category_id=rows[0].category_id, account_id=rows[0].account_id)
        return AiOut(action="answer", request_id=req.id, engine=engine, speak_text=_cap(speak), answer=answer,
                     focus_id=rows[0].id)
    spent = [r for r in rows if r.type == EntryKind.EXPENSE]
    total = sum(r.amount_paise for r in (spent or rows))
    items = "; ".join(_row_words(db, r, ctx, short=True) for r in rows[:5])
    if len(rows) > 5:
        items += "; " + tpl.t("entries_more", lang, count=len(rows) - 5)
    speak = tpl.t("answer_entries_many", lang, count=len(rows), period=period_name,
                  amount=tpl.say_amount(rupees(total), lang), items=items)
    answer = Answer(metric="entries", period=period, range=rng, amount=rupees(total), count=len(rows),
                    entries=as_rows[:10])
    return AiOut(action="answer", request_id=req.id, engine=engine, speak_text=_cap(speak), answer=answer)


# --- small talk ------------------------------------------------------------------------

CHAT_TOPICS = ("greeting", "how_are_you", "thanks", "who_are_you", "help", "bye", "praise", "sorry", "date")


def _chat(req: AiRequest, topic: str, body: AiIn, ctx: Context, engine: str, items: list[Card],
          index: int | None) -> AiOut:
    """"How are you", "thank you", "what can you do": a friendly fixed reply. A card that is
    waiting is kept, and the reply reminds the user about it."""
    topic = topic if topic in CHAT_TOPICS else "greeting"
    lang = ctx.lang
    if topic == "date":
        speak = tpl.t("chat_date", lang, date=tpl.say_full_date(ctx.today, lang))
    else:
        speak = tpl.t(f"chat_{topic}", lang)
    waiting = (body.pending is not None and _is_complete(body.pending)) or (items and all(_is_complete(c) for c in items))
    if topic != "bye" and waiting:
        speak += " " + tpl.t("chat_card_waiting", lang)
    elif topic != "bye" and (body.pending is not None or items):
        speak += " " + tpl.t("chat_card_open", lang)
    req.action = req.action or "chat"
    if body.pending is None and not items:
        req.outcome = RequestOutcome.ANSWERED
    return AiOut(action="chat", intent=topic, request_id=req.id, engine=engine, speak_text=speak,
                 card=body.pending, cards=items, item_index=index)


# --- the route -----------------------------------------------------------------------


@router.post("/ai", response_model=AiOut)
def understand(body: AiIn, db: Session = Depends(get_db), who: BookCtx = Depends(book_ctx)) -> AiOut:
    started = time.perf_counter()
    today = date.today()
    understander = get_understander()
    engine = understander.name

    req = _get_or_create_request(db, body, engine)
    ctx = _context(db, body, today)
    items = list(body.pending_items or [])
    index = body.item_index if body.item_index is not None and 0 <= body.item_index < len(items) else None

    def done(out: AiOut) -> AiOut:
        req.reply = out.speak_text[:500] if out.speak_text else None
        if out.action == "error" and out.error_code == "not_understood":
            req.misses = (req.misses or 0) + 1
        if req.outcome == RequestOutcome.ANSWERED:
            req.ended_well()
        _finish(db, req, started)
        return out

    def refused(code: str, words: str) -> AiOut:
        req.action = req.action or "unknown"
        return done(AiOut(action="error", request_id=req.id, engine=engine, error_code=code,
                          speak_text=tpl.t(words, body.lang)))

    # A Viewer has nothing to fill in or confirm: every card, pick and change is refused.
    in_progress = body.pending is not None or bool(items) or body.new_account is not None or \
        body.op in ("edit", "delete") or body.money is not None
    if not who.can_write and (body.pick is not None or in_progress):
        return refused("read_only", "read_only")

    # Loans and books, for loan, transfer and book sentences (Gemini's lists, the parser's rules).
    talk = ai_money.talk_context(db, body, who, today, ctx.accounts)
    ctx.loans, ctx.books, ctx.book_id = talk.loans, talk.books, talk.book_id
    ctx.fresh = body.pending is None and not items and body.new_account is None and \
        body.op not in ("edit", "delete") and ctx.money is None

    if body.pick is not None and ctx.money is not None and body.pick.field in _MONEY_PICKS:
        # A tapped loan or account for the loan, payment or transfer being built.
        req.engine = "tap"
        plan = ai_money.plan_of({"kind": ctx.money["kind"], "args": {_MONEY_PICKS[body.pick.field]: body.pick.id}}, ctx.money)
        return done(ai_money.reply(db, req, plan, body, who, talk, "tap"))

    if body.pick is not None:
        # A tapped option button: no AI call, the id is merged (and checked) like any other.
        req.engine = "tap"
        req.action = "create"
        args = {f"{body.pick.field}_id": body.pick.id}
        if items and index is not None:
            items[index] = _merge(items[index], args, db, today, ctx.lang)
            return done(_batch(db, req, items, ctx, "tap"))
        card = _merge(body.pending or Card(), args, db, today, ctx.lang)
        return done(_confirm(db, req, card, ctx, "tap") if _is_complete(card) else _ask(db, req, card, ctx, "tap"))

    try:
        call: ToolCall | None = understander.understand(body.text, ctx)
    except Exception as exc:  # noqa: BLE001 - every model down: never crash the voice panel
        from ..ai.gemini import AiBusy

        if not isinstance(exc, AiBusy):
            raise
        req.action = req.action or "unknown"
        return done(AiOut(action="error", request_id=req.id, engine=engine, error_code="ai_busy",
                          speak_text=tpl.t("ai_busy", body.lang)))

    # With a key, Gemini may have been skipped for the backup or the parser: log the one that answered.
    engine = understander.name
    req.engine = engine

    # Loans, payments, transfers, statements, books and sharing. Understood like everything
    # else (Gemini, then the rules inside the parser); ai_money answers from the ledger.
    if ctx.money is not None and call is not None and call.tool in ("create_transaction", "create_many"):
        # "5000" / "from bank" answered with the entry tool while a loan or transfer is being built
        said = call.args["items"][0] if call.tool == "create_many" else call.args
        said = {k: said[k] for k in ("amount", "account_id", "date") if said.get(k) is not None}
        if ctx.money["kind"] == "transfer" and "account_id" in said:
            said["to_id" if not (ctx.money.get("args") or {}).get("to_id") else "from_id"] = said.pop("account_id")
        call = ToolCall("money", {"kind": ctx.money["kind"], "args": said})
    if call is not None and call.tool == "money" and (ctx.fresh or ctx.money is not None):
        plan = ai_money.plan_of(call.args, ctx.money)
        if plan is not None:
            return done(ai_money.reply(db, req, plan, body, who, talk, engine))
        call = None

    # Roles: a Viewer only asks questions; only an Owner adds accounts.
    tool = call.tool if call is not None else None
    if not who.can_write and tool in ("create_transaction", "create_many", "change_transaction", "create_account"):
        return refused("read_only", "read_only")
    if not who.can_write and tool == "control" and call.args.get("intent") == "undo":
        return refused("read_only", "read_only")
    if not who.is_owner and (tool == "create_account" or body.new_account is not None):
        return refused("owner_only", "owner_only_account")

    # An account being added: the name, type or starting balance, or a yes / no.
    if body.new_account is not None and not (call is not None and call.tool in ("control", "chat")):
        draft = body.new_account
        if call is not None and call.tool == "create_account":
            draft = _merge_account(draft, call.args)
        elif call is not None and call.tool in ("create_transaction", "create_many") and draft.name:
            args = call.args["items"][0] if call.tool == "create_many" else call.args
            if args.get("amount") is not None:
                req.edited = True
                draft = _merge_account(draft, {"opening": args["amount"]})
        elif not draft.name:
            draft = _merge_account(draft, {}, body.text)
        return done(_account_reply(db, req, draft, ctx, engine))

    if call is not None and call.tool == "create_account" and body.pending is None and not items:
        return done(_account_reply(db, req, _merge_account(NewAccount(), call.args), ctx, engine))

    if call is not None and call.tool == "find_entries" and body.pending is None and not items:
        return done(_entries(db, req, call.args, ctx, engine))

    # "delete it" right after an entry was read out: that entry.
    if call is not None and call.tool == "control" and call.args.get("intent") == "undo" and ctx.focus \
            and body.pending is None and not items:
        row = db.get(Transaction, ctx.focus["id"])
        if row is not None:
            return done(_confirm_change(db, req, row, "delete", None, ctx, engine))

    if call is None:
        req.action = req.action or "unknown"
        return done(AiOut(action="error", request_id=req.id, engine=engine, error_code="not_understood",
                          speak_text=tpl.t("not_understood", body.lang), card=body.pending, cards=items,
                          item_index=index))

    if call.tool == "chat":
        return done(_chat(req, call.args.get("topic") or "greeting", body, ctx, engine, items, index))

    if call.tool == "control":
        intent = call.args["intent"]
        if intent == "list_options":
            if items:
                i = index if index is not None else next((k for k, c in enumerate(items) if not _is_complete(c)), 0)
                return done(_list_options(req, items[i], ctx, engine, items, i))
            if body.pending is not None:
                return done(_list_options(req, body.pending, ctx, engine, None, None))
        target = call.args.get("target")
        speak = ""
        if intent == "open":
            speak = tpl.t("opening", ctx.lang, page=tpl.t(f"page_{target}", ctx.lang))
            req.action = req.action or "open"
            req.outcome = RequestOutcome.ANSWERED
        elif intent == "set_language":
            speak = tpl.t("language_set", target)  # said in the new language
            req.action = req.action or "language"
            req.outcome = RequestOutcome.ANSWERED
        return done(AiOut(action="control", intent=intent, target=target, request_id=req.id, engine=engine,
                          speak_text=_cap(speak), card=body.pending, cards=items, item_index=index))

    # A card that changes or deletes a saved entry is being corrected ("make it 300 instead").
    if body.op in ("edit", "delete") and body.target_id is not None:
        row = db.get(Transaction, body.target_id)
        if row is None:
            return done(_not_found(req, ctx, engine))
        if body.op == "delete":
            return done(_confirm_change(db, req, row, "delete", None, ctx, engine))
        args = call.args.get("changes", {}) if call.tool == "change_transaction" else call.args
        req.edited = True
        new = _merge(body.pending or _card_of(row), args, db, today)
        return done(_confirm_change(db, req, row, "edit", new, ctx, engine))

    if call.tool == "change_transaction" and body.pending is None and not items:
        row = db.get(Transaction, ctx.focus["id"]) if call.args["which"] == "shown" and ctx.focus else None
        row = row or _find_entry(db, "last" if call.args["which"] == "shown" else call.args["which"], call.args["find"])
        if row is None:
            return done(_not_found(req, ctx, engine))
        new = _merge(_card_of(row), call.args["changes"], db, today) if call.args["action"] == "edit" else None
        return done(_confirm_change(db, req, row, call.args["action"], new, ctx, engine))

    if call.tool == "fetch_report" and body.pending is None and not items:
        return done(_answer(db, req, call.args, ctx, engine))

    req.action = "create"

    # Several entries in one sentence.
    if call.tool == "create_many" and body.pending is None and not items:
        cards = [_merge(Card(), args, db, today, ctx.lang) for args in call.args["items"]]
        return done(_batch(db, req, cards, ctx, engine))

    # Answering about, or correcting, one of several cards.
    if items:
        args = call.args["items"][0] if call.tool == "create_many" else call.args
        item = args.get("item")
        target = item - 1 if isinstance(item, int) and 1 <= item <= len(items) else index
        if target is None:
            target = next((k for k, c in enumerate(items) if not _is_complete(c)), None)
        if target is not None and call.tool in ("create_transaction", "create_many"):
            if all(_is_complete(c) for c in items):
                req.edited = True
            items[target] = _merge(items[target], args, db, today, ctx.lang)
        return done(_batch(db, req, items, ctx, engine))

    # One entry: build or extend the card.
    args = call.args["items"][0] if call.tool == "create_many" else call.args
    was_complete = body.pending is not None and _is_complete(body.pending)
    card = _merge(body.pending or Card(), args, db, today, ctx.lang)
    if was_complete:
        req.edited = True
    return done(_confirm(db, req, card, ctx, engine) if _is_complete(card) else _ask(db, req, card, ctx, engine))


def _finish(db: Session, req: AiRequest, started: float) -> None:
    req.latency_ms = int((time.perf_counter() - started) * 1000)
    db.commit()
