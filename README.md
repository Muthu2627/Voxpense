# Voxpense

A voice-first household money notebook. Say "Lunch, 200 rupees, paid in cash" in Tamil, English or a mix; Voxpense reads it back, saves it only after you confirm, and answers questions like "How much did we spend this month?" out loud.

Built for the Wispr Flow "Voice-first India" hackathon. Theme: everyday access for all. State: Tamil Nadu.

## Run it

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/).

```bash
git clone https://github.com/Muthu2627/Voxpense.git
cd Voxpense
docker compose up --build
```

Open http://localhost:3000. The API reference with a "Try it out" button is at http://localhost:3000/api/docs.

The app starts **without any keys or a `.env` file**. It opens on a sign-in screen: type any 10-digit mobile number (or switch to email), and because nothing is set up yet to send codes the 6-digit code is shown right there; type it in (and your name the first time) and you are in. You get your own **book** with a default **Cash** account and 30 categories, ready for the first entry. To see the app with data, choose **Load sample data** when the app asks (three accounts, two weeks of entries dated from today). Without a Gemini key the voice assistant uses a built-in rule-based parser that handles short sentences such as "Lunch 200 cash" or "இந்த மாதம் எவ்வளவு செலவு?".

Data is kept in a Docker volume between restarts. `docker compose down -v` wipes it, accounts included; the next start is empty again.

### Accounts, books and family sharing

- **Sign in** with your mobile number and a 6-digit code texted to it, or with your email instead; you stay signed in for 90 days. There is no password.
- **Books**: each person's data lives in a book. You can be in up to three books (ones you created or joined), and switch between them at the top of the app. Language and voice settings are your own for each book.
- **Sharing**: an owner invites people by mobile number or email, or with a family code several people can use. Roles: **Owner** (everything), **Member** (adds transactions, changes only their own), **Viewer** (looks and asks questions). Each transaction shows who added it.

### Transfers, loans and credit cards

- **Transfers**: move money between two accounts (bank to cash, bank to card) from Accounts or the Add screen. Both balances change; it is not counted as spent or income.
- **Loans with people** (Accounts › Loans): record money you lent or borrowed, with or without simple interest (a rate per month or per year), a due date and repayments. A repayment pays the interest due first, then the loan; only the interest counts as income or expense. A loan past its due date shows an **Overdue** badge.
- **Credit cards**: set the bill date, payment due date, and optionally the interest a month and the late fee. Accounts and Home show the current bill, its minimum and "Due on …", and Overdue once the date has passed with the bill not fully paid. A bill not paid in full gets interest on the next bill date; less than the minimum paid gets the late fee.

### Sending the login code: SMS first, email as the alternative

With neither SMS nor email set up the code is shown on the login screen, which is fine on your own machine but means anyone can sign in as anyone. Before putting the app somewhere others can reach, copy `.env.example` to `.env` and fill in at least one way:

- **SMS** (the default on the login screen): `MC_CUSTOMER_ID` and `MC_PASSWORD` from a [Message Central](https://messagecentral.com) account (its Verify Now service texts OTPs in India with no DLT paperwork and gives free test credits).
- **Email**: `SMTP_HOST`, `SMTP_USER` and `SMTP_PASSWORD` (for Gmail: `smtp.gmail.com`, the address, and an [app password](https://myaccount.google.com/apppasswords)).

A way whose keys are missing is simply not offered on the login screen (`GET /api/auth/methods`). On Render, set the same names under the service's Environment tab.

Some hosts block SMTP (Render's free plan does, so the code never arrives). There, set `BREVO_API_KEY` (a free [Brevo](https://www.brevo.com) key) and `SMTP_FROM` (an address verified as a sender in Brevo) instead; mail then goes over HTTPS.

### With a Gemini key (long and mixed-language sentences)

1. Copy `.env.example` to `.env`.
2. Paste your key from [Google AI Studio](https://aistudio.google.com/apikey) after `GEMINI_API_KEY=`.
3. Run `docker compose up --build` again.

`.env` is ignored by Git. Never commit a real key. All settings are listed in `.env.example`.

## Develop without Docker

Backend (Python 3.12; [uv](https://docs.astral.sh/uv/) is the quickest way to get it):

```bash
cd backend
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/uvicorn app.main:app --reload --port 8000
```

Without uv: `python3.12 -m venv .venv`, activate it, `pip install -r requirements.txt`, then the same uvicorn line. The database is created at `backend/data/voxpense.db`.

Tests:

```bash
cd backend && .venv/bin/python -m pytest -q
```

Frontend (Node 20), in a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. Vite forwards `/api` calls to the backend on port 8000.

## Project layout

```
backend/
  app/main.py           app factory, startup (create tables, seed), health, serves the React build
  app/config.py         settings from environment variables (see .env.example)
  app/db.py             SQLAlchemy engine and per-request session
  app/models.py         tables: accounts, categories, transactions, ai_requests
  app/schemas.py        request/response shapes; rupees <-> paise conversion
  app/seed.py           startup baseline (Cash + categories) and the sample book loaded by /api/admin/reset
  app/ledger.py         all the maths: periods, totals, balances, spend by group, medians
  app/routers/          one file per API group: meta, accounts, transactions, summary, ai, ai_requests, admin
  app/ai/engine.py      the Understander interface between the API and the AI layer
  app/ai/parser.py      rule-based understander (no key needed)
  app/ai/gemini.py      Gemini function-calling understander (placeholder, Muthu)
  app/ai/templates.py   fixed English and Tamil reply sentences, number-to-words
  tests/                pytest suite (in-memory SQLite)
frontend/               React (Vite) app
docs/
  API.md                       API reference for the frontend: every route with request/response examples
  Backend_Plan.md              backend design and build order
  voxpense-prototype.html      clickable UI prototype: the target for the real screens
  Voxpense_Planning_Notes.md   full plan: features, AI design, Round 2 scope
Dockerfile              builds the React app, then runs FastAPI on port 3000 (or $PORT)
docker-compose.yml      one command to start everything, with a volume for the database
.env.example            settings template (copy to .env)
```

## How it works

Speak (Wispr Flow or the in-app mic) → the text goes to `POST /api/ai` → an *understander* turns it into structured data (Gemini function calling when a key is set, the rule-based parser otherwise) → the server validates the ids against the database, fills a reply template in the app language, and returns a confirm card → the phone shows and speaks it → nothing is saved until the user says yes, which calls `POST /api/transactions`.

The AI only understands sentences. All totals, balances and medians are computed by `ledger.py` from the saved entries, so spoken numbers always match the data. Every voice request is logged in `ai_requests` with its outcome (confirmed, edited, cancelled, failed, answered, undone) for the pilot's usage report.

Money is stored as integer paise and exposed as rupees. The database is SQLite in one file; swapping `DATABASE_URL` to PostgreSQL needs no code change.

## Check before submitting

Run this on a machine that is **not** the one you develop on, with no `.env`:

1. `git clone … && cd Voxpense && docker compose up --build`
2. http://localhost:3000 shows the app, not a server page.
3. http://localhost:3000/api/health returns `{"status": "ok", "db": "ok", "ai_engine": "parser", ...}`.
4. In the voice panel, "Lunch 200 cash" produces a confirm card; "yes" saves it; Home updates.
5. `docker compose down -v && docker compose up` starts clean: Cash + categories only. `POST /api/admin/reset` loads the sample book for the demo.

## Team

| Area | Owner |
| --- | --- |
| FastAPI, SQLite, APIs, seed data, Docker, hosting | Surendhar |
| React screens, in-app mic, speech output, Tamil/English labels, TalkBack | Frontend |
| Gemini function calling, parser, reply templates, tests, demo, deck | Muthu |

### Working together

1. Pull the latest `main`: `git pull`
2. Make a branch: `git switch -c your-feature`
3. Commit and push it: `git push -u origin your-feature`
4. Open a pull request on GitHub; someone else reviews and merges it.
