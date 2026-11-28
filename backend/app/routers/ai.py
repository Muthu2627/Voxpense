"""POST /api/ai: the voice loop.

    text -> [understander: parser or Gemini] -> ToolCall -> validate against the DB
         -> ask (something missing) | confirm (complete card) | answer (a question) | error

Nothing here writes a transaction. The frontend saves a confirmed card with
POST /api/transactions, passing request_id so the usage log closes the loop.

Follow-ups and corrections: the frontend sends back `pending` (the card so far)
and the same `request_id`. The new sentence is merged into the card. If the
card was already complete (a correction after the confirm step), the request is
marked `edited`.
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
from ..ledger import balances_paise, median_amount_paise, resolve_period, spend_by, totals_paise, with_shares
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


def _context(db: Session, body: AiIn, today: date) -> Context:
    accounts = db.scalars(select(Account).order_by(Account.id)).all()
    categories = db.scalars(select(Category).order_by(Category.sort_order, Category.id)).all()
    default_id = next((a.id for a in accounts if a.is_default), accounts[0].id if accounts else None)
    return Context(
        today=today,
        lang=body.lang,
        accounts=[AccountRef(a.id, a.name_en, a.name_ta, a.type.value, list(a.keywords or []), a.is_default) for a in accounts],
        categories=[CategoryRef(c.id, c.kind.value, c.name_en, c.name_ta, list(c.keywords or [])) for c in categories],
        default_account_id=default_id,
        pending=body.pending.model_dump(mode="json") if body.pending else None,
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


def _merge(card: Card, args: dict, db: Session, today: date) -> Card:
    """Apply a tool call's args to the card, keeping only ids that exist and fit the type."""
    data = card.model_dump()
    if "type" in args and args["type"] in ("EXPENSE", "INCOME"):
        data["type"] = args["type"]
    if args.get("amount") is not None and 0 < float(args["amount"]) <= 10_000_000:
        data["amount"] = float(args["amount"])
    if args.get("account_id") is not None and db.get(Account, int(args["account_id"])) is not None:
        data["account_id"] = int(args["account_id"])
    if args.get("category_id") is not None:
        cat = db.get(Category, int(args["category_id"]))
        if cat is not None:
            data["category_id"] = cat.id
            data["type"] = cat.kind.value  # the category decides the type when they disagree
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
    return merged


def _ask(req: AiRequest, card: Card, ctx: Context, engine: str) -> AiOut:
    lang = ctx.lang
    if card.amount is None:
        return AiOut(action="ask", request_id=req.id, engine=engine, card=card, missing="amount",
                     speak_text=tpl.t("ask_amount", lang))
    if card.account_id is None:
        opts = [Option(id=a.id, label=tpl.name_of(a, lang)) for a in ctx.accounts]
        return AiOut(action="ask", request_id=req.id, engine=engine, card=card, missing="account", options=opts,
                     speak_text=tpl.t("ask_account", lang, options=tpl.join_options([o.label for o in opts], lang)))
    cats = [c for c in ctx.categories if c.kind == card.type.value]
    opts = [Option(id=c.id, label=tpl.name_of(c, lang)) for c in cats]
    return AiOut(action="ask", request_id=req.id, engine=engine, card=card, missing="category", options=opts,
                 speak_text=tpl.t("ask_category", lang, options=tpl.join_options([o.label for o in opts], lang)))


def _confirm(db: Session, req: AiRequest, card: Card, ctx: Context, engine: str) -> AiOut:
    lang = ctx.lang
    account = db.get(Account, card.account_id)
    category = db.get(Category, card.category_id)
    usual = median_amount_paise(db, card.category_id)
    unusual = paise(card.amount) > UNUSUAL_FACTOR * usual
    key = "confirm_income" if card.type == EntryKind.INCOME else "confirm_expense"
    speak = tpl.t(key, lang, amount=tpl.say_amount(card.amount, lang), category=tpl.name_of(category, lang),
                  account=tpl.name_of(account, lang), date=tpl.say_date(card.date, ctx.today, lang))
    if unusual:
        speak = tpl.t("unusual", lang, amount=tpl.say_amount(card.amount, lang)) + " " + speak
    return AiOut(action="confirm", request_id=req.id, engine=engine, card=card, speak_text=speak,
                 unusual=unusual, usual_amount=rupees(usual))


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

    if metric == "balance":
        account_id = account_id or ctx.default_account_id
        account = db.get(Account, account_id)
        bal = balances_paise(db)[account.id]
        key = "answer_owed" if account.is_owed else "answer_balance"
        speak = tpl.t(key, lang, account=tpl.name_of(account, lang), amount=tpl.say_amount(abs(rupees(bal)), lang))
        answer = Answer(metric="balance", amount=rupees(bal), account_id=account.id)
    else:
        period = args.get("period") or "month"
        try:
            start, end = resolve_period(period)
        except ValueError:
            period, (start, end) = "month", resolve_period("month")
        income, expense, _ = totals_paise(db, start, end, account_id, category_id)
        period_name = tpl.PERIOD_NAMES.get(lang, tpl.PERIOD_NAMES["en"]).get(period, period)
        if metric == "total_income":
            amount = income
            speak = tpl.t("answer_income", lang, amount=tpl.say_amount(rupees(amount), lang), period=period_name)
            breakdown: list[SpendRow] = []
        else:
            metric = "total_expense"
            amount = expense
            if category_id is not None:
                cat = db.get(Category, category_id)
                speak = tpl.t("answer_expense_cat", lang, amount=tpl.say_amount(rupees(amount), lang),
                              period=period_name, category=tpl.name_of(cat, lang))
                breakdown = []
            else:
                speak = tpl.t("answer_expense", lang, amount=tpl.say_amount(rupees(amount), lang), period=period_name)
                rows = with_shares(spend_by(db, Transaction.category_id, start, end))
                if account_id is not None:  # spend_by has no account filter; recompute narrowly
                    rows = with_shares([
                        (cid, totals_paise(db, start, end, account_id, cid)[1]) for cid, _, _ in rows
                    ])
                    rows = [r for r in rows if r[1] > 0]
                breakdown = [SpendRow(id=i, amount=rupees(p), share=s) for i, p, s in rows[:5]]
        answer = Answer(metric=metric, period=period, range=DateRange(from_=start, to=end), amount=rupees(amount),
                        account_id=account_id, category_id=category_id, breakdown=breakdown)

    req.action = "fetch"
    req.outcome = RequestOutcome.ANSWERED
    return AiOut(action="answer", request_id=req.id, engine=engine, speak_text=speak, answer=answer)


@router.post("/ai", response_model=AiOut)
def understand(body: AiIn, db: Session = Depends(get_db)) -> AiOut:
    started = time.perf_counter()
    today = date.today()
    understander = get_understander()
    engine = understander.name

    req = _get_or_create_request(db, body, engine)
    ctx = _context(db, body, today)

    try:
        call: ToolCall | None = understander.understand(body.text, ctx)
    except Exception as exc:  # noqa: BLE001 - Gemini/Gemma down: never crash the voice panel
        from ..ai.gemini import AiBusy

        if not isinstance(exc, AiBusy):
            raise
        req.action = req.action or "unknown"
        out = AiOut(action="error", request_id=req.id, engine=engine, error_code="ai_busy",
                    speak_text=tpl.t("ai_busy", body.lang))
        _finish(db, req, started)
        return out

    if call is None:
        req.action = req.action or "unknown"
        out = AiOut(action="error", request_id=req.id, engine=engine, error_code="not_understood",
                    speak_text=tpl.t("not_understood", body.lang), card=body.pending)
        _finish(db, req, started)
        return out

    if call.tool == "fetch_report" and body.pending is None:
        out = _answer(db, req, call.args, ctx, engine)
        _finish(db, req, started)
        return out

    # create_transaction or ask_followup: build or extend the card
    req.action = "create"
    was_complete = body.pending is not None and _is_complete(body.pending)
    card = _merge(body.pending or Card(), call.args, db, today)
    if was_complete:
        req.edited = True

    out = _confirm(db, req, card, ctx, engine) if _is_complete(card) else _ask(req, card, ctx, engine)
    _finish(db, req, started)
    return out


def _finish(db: Session, req: AiRequest, started: float) -> None:
    req.latency_ms = int((time.perf_counter() - started) * 1000)
    db.commit()
