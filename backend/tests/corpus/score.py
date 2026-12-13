"""Score an understander on the labelled test sentences in this folder.

    en.jsonl, ta.jsonl  one labelled sentence per line (written from how people talk,
                        not from the parser's rules; see the notes, section 12)

A sentence counts as understood only when every labelled field matches: the tool,
and for an entry the type, amount, account, category and day. Sentences with an
amount in digits are also tried with two other amounts, so each language has
about 1,000 test sentences.

    cd backend
    .venv\\Scripts\\python.exe -m tests.corpus.score                  # rule-based parser, both languages
    .venv\\Scripts\\python.exe -m tests.corpus.score --lang ta --show 40   # list 40 misses
    .venv\\Scripts\\python.exe -m tests.corpus.score --engine gemma --limit 150 --no-variants
        (uses GEMINI_API_KEY from ..\\.env; Gemma allows 30 requests a minute, Gemini
         Flash-Lite 15 a minute and 500 a day, so keep --limit small for gemini)

Misses are written to tests/corpus/misses-<lang>-<engine>.txt.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

VARIANT_AMOUNTS = [35, 120, 480, 1250, 7600, 25000, 90, 2200]
ACCOUNT_KEYS = {"Cash": "cash", "Canara Bank": "bank", "HDFC Card": "card"}


def load(lang: str, variants: bool = True, holdout: bool = False) -> list[dict]:
    name = f"holdout_{lang}.jsonl" if holdout else f"{lang}.jsonl"
    rows = [json.loads(line) for line in (HERE / name).read_text(encoding="utf-8").splitlines() if line.strip()]
    out = list(rows)
    if variants:
        for i, row in enumerate(rows):
            if row["intent"] not in ("create", "followup") or not row.get("amount"):
                continue
            amount = row["amount"]
            digits = str(int(amount)) if float(amount).is_integer() else str(amount)
            if not re.search(rf"(?<![\d,]){re.escape(digits)}(?![\d,])", row["text"]):
                continue
            for k in range(3):
                new = VARIANT_AMOUNTS[(i + k * 3) % len(VARIANT_AMOUNTS)]
                if new == amount:
                    continue
                text = re.sub(rf"(?<![\d,]){re.escape(digits)}(?![\d,])", str(new), row["text"], count=1)
                out.append({**row, "text": text, "amount": new, "variant": True})
    return out


class Book:
    """A seeded in-memory book and a way to build the understander's Context."""

    def __init__(self, book_id: int | None = None, user_id: int | None = None) -> None:
        """Without arguments (the command line) it makes its own person and book;
        a test passes the signed-in person's book."""
        from app import db as database
        from app.seed import reset_and_seed

        database.create_tables()
        # Book data needs a book: a person "corpus" with one book, made once.
        from sqlalchemy import select

        from app import books as book_service
        from app.models import BookMember, User

        with database.SessionLocal() as plain:
            user = None if book_id is None else plain.get(User, user_id)
            if user is None:
                user = plain.scalar(select(User).where(User.phone == "+919000000099"))
            if user is None:
                user = User(phone="+919000000099", name="Corpus")
                plain.add(user)
                plain.commit()
                book_service.create_book(plain, user, "Corpus")
            if book_id is None:
                book_id = plain.scalar(select(BookMember.book_id).where(BookMember.user_id == user.id))
            user_id = user.id
        self.session = database.use_book(database.SessionLocal(), book_id, user_id)
        reset_and_seed(self.session)
        from app.models import Account, Category

        self.account_key = {a.id: ACCOUNT_KEYS.get(a.name, a.name) for a in self.session.query(Account)}
        self.category_key = {c.id: c.key for c in self.session.query(Category)}
        self.category_kind = {c.id: c.kind.value for c in self.session.query(Category)}
        self.ids = {v: k for k, v in self.account_key.items()}

    def context(self, lang: str, pending: dict | None):
        from app.routers import ai as ai_route
        from app.schemas import AiIn, Card

        body = AiIn(text="x", lang=lang, pending=Card(**pending) if pending else None)
        return ai_route._context(self.session, body, date.today())


# A card waiting for an answer: followups and yes/no are said while one is open.
OPEN_CARD = {"type": "EXPENSE", "amount": 200, "account_id": None, "category_id": None, "date": None, "note": ""}


def day_of(value: str | None) -> str:
    if not value:
        return "today"
    d = date.fromisoformat(value)
    return {0: "today", 1: "yesterday", 2: "day_before"}.get((date.today() - d).days, value)


def entry_fields(args: dict, book: Book) -> dict:
    cat = args.get("category_id")
    kind = args.get("type") or (book.category_kind.get(cat) if cat else None) or "EXPENSE"
    amount = args.get("amount")
    return {
        "type": kind,
        "amount": float(amount) if amount is not None else None,
        "account": book.account_key.get(args.get("account_id")),
        "category": book.category_key.get(cat),
        "date": day_of(args.get("date")),
    }


def got(call, book: Book) -> dict:
    """The understander's answer in the corpus's label shape."""
    if call is None:
        return {"intent": "none"}
    a = call.args
    if call.tool == "create_transaction":
        return {"intent": "create", **entry_fields(a, book)}
    if call.tool == "create_many":
        return {"intent": "create_many", "items": [entry_fields(i, book) for i in a["items"]]}
    if call.tool == "fetch_report":
        metric = a.get("metric")
        if metric == "balance" and a.get("account_id") is None:
            metric = "total_balance"  # what the route does
        return {"intent": "fetch", "metric": metric, "period": a.get("period") or "month",
                "account": book.account_key.get(a.get("account_id")), "category": book.category_key.get(a.get("category_id"))}
    if call.tool == "control":
        intent = a.get("intent")
        if intent == "open":
            return {"intent": "open", "page": a.get("target")}
        if intent == "set_language":
            return {"intent": "language", "value": a.get("target")}
        return {"intent": "control", "value": intent}
    if call.tool == "change_transaction":
        return {"intent": "change", "action": a.get("action"), "which": a.get("which")}
    if call.tool == "chat":
        return {"intent": "smalltalk", "topic": a.get("topic")}
    return {"intent": call.tool}


def matches(row: dict, out: dict) -> tuple[bool, str]:
    want = row["intent"]
    if want == "followup":
        # A followup is answered with create_transaction carrying only what was said.
        if out["intent"] != "create":
            return False, f"tool {out['intent']}"
        for f in ("amount", "account", "category", "date"):
            if row.get(f) is not None and row[f] != out.get(f):
                return False, f"{f}: want {row[f]} got {out.get(f)}"
        return True, ""
    if want != out["intent"]:
        return False, f"tool {out['intent']}"
    if want == "create":
        for f in ("type", "amount", "account", "category", "date"):
            w, g = row.get(f), out.get(f)
            if f == "amount" and w is not None and g is not None:
                if abs(float(w) - float(g)) > 0.01:
                    return False, f"amount: want {w} got {g}"
            elif w != g:
                return False, f"{f}: want {w} got {g}"
        return True, ""
    if want == "create_many":
        if len(row["items"]) != len(out["items"]):
            return False, f"items: want {len(row['items'])} got {len(out['items'])}"
        for i, (w, g) in enumerate(zip(row["items"], out["items"])):
            ok, why = matches({"intent": "create", **w}, {"intent": "create", **g})
            if not ok:
                return False, f"item {i + 1} {why}"
        return True, ""
    if want == "fetch":
        fields = ["metric", "account", "category"] + ([] if row["metric"] == "balance" else ["period"])
        for f in fields:
            if row.get(f) != out.get(f):
                return False, f"{f}: want {row.get(f)} got {out.get(f)}"
        return True, ""
    keys = {"control": ["value"], "open": ["page"], "language": ["value"], "change": ["action", "which"],
            "smalltalk": ["topic"], "none": []}[want]
    for f in keys:
        if row.get(f) != out.get(f):
            return False, f"{f}: want {row.get(f)} got {out.get(f)}"
    return True, ""


def make_understander(engine: str):
    if engine == "parser":
        from app.ai.parser import RuleBasedParser

        return RuleBasedParser(), 0.0
    from app.ai.gemini import GeminiUnderstander
    from app.config import settings

    if not settings.gemini_key_set:
        sys.exit("GEMINI_API_KEY is not set (put it in ..\\.env or the environment).")
    # Free tier: Gemma allows about 3 requests a minute here (each request carries the whole
    # account and category list, and the limit is on tokens per minute); Gemini Flash-Lite 15.
    if engine == "backup":
        return GeminiUnderstander(settings.gemini_api_key, settings.gemini_fallback_model, "gemini-backup", 30000), 4.0
    return GeminiUnderstander(settings.gemini_api_key, settings.gemini_model, "gemini", 10000), 4.1


def score(lang: str, engine: str = "parser", variants: bool = True, limit: int | None = None,
          book: Book | None = None, understander=None, holdout: bool = False) -> dict:
    book = book or Book()
    if understander is None:
        understander, pause = make_understander(engine)
    else:
        pause = 0.0
    rows = load(lang, variants, holdout)
    if limit:
        step = max(1, len(rows) // limit)
        rows = rows[::step][:limit]
    per = defaultdict(Counter)
    misses = []
    for row in rows:
        pending = OPEN_CARD if row["intent"] in ("followup", "control") else None
        ctx = book.context(lang, pending)
        call, why_err = None, ""
        for attempt in range(6):
            try:
                call = understander.understand(row["text"], ctx)
                why_err = ""
                break
            except Exception as exc:  # noqa: BLE001 - a model error counts as a miss
                why_err = f"error {type(exc).__name__}"
                busy = any(code in str(exc) for code in ("429", "RESOURCE_EXHAUSTED", "504", "DEADLINE", "503"))
                if not (pause and busy):
                    break
                time.sleep(30 * (attempt + 1))  # rate limited or slow: wait, then the same sentence again
        if why_err:
            per["_errors"]["total"] += 1
        out = got(call, book)
        ok, why = matches(row, out)
        per[row["intent"]]["total"] += 1
        per[row["intent"]]["ok"] += ok
        if not ok:
            misses.append((row, why_err or why))
        if pause:
            time.sleep(pause)
    errors = per.pop("_errors", Counter())["total"]
    total = sum(c["total"] for c in per.values())
    good = sum(c["ok"] for c in per.values())
    return {"lang": lang, "engine": engine, "total": total, "ok": good, "rate": good / total if total else 0,
            "errors": errors,
            "per_intent": {k: (v["ok"], v["total"]) for k, v in sorted(per.items())}, "misses": misses}


def _load_env_file(path: Path) -> None:
    """KEY=value lines from the repo's .env, without overriding the environment."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())
    from app import config

    config.settings.__init__()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", choices=["en", "ta", "both"], default="both")
    ap.add_argument("--engine", choices=["parser", "gemini", "backup"], default="parser")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--no-variants", action="store_true")
    ap.add_argument("--show", type=int, default=0, help="print this many misses")
    ap.add_argument("--holdout", action="store_true", help="the held-out sentences (never used for tuning)")
    args = ap.parse_args()
    if args.engine != "parser":
        _load_env_file(HERE.parents[2] / ".env")
    book = Book()
    for lang in (["en", "ta"] if args.lang == "both" else [args.lang]):
        res = score(lang, args.engine, not args.no_variants, args.limit, book, holdout=args.holdout)
        errors = f", {res['errors']} still failing after retries" if res["errors"] else ""
        print(f"\n{lang} / {args.engine}: {res['ok']} of {res['total']} understood ({res['rate']:.1%}){errors}", flush=True)
        for intent, (ok, tot) in res["per_intent"].items():
            print(f"  {intent:12} {ok:4}/{tot:<4} {ok / tot:6.1%}")
        path = HERE / f"misses-{lang}-{args.engine}{'-holdout' if args.holdout else ''}.txt"
        path.write_text("\n".join(f"{why:40} | {row['text']}" for row, why in res["misses"]), encoding="utf-8")
        for row, why in res["misses"][: args.show]:
            print(f"    {why:40} | {row['text']}")


if __name__ == "__main__":
    main()
