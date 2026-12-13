# Voxpense — Backend plan for the Round 2 prototype

Owner: Surendhar (server). Scope: FastAPI app, SQLite tables, APIs, seed data, Docker, hosting.
Muthu owns the understanding layer (Gemini + rule-based parser + reply templates); the frontend owns React.
Source of truth for behaviour: `docs/Voxpense_Planning_Notes.md` sections 6 and 8, and `docs/voxpense-prototype.html`.

Deadline: 30 Nov 11:59 PM. Judges run `docker compose up` on a fresh clone with no `.env`; port 3000 must show the app.

---

## 1. Where we are

- Skeleton only: `GET /api/health` and the SPA catch-all in `backend/app/main.py`; `config.py` reads `GEMINI_API_KEY`.
- Multi-stage Dockerfile (Node build → python:3.12-slim), compose exposes `3000:3000`, `.env.example` present. This already satisfies the "starts without keys" rule.
- Branch `patch_expense_entries` is identical to `main`.
- **Docker is not installed on this Mac.** The fresh-clone test (the one thing the judges do) cannot run here until Docker Desktop or Colima is installed.

---

## 2. Design rules the backend enforces

1. **The code calculates, the AI only understands.** Every total, balance and median comes from SQL over saved rows. `/api/ai` never trusts a number the model produced except the amount the user said.
2. **Nothing is saved by `/api/ai`.** It returns a card; only `POST /api/transactions` writes.
3. **Works with no key.** Engine selection: Gemini 3.5 Flash-Lite if `GEMINI_API_KEY` set → Gemini 3.1 Flash-Lite on 429 / 5xx / timeout → rule-based parser if no key or both fail. `/api/health` and `/api/meta` report which engine is active so the UI can show "Gemini key not set".
4. **One default book, no login.** Tables carry no `user_id`/`book_id` for the prototype (roadmap slide).
5. **Money is integer paise in the DB, rupees in the API.** No float drift; `250` in, `250` out.
6. **Sample data is loaded only by `POST /api/admin/reset`**, dated relative to today so Home shows a live-looking fortnight. Startup creates just a default Cash account and the categories.

---

## 3. Database (SQLite + SQLAlchemy 2.x)

File: `data/voxpense.db` (Docker volume `voxpense-data:/app/data`). `DATABASE_URL` env with that default; tests use in-memory SQLite.

### accounts
| column | type | notes |
| --- | --- | --- |
| id | INTEGER PK | |
| name | TEXT | unique, case-insensitive; stored exactly as sent |
| type | TEXT enum | CASH, BANK, DEBIT_CARD, UPI, CREDIT_CARD, LOAN, INVESTMENT, OTHER |
| opening_paise | INTEGER | negative for CREDIT_CARD / LOAN (stored as owed) |
| is_default | BOOLEAN | exactly one row true; set in a transaction |
| bill_day, due_day | INTEGER null | credit cards only, 1–31 |
| autopay | BOOLEAN | credit cards only |
| keywords | JSON list | parser match words; defaults derived from name words (`"SBI Savings"` → `["sbi","savings"]`) so new accounts work by voice at once |
| created_at, updated_at | DATETIME | |

### categories
| column | type | notes |
| --- | --- | --- |
| id | INTEGER PK | |
| kind | TEXT enum | EXPENSE, INCOME |
| name | TEXT | stored exactly as sent |
| color | TEXT | CSS token name from the prototype (`--c2`) |
| keywords | JSON list | from `CATS` in the prototype |
| sort_order | INTEGER | |

Seeded with the 12 categories in the prototype (9 expense, 3 income). No create/edit API in the prototype.

### transactions
| column | type | notes |
| --- | --- | --- |
| id | INTEGER PK | |
| type | TEXT enum | EXPENSE, INCOME |
| amount_paise | INTEGER | > 0, ≤ 1 crore |
| account_id | FK accounts | RESTRICT |
| category_id | FK categories | kind must equal `type` |
| date | DATE | ISO, indexed |
| note | TEXT | ≤ 200 chars, may be empty |
| source | TEXT enum | AI_SPEECH, AI_TEXT, FORM |
| ai_request_id | FK ai_requests null | links a saved card to its voice request |
| created_at, updated_at | DATETIME | |

Index on `(date)`, `(account_id)`, `(category_id)`. Hard delete (undo); audit log is roadmap.

### ai_requests (usage log shown in Settings)
| column | type | notes |
| --- | --- | --- |
| id | INTEGER PK | |
| at | DATETIME | |
| mode | TEXT | SPEECH, TEXT |
| lang | TEXT | en, ta, mixed |
| action | TEXT null | create, fetch, unknown |
| outcome | TEXT | PENDING → CONFIRMED, EDITED, CANCELLED, FAILED, ANSWERED, UNDONE |
| followups | INTEGER | |
| edited | BOOLEAN | |
| engine | TEXT | gemini, gemini-backup, parser, tap |
| latency_ms | INTEGER | |
| transaction_id | FK null | |

Spoken text is **not** stored by default (`LOG_AI_TEXT=false`), matching the "demo with sample data" privacy note.

Settings like language, read-aloud and speech rate stay in the browser (localStorage), as in the prototype. The default account lives in the DB (`accounts.is_default`).

---

## 4. API (all JSON under `/api`; FastAPI gives `/api/docs` for free)

### Reference and health
- `GET /api/health` → `{status, db: "ok", ai_engine, gemini_key_set, version}`
- `GET /api/meta` → `{today, accounts:[…with balance], categories, default_account_id, ai_engine, gemini_key_set}` — one call to boot the UI.

### Accounts
- `GET /api/accounts` → each with `balance` (opening + income − expense) and `owed` flag for card/loan.
- `POST /api/accounts` `{name, type?, opening, is_default?, bill_day?, due_day?, autopay?}` → 201. Card/loan `opening` is the amount owed as a positive number; stored negative. 409 on duplicate name.
- `PUT /api/accounts/{id}` same body; response includes `balance_today`.
- `DELETE /api/accounts/{id}` → 204; **409** `{detail, entry_count}` while entries use it; **409** if it is the last account. Deleting the default moves the default to the first remaining account.

### Transactions
- `GET /api/transactions?period=&from=&to=&account_id=&category_id=&type=&limit=` → `{range:{from,to}, totals:{income,expense,net}, items:[…]}` sorted by date desc, id desc. `period` values: `today, yesterday, week, prevWeek, month, lastMonth, all, custom` (same names as the prototype).
- `POST /api/transactions` `{type, amount, account_id, category_id, date, note, source, ai_request_id?}` → 201 with the row. Validates kind match, account exists, amount range. If `ai_request_id` is given, marks the request CONFIRMED (or EDITED when the request has `edited=true`) and links it.
- `PUT /api/transactions/{id}` → edit from the Entries list.
- `DELETE /api/transactions/{id}?reason=undo` → 204; with `reason=undo` the linked request becomes UNDONE.

### Summary (Home screen and voice answers share this)
- `GET /api/summary?period=month` → `{range, income, expense, left, by_category:[{category_id, amount, share}], by_account:[{account_id, amount, share}], balances:[{account_id, balance, owed}], recent:[8 latest]}`.

### Voice
- `POST /api/ai` `{text, mode: "speech"|"text", lang: "en"|"ta", history:[…], pending:{…}|null, request_id?}`
  → `{action: "ask"|"confirm"|"answer"|"error", request_id, card, speak_text, options, missing, unusual, engine}`.
  Backend responsibilities inside this route: create/update the `ai_requests` row and return `request_id`; pass accounts, categories and today's date to the engine; validate returned ids; drop a category whose kind does not match the type; compute `unusual = amount > 10 × median(category)`; answer `fetch_report` by calling the same SQL as `/api/summary`. Muthu's code is called through one interface:
  ```python
  class Understander(Protocol):
      def understand(self, text: str, ctx: Context) -> ToolCall | None: ...
  ```
  with `ToolCall` = `create_transaction(...)` | `fetch_report(...)` | `ask_followup(...)`, exactly the shapes in planning-notes section 3. `ai/parser.py`, `ai/gemini.py` and `ai/templates.py` are Muthu's files; the backend ships a minimal parser stub so the loop works end to end on day one.
- `GET /api/ai-requests?limit=50` → usage log for Settings.
- `PATCH /api/ai-requests/{id}` `{outcome: "CANCELLED"|"FAILED"|"ANSWERED", followups?, edited?}` → for outcomes that happen without a save.

### Admin
- `POST /api/admin/reset` → wipes and loads the sample book (Settings › Load sample data); the only source of sample entries. Disabled when `APP_ENV=production` unless `ALLOW_RESET=true`.

Error shape everywhere: `{detail: "message", code: "snake_case", field?: "name"}` so the UI can name the missing field.

---

## 5. Code layout

```
backend/
  app/
    main.py          app factory, CORS (dev only), routers, SPA catch-all
    config.py        GEMINI_API_KEY, DATABASE_URL, APP_ENV, ALLOW_RESET, AI_WORDING, LOG_AI_TEXT
    db.py            engine, SessionLocal, get_db, create_all on startup
    models.py        the four tables
    schemas.py       Pydantic in/out models (rupees ⇄ paise conversion here)
    seed.py          accounts, categories, 14 days of entries relative to today
    ledger.py        resolve_period(), totals(), balance(), median_amount(), summary()
    routers/         meta.py accounts.py transactions.py summary.py ai.py ai_requests.py admin.py
    ai/              engine.py (Understander protocol + selection)  parser.py  gemini.py  templates.py  ← Muthu
                     wording.py: Gemini words the answers to questions from the computed facts
                     (number check, 4 s wait then the template, digits → words before speaking)
  tests/
    conftest.py      TestClient on in-memory SQLite, seeded
    test_accounts.py test_transactions.py test_summary.py test_ai_shell.py
  requirements.txt   fastapi, uvicorn[standard], sqlalchemy>=2, pydantic>=2, google-genai, pytest, httpx
```

---

## 6. Docker and hosting

docker-compose.yml changes:
```yaml
services:
  app:
    build: .
    ports: ["3000:3000"]
    environment:
      GEMINI_API_KEY: ${GEMINI_API_KEY:-}
      DATABASE_URL: sqlite:////app/data/voxpense.db
    volumes:
      - voxpense-data:/app/data
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request;urllib.request.urlopen('http://localhost:3000/api/health')"]
      interval: 15s
      timeout: 3s
      retries: 5
    restart: unless-stopped
volumes:
  voxpense-data:
```
Dockerfile: keep the two stages; add `RUN mkdir -p /app/data`; pin base images; no `.env` copied (`.dockerignore` already excludes it, verify).

Fresh-clone checklist (run on a second machine or after installing Docker here):
1. `git clone … && cd Voxpense && docker compose up --build` with no `.env`.
2. `http://localhost:3000` shows Home with seeded data, voice panel says "Gemini key not set", "Lunch 200 cash" works through the parser.
3. `docker compose down -v && docker compose up` starts a fresh book; `POST /api/admin/reset` loads the sample data.

Hosting: Render free web service from the Dockerfile; `GEMINI_API_KEY` set in Render's environment only; `PORT` honoured (Render injects it) → start command `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-3000}`; cron-job.org ping to `/api/health` every 10 min; data resets on restart, which the seed handles.

---

## 7. Order of work (about 7 hours)

| # | Step | Done when | Est. |
| --- | --- | --- | --- |
| 1 | `db.py`, `models.py`, `seed.py`, `GET /api/meta` | Fresh start creates DB and seeds; `/api/meta` returns 3 accounts, 12 categories | 1h |
| 2 | Accounts CRUD + tests | 409 cases pass; default-account rule holds | 1h |
| 3 | Transactions CRUD + filters + tests | Entries filters from the prototype all map to one query | 1.5h |
| 4 | `ledger.py` + `GET /api/summary` | Numbers match the prototype's `total()`/`balance()` for the seed | 1h |
| 5 | `/api/ai` shell, `ai_requests`, `Understander` protocol, parser stub | Full loop works: ask → confirm → save → undo, all logged | 1h |
| 6 | Docker volume + healthcheck, README, fresh-clone test | Judges' command passes on a machine with Docker | 0.5h |
| 7 | Render deploy + keep-alive | HTTPS link works without a key, then with it | 1h |

Hand-offs: freeze sections 3 and 4 of this file with Muthu and the frontend before step 2 so all three can build in parallel; `/api/docs` is the live contract after that.

---

## 8. Risks and open points

- **No Docker locally.** Install Docker Desktop (or Colima + docker-compose) before step 6, or arrange the fresh-clone test on a teammate's laptop.
- **ID style.** The prototype uses string ids (`cash`, `food`); the API uses integers. The frontend needs to key on ids from `/api/meta`, not the slugs.
- **Other languages** need no schema change: `name` is one column holding whatever the user typed, and keywords already mix scripts.
- **Period "week"** starts Monday in the prototype; `resolve_period()` must match (Python `weekday()` makes this natural).
- **Render free tier** sleeps and wipes disk; both handled, but the first request after sleep takes ~30 s. Mention in the demo video or warm it up before recording.
