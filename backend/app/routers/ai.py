"""POST /api/ai: the voice loop.

    text -> [understander: Gemini -> Gemma -> parser] -> ToolCall -> validate against the DB
         -> ask (something missing) | confirm (complete card or cards) | answer (a question)
            | control (yes / no / undo / close said in words) | error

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

import re
import time
from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..ai import templates as tpl
from ..ai.engine import AccountRef, CategoryRef, Context, ToolCall, get_understander
from ..config import settings
from ..db import get_db
from ..i18n import CATEGORY_NAMES, category_label
from ..ledger import (
    _conditions,
    balances_paise,
    median_amount_paise,
    resolve_period,
    spend_by,
    totals_paise,
    with_shares,
)
from ..models import Account, AiRequest, Category, EntryKind, RequestMode, RequestOutcome, Transaction
from ..schemas import AiIn, AiOut, Answer, Card, DateRange, Option, SpendRow, paise, rupees

router = APIRouter(prefix="/api", tags=["ai"])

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
    accounts = db.scalars(select(Account).order_by(Account.id)).all()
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
    )


def _get_or_create_request(db: Session, body: AiIn, engine: str) -> AiRequest:
    req = db.get(AiRequest, body.request_id) if body.request_id else None
    if req is None:
        req = AiRequest(
            mode=RequestMode.SPEECH if body.mode == "speech" else RequestMode.TEXT,
            lang=detect_lang(body.text),
            engine=engine,
            text=body.text if settings.log_ai_text else None,
        )
        db.add(req)
        db.flush()
    else:
        req.followups += 1
        if req.lang != detect_lang(body.text):
            req.lang = "mixed"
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


def _confirm(db: Session, req: AiRequest, card: Card, ctx: Context, engine: str) -> AiOut:
    lang = ctx.lang
    account = db.get(Account, card.account_id)
    category = db.get(Category, card.category_id)
    usual = median_amount_paise(db, card.category_id)
    unusual = paise(card.amount) > UNUSUAL_FACTOR * usual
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
        if unusual_amount is None and paise(c.amount) > UNUSUAL_FACTOR * median_amount_paise(db, c.category_id):
            unusual_amount = c.amount
    speak = tpl.t("confirm_many", lang, count=len(cards), items="; ".join(parts))
    if unusual_amount is not None:
        speak = tpl.t("unusual", lang, amount=tpl.say_amount(unusual_amount, lang)) + " " + speak
    return AiOut(action="confirm", request_id=req.id, engine=engine, cards=cards, speak_text=speak,
                 unusual=unusual_amount is not None)


def _batch(db: Session, req: AiRequest, cards: list[Card], ctx: Context, engine: str) -> AiOut:
    """Ask for the first missing detail of any card, else confirm them all."""
    for i, c in enumerate(cards):
        if not _is_complete(c):
            return _ask(db, req, c, ctx, engine, cards=cards, index=i)
    return _confirm_many(db, req, cards, ctx, engine)


# --- answers -----------------------------------------------------------------------


def _answer(db: Session, req: AiRequest, args: dict, ctx: Context, engine: str) -> AiOut:
    """Questions are answered by the ledger. The AI only told us *what* was asked."""
    lang = ctx.lang
    metric = args.get("metric") or "total_expense"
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
            start, end = resolve_period(period)
        except ValueError:
            period, (start, end) = "month", resolve_period("month")
        period_name = tpl.PERIOD_NAMES.get(lang, tpl.PERIOD_NAMES["en"]).get(period, period)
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
        elif metric in ("top_category", "lowest_category"):
            rows = with_shares(spend_by(db, Transaction.category_id, start, end))
            if metric == "lowest_category":
                rows = list(reversed(rows))  # smallest spend first (only categories with any spending)
            if not rows:
                speak = tpl.t("answer_nothing", lang, period=period_name)
                answer = Answer(metric=metric, period=period, range=rng, amount=0)
            else:
                top_id, top_paise, _ = rows[0]
                speak = tpl.t(f"answer_{metric}", lang, period=period_name, amount=say(top_paise),
                              category=tpl.name_of(db.get(Category, top_id), lang))
                answer = Answer(metric=metric, period=period, range=rng, amount=rupees(top_paise),
                                category_id=top_id,
                                breakdown=[SpendRow(id=i, amount=rupees(p), share=s) for i, p, s in rows[:5]])
        elif metric in ("largest_expense", "smallest_expense"):
            size = Transaction.amount_paise.desc() if metric == "largest_expense" else Transaction.amount_paise.asc()
            row = db.scalars(
                select(Transaction)
                .where(*_conditions(start, end, account_id, category_id, EntryKind.EXPENSE))
                .order_by(size, Transaction.date.desc())
                .limit(1)
            ).first()
            if row is None:
                speak = tpl.t("answer_nothing", lang, period=period_name)
                answer = Answer(metric=metric, period=period, range=rng, amount=0)
            else:
                key = "answer_largest" if metric == "largest_expense" else "answer_smallest"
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
    return AiOut(action="answer", request_id=req.id, engine=engine, speak_text=_cap(speak), answer=answer)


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
    if op == "delete":
        speak = tpl.t("confirm_delete", ctx.lang, old=_describe(db, old, ctx))
        card = old
    else:
        card = new or old
        account = db.get(Account, card.account_id)
        new_desc = _describe(db, card, ctx) + (f", {tpl.name_of(account, ctx.lang)}" if account else "")
        speak = tpl.t("confirm_edit", ctx.lang, old=_describe(db, old, ctx), new=new_desc)
    return AiOut(action="confirm", request_id=req.id, engine=engine, op=op, target_id=row.id, card=card,
                 original=old, source=row.source.value, speak_text=_cap(speak))


def _not_found(req: AiRequest, ctx: Context, engine: str) -> AiOut:
    req.action = req.action or "unknown"
    return AiOut(action="error", request_id=req.id, engine=engine, error_code="not_understood",
                 speak_text=tpl.t("not_found_entry", ctx.lang))


# --- the route -----------------------------------------------------------------------


@router.post("/ai", response_model=AiOut)
def understand(body: AiIn, db: Session = Depends(get_db)) -> AiOut:
    started = time.perf_counter()
    today = date.today()
    understander = get_understander()
    engine = understander.name

    req = _get_or_create_request(db, body, engine)
    ctx = _context(db, body, today)
    items = list(body.pending_items or [])
    index = body.item_index if body.item_index is not None and 0 <= body.item_index < len(items) else None

    def done(out: AiOut) -> AiOut:
        _finish(db, req, started)
        return out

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
    except Exception as exc:  # noqa: BLE001 - Gemini/Gemma down: never crash the voice panel
        from ..ai.gemini import AiBusy

        if not isinstance(exc, AiBusy):
            raise
        req.action = req.action or "unknown"
        return done(AiOut(action="error", request_id=req.id, engine=engine, error_code="ai_busy",
                          speak_text=tpl.t("ai_busy", body.lang)))

    # With a key, Gemini may have been skipped for Gemma or the parser: log the one that answered.
    engine = understander.name
    req.engine = engine

    if call is None:
        req.action = req.action or "unknown"
        return done(AiOut(action="error", request_id=req.id, engine=engine, error_code="not_understood",
                          speak_text=tpl.t("not_understood", body.lang), card=body.pending, cards=items,
                          item_index=index))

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
        row = _find_entry(db, call.args["which"], call.args["find"])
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
