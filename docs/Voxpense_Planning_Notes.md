# Voxpense — Planning Notes (Wispr Flow "Voice-first India" Hackathon)

Team lead: Muthu · Last updated: 29 Nov 2026

Voxpense (previously "Pesu Kanakku") is a voice-first household money notebook. This file collects every decision made during planning, the final Round 1 submissions, the Round 2 prototype plan, the clickable UI prototype (section 8, full HTML in Appendix A), and the decisions made after it: repo, Wispr Flow, AI key, theme and final categories (section 9), the five-stage AI voice loop as planned (section 10), the voice assistant as built on branch `feature/ai-chat-flow` (section 11), and the understanding architecture, coverage scores and fixes from 29 Nov evening (section 12; read 11 and 12 first for the current state).

---

## 1. Team

| Person | Strength | Role |
| --- | --- | --- |
| Muthu | .NET (WinUI, WPF), product and QA | AI layer, reply templates, testing, demo video, pitch deck |
| Friend 1 | Java and server development, SQLite | Backend APIs, database, Docker, hosting |
| Friend 2 | Ember.js | React frontend screens, speech output, accessibility |

---

## 2. Tech stack (final)

| Layer | Full product | Round 2 prototype |
| --- | --- | --- |
| Frontend | React (Vite) PWA, react-i18next | Same |
| Backend | Python FastAPI (JWT, SQLAlchemy, Pydantic) — switched from Java Spring Boot | Same |
| Database | PostgreSQL | SQLite (fewest things to break when judges run `docker compose up`) |
| Hosting | Oracle Cloud Always Free VM, Docker Compose, Caddy for HTTPS | Render (HTTPS included) or Oracle if the account is already active |
| Speech to text | Wispr Flow (types into the focused text box) | Wispr Flow + in-app mic using the browser's Web Speech API |
| AI (understanding) | Gemini Flash-Lite, Gemma 4 fallback | Same + rule-based parser when no key is set |
| Text to speech | Browser `speechSynthesis` with phone voices (ta-IN, hi-IN, en-IN) | Same |

### Why these choices

- **React** over Ember or Blazor: biggest ecosystem, AI coding tools generate it most reliably; Blazor's large first download is slow on budget phones.
- **FastAPI**: less code, strong Gemini Python SDK, Pydantic models double as tool schemas; lighter and faster to start than Spring Boot.
- **Oracle Cloud** notes: needs a card at sign-up; ARM capacity can be "out of capacity"; Always Free resources only in the home region (pick Mumbai or Hyderabad); idle instances may be reclaimed after 7 days; Postgres on your own VM needs your own backups (`pg_dump` to Object Storage); HTTPS needs a domain (e.g. DuckDNS) + Caddy.
- **Avoided** Render free for the full product backend (sleeps after 15 min idle, 30–50 s cold start); acceptable for the prototype with a keep-alive ping.

---

## 3. AI and speech design

### The flow

Speak → Wispr Flow (or in-app mic) puts text in the box → React sends `{text, mode, lang}` to the backend → backend sends the text plus today's date and the book's accounts and categories to Gemini → Gemini returns **JSON only** via function calling → backend validates ids, builds the reply from a **template in the user's language** → phone shows it and speaks it → nothing is saved until the user confirms.

**Key rule: the AI only turns a sentence into structured data.** It never calculates totals and never writes the user-facing text. Java/Python code does all maths and builds replies from fixed Tamil, Hindi and English templates, so spoken numbers always match the database.

### Example

| # | Where | What happens |
| --- | --- | --- |
| 1 | Phone | User speaks Tamil; Wispr Flow types it into the box |
| 2 | Phone → Server | `{ text, mode: "speech", lang: "ta" }` |
| 3 | Server → Gemini | Prompt + text + date + accounts and categories |
| 4 | Gemini → Server | `{ action: "create", type: "expense", amount: 200, category: "food", account: "cash", date: "2026-11-24", note: "lunch" }` |
| 5 | Server | Validates ids, fills Tamil template for the confirm card |
| 6 | Phone | Shows card, speaks it in Tamil |
| 7 | Phone → Server | User confirms; entry saved; Cash balance drops by 200 |

Missing detail → `{ action: "ask", missing: ["account"] }` → template question → user answers by voice → request repeated with earlier turns.
Question → `{ action: "fetch", metric: "total_expense", period: "this_month", category: "food" }` → SQL sum → template answer spoken.

### Tool calling (preferred over one big JSON schema)

- `create_transaction(type, amount, account_id, to_account_id, category_id, tag_ids, person_id, note, date)`
- `fetch_report(metric, period, account_id, category_id, tag_id, person_id)`
- `ask_followup(missing_fields, options)`

### Gemini free tier (measured, October 2026 — Google no longer publishes these)

| Model | Per minute | Per day |
| --- | --- | --- |
| Gemini Flash (3.x) | 5 | 20 |
| Gemini Flash-Lite (3.5 / 3.1) | 15 | 500 |
| Gemma 4 | 30 | 14,400 |

- Limits are **per Google project**, not per key. Daily quota resets at midnight Pacific = **1:30 PM IST**.
- One spoken sentence ≈ one call (~2,000 input + ~100 output tokens). Follow-ups add one call each.
- Free tier ≈ 400 spoken actions a day ≈ 50 people speaking 8 times a day.
- Free-tier content may be used by Google to improve products, so demo with sample data.
- Paid Tier 1: $5 prepay. At Flash-Lite's $0.25 / $1.50 per 1M tokens, one request ≈ $0.00065, so $5 ≈ 7,700 requests.
- Plan: Flash-Lite main model; each developer uses their own project for testing; a separate untouched project for the demo; Gemma 4 on HTTP 429; if both fail, "AI is busy, please use the form".

### Local model option (considered, not chosen)

Ollama with a small model on the Oracle VM (2 OCPU, 12 GB, no GPU) would be private and free but slow (tens of seconds) and weaker at Tamil and strict JSON. Kept as a future "privacy mode".

### Text to speech options

| Option | Decision |
| --- | --- |
| Browser `speechSynthesis` with phone voices | **Chosen** — free, most Android phones have Tamil and Indian English voices |
| Self-hosted Indic Parler-TTS (Apache-2.0, Tamil + English) | Future — consistent branded voice, but needs a Python service and is slow on CPU |
| IndicF5 | Rejected — needs a reference audio clip, commercial use restricted, no English |

Build a number-to-words function per language so ₹1,50,000 is spoken as "one lakh fifty thousand rupees".

---

## 4. Full-product feature list and priorities

**Must** = needed for the full demo · **If time** = only if Musts are done · **Future** = roadmap.

### Login & profile
| Priority | Features |
| --- | --- |
| Must | Sign up (email, unique username, password); login with username or email + password; change app language; sign out |
| If time | Change username and password; Google login |
| Future | Forgot password via email reset |

### Books
| Priority | Features |
| --- | --- |
| Must | Default book at sign-up; create more books; switch active book; separate accounts, categories, tags, people and transactions per book |
| If time | Currency per book; invite by username or email with role (Owner / Editor / Viewer); accept or decline invites in app |
| Future | Remove member; change role |

### Settings (per book)
| Priority | Features |
| --- | --- |
| Must | Income and expense categories (unique name, Tamil & English defaults); tags; people (name, note, email, phone); accounts; credit card bill date, due date and auto-pay flag; negative balance for credit card and loan; default account per user; edit and delete for all; help button |
| If time | — |
| Future | Credit card auto-pay actually running |

### Transaction creation
| Priority | Features |
| --- | --- |
| Must | Income / expense / transfer switch; amount, account, category, tags, person, note, date; transfer with from, to, note and fee |
| If time | Repeat (daily, weekly, monthly, yearly); installments |
| Future | — |

### Transaction list
| Priority | Features |
| --- | --- |
| Must | Grouped by day; row shows category, note, account, tags, amount, who added it; income, expense and net totals for range; filters by date, type, account, category; tap to edit with Save, Cancel, Clone, Delete |
| If time | Filters by tag, person, user, amount range; text search |
| Future | — |

### Loans
| Priority | Features |
| --- | --- |
| Must | Lent and borrowed per person; no interest, simple, compound; repayments and close loan; fixed period with due date and overdue badge |
| If time | EMI schedule for fixed-period loans |
| Future | Due reminders |

### Home dashboard
| Priority | Features |
| --- | --- |
| Must | Period filter; income; spends; available amount; lent and borrowed with interest; net worth; quick-add buttons; recent entries |
| If time | Upcoming credit card bills |
| Future | — |

### Reports
| Priority | Features |
| --- | --- |
| Must | Income vs expense for period; category-wise pie chart with drill-down; trend bar chart |
| If time | Account-wise, tag-wise, person-wise, user-wise; budget bars per category and person |
| Future | Audit log viewer; export to PDF / Excel |

### AI
| Priority | Features |
| --- | --- |
| Must | One AI button (speak or type); add income, expense, transfer; ask totals, balances, who owes; follow-up for missing details; confirm card; Tamil, Hindi, English and mixed input; replies in app language; Flash-Lite with Gemma fallback, "use the form" if both fail |
| If time | Add loan or repayment by voice; ask about budgets |
| Future | Update or delete by voice; local AI privacy mode |

### Language
| Priority | Features |
| --- | --- |
| Must | Tamil, Hindi and English for all labels, inputs and AI; Indian number format; number-to-words for speech |
| Future | More Indian languages; branded voice |

### Logs & data
| Priority | Features |
| --- | --- |
| Must | Audit log for every create, update, delete (who, when, old and new values); usage log for AI and form entries; sample data for test users only |
| If time | Stats page for usage log |
| Future | Offline mode; UPI payments; statement import; spend alerts |

### Refinements agreed later

- Everything the system creates (default categories, accounts, books, templates) has native-language and English names; user-typed names stay as typed.
- Roles: **Owner** can do anything; **Editor** creates transactions and loans and edits or deletes only their own, and in Settings can only create; **Viewer** is read-only.
- Books are created and switched in a Books tab next to Profile in Settings.
- Tags and people are unique within a book.
- Account group and type are one field: a fixed dropdown (Cash, Bank, Debit card, UPI, Credit card, Loan, Investment, Other).
- Profile has language, change username, change password, sign out.
- Required fields: income/expense need amount, account, category, date (date and account prefilled); transfers need amount, from, to, date. Everything else optional.
- Transfer fee is saved as a separate "Bank charges" expense.
- "Loan" account type is for bank loans; the Loan module is for loans with people.
- Users table includes **age**, to report AI and form usage by age group.

### Loan module design

- Fields: direction (lent / borrowed), person, principal, start date, account the money left or entered.
- Interest: none, simple or compound; rate per month or per year; compound frequency monthly or yearly.
- Optional fixed period in months → due date → "Overdue" badge.
- Repayments: date, amount, account; each payment clears interest first, then principal.
- Shown: principal left, interest so far, total due today.
- Example: ₹50,000 lent at 2% a month for 6 months → simple ₹6,000 interest (₹56,000 due); compound monthly ₹6,308 (₹56,308 due).
- Accounting: loan principal moves balances but is never income or expense; only the interest part of a repayment counts.

---

## 5. Round 1 submissions (final versions)

### Activity 01 — Idea (50–500 words)

#### The problem

Managing household finances in India still relies on notebooks, spreadsheets, or apps that are not accessible to everyone. Elderly people and those with limited digital literacy struggle with typing, small text, and complex interfaces. Blind and visually impaired people cannot independently access handwritten records or visual dashboards. Homemakers and busy working individuals find manual tracking tedious, often missing entries or abandoning it altogether. This leads to inaccurate records and loss of financial independence.

#### Who has it, where and how often

Elderly people, visually impaired individuals, homemakers, and busy working people face this problem daily at home, during shopping, or on the go. They manage multiple cash and UPI transactions daily, salaries, bills and EMIs monthly, and personal loans over several months. Many rely on notebooks, memory, or others to track their finances.

#### The voice-first product

Voxpense is a household money notebook you talk to in Tamil or English, with more Indian languages to come.

1. Speak naturally: "Lunch, 200 rupees, paid in cash."
2. Voxpense understands the transaction—₹200 expense, Food category, Cash account, today's date.
3. If information is missing, it asks a short follow-up question, which users can answer by voice.
4. It displays and reads back what it understood. Nothing is saved until the user confirms.
5. Users can ask, "How much did we spend this month?" or "How much interest does Ravi owe us?" and receive spoken answers with details on screen.

Behind the voice is a complete financial notebook with Personal and Family books, cash/bank/card/UPI accounts, transfers, loans with simple or compound interest, daily records and reports. AI interprets speech, while all totals are calculated from actual records—not generated by AI. Every change is logged for accountability.

#### Why voice comes first

For an elderly or blind user, voice is not a shortcut; it is the only way in. They cannot comfortably read menus, type amounts or interpret charts, but they can say one sentence and listen to the answer. Every step, recording a transaction and getting answers back, works by speaking and listening, so they manage their own money without asking anyone. Large buttons and forms remain for family members who prefer tapping, but the app is designed to be used without reading the screen.

### Activity 02 — Prompt (80–800 words; this version is 793)

```text
Build "Voxpense", a voice-first household money notebook, as a working mobile-first web app.

YOUR USERS AND THEIR LANGUAGES
- Main users: elderly people, people not confident with phones, and blind or visually impaired people, many using Android TalkBack. Also homemakers and busy working people.
- They speak Tamil, Hindi, Indian English, or a mix in one sentence, with regional accents. They pause, repeat themselves and say numbers as words ("two fifty", "one and a half lakh").
- App language is Tamil, Hindi or English, chosen in Settings. Every label, question and spoken reply exists in all three; more Indian languages come later.

THE VOICE FLOW, STEP BY STEP
Wispr Flow types the user's speech into the focused text box; the app does no speech recognition itself.
1. User taps the large AI button in the centre of the bottom bar. It opens in speech mode, focuses the text box and says "Speak now." A toggle switches to typing.
2. User says "Lunch, 200 rupees, paid in cash." It is sent once the text stops changing for 2 seconds, or on Send.
3. The AI decides: add an entry, answer a question, or ask for a missing detail.
4. Missing detail: one question at a time, with options read aloud: "Which account? Cash, Canara Bank or HDFC card?" The answer is sent with the earlier turns.
5. Confirm: a large card appears and the app says "Expense, two hundred rupees, Food, from Cash, today. Shall I save?" "Yes" or Confirm saves and says "Saved."
6. After saving: "Say undo within 10 seconds to remove it."
7. Questions: "How much did we spend this month?" gets "You spent eighteen thousand four hundred rupees this month," with a chart on screen.
8. The panel stays open until the user says "close".

WHAT THE PRODUCT SAYS OR SHOWS BACK
- Every reply is shown as text and spoken with the browser's speechSynthesis (ta-IN, hi-IN or en-IN).
- Replies use fixed templates in each language, filled by the backend, never AI-written text.
- Amounts are spoken in Indian units ("one lakh fifty thousand rupees") and shown as ₹1,50,000.
- Every button and field has a TalkBack label and every result is spoken, so the app works without reading the screen. Large text, high contrast.

NOISE, ACCENTS, MIXED LANGUAGES AND MISHEARD INPUT
- No text within 10 seconds: "I didn't hear anything. Please try again."
- Unclear text: "Sorry, I didn't catch that. Please say it again." After two failures, offer the form.
- Mixed languages: accept Tamil or Hindi script, English, or a mix, including number words in any of them. Reply in the app language.
- Accents and spelling: match account and category names loosely; if unsure, read the options aloud and ask.
- Misheard numbers: the amount is always read back in words. If it is over 10 times the category's usual amount, ask again: "That's twenty thousand rupees. Is that right?"
- On the confirm card, "yes", "okay" or "save" (in any supported language) saves; "no" or "cancel" cancels; anything else, like "make it 250", updates the card and reads it again.
- AI unavailable: "I can't understand right now. Please use the form."

BUILD DETAILS
- Stack: React PWA with react-i18next; Python FastAPI (JWT, SQLAlchemy, Pydantic); PostgreSQL.
- AI: Gemini Flash-Lite, falling back to Gemma 4 on quota errors. Send today's date, the text, earlier turns, and the active book's accounts and categories with ids. Use function calling with three tools: create_transaction, fetch_report, ask_followup. The AI never calculates totals; the backend validates ids and runs all queries in SQL.
- Settings: Profile (language, change username and password, sign out); Books (create, switch); Categories (income and expense: add, edit, delete); Accounts (name, type, opening balance); Members (add users by username or email, with a role).
- Screens: Home, Transactions, Loans, Reports, Settings; a form for every entry.

TABLES (mandatory columns)
- users: id, email (unique), username (unique), password_hash, age, language, created_at. Age is used to report AI and form usage by age group.
- books: id, name, owner_id.
- book_members: book_id, user_id, role (OWNER, EDITOR, VIEWER).
- categories: id, book_id, name, kind (INCOME, EXPENSE); name unique per book.
- accounts: id, book_id, name, type (CASH, BANK, DEBIT_CARD, UPI, CREDIT_CARD, LOAN, INVESTMENT, OTHER), opening_balance, balance.
- transactions: id, book_id, type (INCOME, EXPENSE, TRANSFER), amount, date, account_id, to_account_id (transfers only), category_id (not for transfers), source (FORM, AI_SPEECH, AI_TEXT), created_by.
- loans: id, book_id, direction (LENT, BORROWED), person_name, principal, start_date, interest_type (NONE, SIMPLE, COMPOUND), rate_percent, rate_period (MONTH, YEAR).
- loan_repayments: id, loan_id, date, amount, account_id. Repayments clear interest first.
- ai_requests: id, user_id, created_at, mode (SPEECH, TEXT), language, action, outcome (CONFIRMED, EDITED, CANCELLED, FAILED), followup_count.
- audit_log: id, user_id, entity, entity_id, action (CREATE, UPDATE, DELETE), old_value, new_value, created_at.
```

### Activity 03 — Impact (50–500 words; this version is about 483)

#### Who benefits, and roughly how many

Our main users are elderly people and blind or visually impaired people. India had about 149 million people aged 60 and above in 2022, and the national eye survey counted 4.8 million blind people and 29.2 million with moderate or severe visual impairment in 2017. Alongside them are homemakers who run the house budget and busy working people with no time to keep a notebook. Starting in Tamil, Hindi and English, our first reach is households in Tamil Nadu and the Hindi-speaking states. Our first-year goal is 10,000 active households, mostly through sons and daughters who set it up for their parents.

#### What changes compared with today

- Recording: today it is a notebook line, an Excel row or nothing at all. With Voxpense it is one spoken sentence, read back before it is saved.
- Answers: today it means adding up pages or asking a family member. With Voxpense, "How much did I spend this month?" is answered aloud.
- Independence: a blind or elderly person can check their own balance without asking anyone.
- Loans: interest is worked out from memory today. With Voxpense, loans are dated and interest is calculated, so there are no disputes.
- Family: one shared book, where every change shows who made it.

#### How we'd know it worked

The app logs every entry and AI request, with the user's age, so we measure real use instead of guessing. We will run a four-week pilot with 30 households, at least 10 of them with an elderly or visually impaired main user. Our targets:

- At least 60% of entries and questions made by voice.
- At least 70% of users still adding entries in week four.
- At least 85% of AI entries confirmed without edits.
- Fewer follow-up questions per request in week four than in week one.
- Users aged 60 and above using voice at least as much as younger users.

#### The main risk

Difficult setup and transcription errors are the main risk.

Setup is the first hurdle. The elderly and visually impaired users who gain the most from voice input often struggle with it, since the app requires several detailed accessibility permissions, which can be hard to manage on older or shared devices. We address this with assisted family onboarding, where a son or daughter sets up the app once inside a shared family book, so the user never has to handle the technical steps.

Accuracy is the second hurdle. Speech recognition must cope with noisy surroundings, regional accents, mixed Tamil-English speech, and financial terminology, all without misreading numbers. Since trust in a financial app is lost quickly after a single wrong entry, we built in several safeguards. Every entry is read back by voice immediately, unusually large amounts are flagged, nothing is saved without explicit confirmation, and manual corrections are easy, backed by reliable ledger calculations.

### Self-scored estimate of Round 1 (out of 100)

| Section | Score | Main reason |
| --- | --- | --- |
| Idea | 21 / 25 | Strong "why voice" argument; problem is broad rather than one specific moment |
| Prompt | 41 / 50 | Excellent voice flow; gaps in noise handling and buildability |
| Impact | 21 / 25 | Real numbers and measurable targets; the 10,000 goal has no stated basis |
| **Total** | **83 / 100** | |

Possible improvements: open the Idea with one concrete moment and align languages (Idea says Tamil/English, prompt says Tamil/Hindi/English); add an explicit background-noise rule, one mixed-language example and tool fields/metrics to the prompt; explain how the 10,000-household goal would be reached and narrow the big numbers to a reachable figure.

---

## 6. Round 2 — Build a working voice-first prototype

### Requirements (from the brief)

- Deadline: **30 Nov, 11:59 PM**, one submission per team; keep everything public and working until **2 Dec**.
- **Code on GitHub:** public; `docker-compose.yml` that starts the app with one command on a port (e.g. `3000:3000`) showing the app, not a default page; starts **without any secret keys** (a feature needing a key may show "key not set"); `.env.example` with placeholders; app starts without `.env`; at least ~300 lines of own code.
- **YouTube demo:** public or unlisted, 3 minutes or less, showing the product working.
- **Pitch deck (PDF):** text is read, not images; covers problem and solution, users and how many, dependencies (voice tools, AI models, APIs) with cost or availability risks, and the launch plan; up to 30 pages and 10 MB.
- **Live link (optional):** small bonus if it works; self-hosted.
- If the automatic check fails after Submit, the submission returns to draft with an email so it can be fixed before the deadline.

### Key decisions

- **Theme:** Everyday access for all. **State:** Tamil Nadu. **Project name:** Voxpense.
- **Scope:** one core flow done well — the voice loop. No login, one default book.
- **SQLite** in a single FastAPI container that also serves the React build.
- **Works without an API key:** judges run the code on their own machine without your Gemini key, so a small rule-based parser (finds the amount, matches words like cash/bank/card and lunch/petrol in English and Tamil) handles simple sentences. With the key (on the live link), Gemini handles everything, including long and mixed-language sentences.

| Sentence | Without key (rule-based) | With key (Gemini) |
| --- | --- | --- |
| "Lunch 200 cash" | Works | Works |
| "Paid 1500 for petrol from my bank" | Works | Works |
| "Yesterday I gave my son two fifty for the bus, from the card" | Asks a follow-up or fails | Works |
| Mixed Tamil-English, long sentences | Limited | Works |

- **Wispr Flow inside the app:** not possible now — Wispr's developer API is by exclusive access and not taking new partners. Worth emailing the organisers to ask. Instead, add an **in-app mic** using the browser's Web Speech API (free, no install, Chrome on Android and desktop, Tamil/Hindi/English; less accurate than Wispr; needs HTTPS on the live link). Support both: mic for zero install, text box for Wispr Flow.
- **Live hosting: yes.** Render recommended for this deadline (Docker from GitHub, HTTPS included, ~1 hour; sleeps after 15 min idle → free keep-alive ping; data resets on restart → reload sample data at startup). Oracle only if the account is already active. Gemini key only in the host's environment settings, never in GitHub.

### Prototype scope

| Build (core flow) | Skip (roadmap slide) |
| --- | --- |
| AI panel: in-app mic, Wispr Flow or typing | Login and sign-up |
| Gemini parses the sentence; rule-based fallback without a key | Multiple books, members, roles |
| Follow-up question when amount, account or category is missing | Loans and interest |
| Confirm card read aloud; "yes" saves, "no" cancels, corrections update the card | Transfers, repeat entries |
| Undo within 10 seconds | Budgets, full reports |
| Voice questions: total spent this period, by category, account balance | Audit log |
| Tamil and English templates and spoken replies | Hindi (only if time: translations only) |
| Misheard-number check: amount read in words, extra confirm for unusual amounts | |
| Home: today/month totals, account balances, recent entries | |
| Manual add form as backup; large text and TalkBack labels | |
| Usage log of AI requests (mode, language, outcome) | |
| Seed data: Cash, Bank, Card accounts, bilingual categories, two weeks of entries | |
| Live hosting with HTTPS | |

### Who does what

| Person | Owns |
| --- | --- |
| Server friend | FastAPI app, SQLite tables, APIs, seed data, `docker-compose.yml`, `.env.example`, README, live hosting |
| Frontend friend | React screens (Home, AI panel, confirm card, list, add form), in-app mic, `speechSynthesis`, Tamil/English labels, TalkBack labels |
| Muthu | Gemini function calling, rule-based fallback, reply templates, 30 test sentences; demo script, video, pitch deck |

### 12-hour timeline (three people in parallel)

| Hours | Work |
| --- | --- |
| 0–1 | Agree on the API contract; create the repo; `docker compose up` shows a "hello" page on port 3000 from a fresh clone |
| 1–5 | Build in parallel: backend APIs, frontend screens, AI layer with test sentences |
| 5–6 | Connect everything; one full loop works: speak → confirm → save → spoken reply |
| 6–8 | Follow-ups, voice questions, error cases, Tamil replies, seed data, in-app mic; Muthu starts the deck |
| 8–9 | Fresh-clone test on another laptop with no `.env`; fix what breaks |
| 9–10 | Live hosting; record the demo video |
| 10–12 | Finish deck and README; submit by the afternoon of 30 Nov to leave time for a resubmit |

### API contract

- `GET /api/meta` — accounts and categories
- `POST /api/ai` with `{text, mode, lang, history}` → `{action: ask | confirm | answer | error, card, speakText}` (superseded: final request and response shapes are in sections 10.2 and 10.4)
- `POST /api/stt` with `{audio}` → `{text, detected_language}` (section 10.1; only when `WISPR_API_KEY` is set)
- `POST /api/transactions` — save a confirmed card
- `DELETE /api/transactions/{id}` — undo
- `GET /api/transactions?from&to`
- `GET /api/summary?period`

### Demo video (3 minutes)

1. **0:00–0:20** — the problem, through an elderly or blind user.
2. **0:20–1:50** — live: a Tamil sentence by voice, a follow-up question, the confirm card read aloud, "yes", spoken "Saved"; an English question with a spoken answer; a misheard amount being caught; TalkBack briefly.
3. **1:50–2:50** — how it works ("the AI understands, the code calculates"), works without a key, live link.
4. **2:50–3:00** — closing.

### Pitch deck outline (text-based, about 10 slides)

1. Problem and solution
2. Who it's for and how many (149 million aged 60+ in 2022; 4.8 million blind and 29.2 million with moderate or severe visual impairment in 2017; homemakers and busy people)
3. How the voice flow works
4. Dependencies and risks: Wispr Flow (Android 13+, accessibility permission); Gemini free tier (~15 requests a minute, 500 a day) with Gemma and rule-based fallbacks; phone voice availability; paid cost ~$0.00065 per request
5. Launch plan: 30-household pilot, elder-care groups and blind associations, families setting it up for parents
6. Roadmap: everything in the Skip column

### Submission checklist

- [ ] GitHub repo is public
- [ ] `docker-compose.yml` exposes `3000:3000` and shows the app
- [ ] App starts and shows Home with no `.env` and no keys; AI uses the rule-based parser or shows "key not set"
- [ ] `.env.example` lists `GEMINI_API_KEY=` with a placeholder
- [ ] At least ~300 lines of own code
- [ ] YouTube video public or unlisted, under 3 minutes
- [ ] Deck is a PDF under 10 MB with key points as text
- [ ] Live link opens over HTTPS and works; keep-alive ping set
- [ ] A friend cloned and ran it successfully

---

## 7. Open items

- ~~Wireframe and UI screens for the prototype~~ **Done.** We chose Voxpense's own calm, high-contrast look (not the WCA 2034 Design System) because Voxpense is its own product. See section 8.
- ~~Repo setup~~ **Done:** https://github.com/Muthu2627/Voxpense with the skeleton on `main` (section 9.1). Still to do: invite both friends, and the first `docker compose up --build` on a machine with Docker.
- Email Wispr organisers about Flow API access. Optional: the API is approval-only and a Pro plan does not include it; the app works through Flow typing into the text box (section 9.2).
- Update the prototype to the final category list (section 9.5). The server seed data already uses the 30 final categories.
- Full build spec still needs the voice-confirm, TalkBack and error-handling rules from the submission prompt, and FastAPI equivalents (SQLAlchemy events for audit log, pytest for tests). Section 8 lists the rules the prototype already follows.
- Test the prototype on a real Android phone: in-app mic, Tamil phone voice, TalkBack.
- ~~Write a Tamil number-to-words function for spoken amounts~~ **Done** in `backend/app/ai/templates.py` (section 11.4).
- ~~Add the account endpoints and transaction edit to the API contract~~ **Done** by the server team (`docs/API.md`).
- ~~Gemini function calling with the parser fallback~~ **Done** (section 11). Remaining work is listed in section 11.8.

---

## 8. Prototype UI and UX (built 28 Nov 2026)

### 8.1 What it is

`voxpense-prototype.html` is a single-file, clickable front-end prototype of the Round 2 scope. It runs entirely in the browser with sample data and needs no backend, no build step and no API key. A small rule-based parser stands in for the backend and Gemini, so the full voice loop can be tried today.

Use it as:
- the reference for the React screens (Frontend friend),
- the reference for reply templates, follow-up rules and the parser fallback (Muthu),
- the reference for what the APIs and tables must return (Server friend),
- a backup for demo-video shots if the real build is late.

The full HTML source is in **Appendix A** at the end of this file, and is also shared as a separate `.html` file.

### 8.2 How to open it

- **Quickest:** double-click `voxpense-prototype.html` and it opens in Chrome or Edge. Everything works except the in-app mic, which browsers often block on `file://` pages.
- **With the mic:** serve the folder and open it over localhost.

  ```powershell
  python -m http.server 3000
  ```

  Then open `http://localhost:3000/voxpense-prototype.html` in Chrome.
- **Guide button** (sidebar on desktop, top right on phone): plays each voice moment automatically and lists the UX rules for that moment.
- **Settings › Reset sample data** puts the sample book back. Changes are saved only in that browser (localStorage).
- To see the phone layout on a laptop, press F12 in Chrome and turn on the device toolbar.

### 8.3 Layout: one responsive page

| | Phone (under 900 px wide) | Desktop (900 px and wider) |
| --- | --- | --- |
| Navigation | Top title bar + bottom tab bar: Home, Entries, **Speak** (big centre button), Add, Settings | Left sidebar: Speak button on top, then Home, Entries, Add entry, Accounts, Settings |
| Home | Single column: "Tap and speak" button, period switch, totals, category table, account table, balances, recent entries | Period switch across the top; totals and category table on the left; account table, balances and recent entries on the right |
| Entries filters | Period full width, then account and category side by side; custom From / To below | Period, account and category in one row; custom From / To below |
| Voice panel | Full-screen sheet from the bottom | Drawer from the right (480 px), page dimmed behind it |
| Forms | Fields stacked | Fields paired in two columns |

Also: large text (18 px base), 48–60 px touch targets, light and dark themes, Tamil and Latin fonts (Baloo Thambi 2 for headings and amounts, Noto Sans and Noto Sans Tamil for text), and a visible focus ring.

### 8.4 Screens

| Screen | What it shows and does |
| --- | --- |
| **Home** | Period switch (Today / This week / This month). Shows amount spent (big), income and what is left; **Spending by category** and **Spending by account** tables with amount, share of total (%) with a small bar, and a total row; account balances (credit card shown as money due); the 8 most recent entries. Every amount has a spoken TalkBack label. |
| **Entries** | Filter bar with three dropdowns: **Period** (This week, Previous week, This month, Previous month, All, Custom dates with From and To), **Account** (all or one) and **Category** (all or one, grouped into expense and income); plus an All / Expense / Income switch. The date range in use is shown above the income, spent and left-over totals. "Clear filters" appears when an account or category is chosen. Entries are grouped by day with a daily spend total; each row shows category, note, account and how it was added (voice, typed, form). Tap a row to edit or delete it (delete needs a second tap). |
| **Add entry** | Expense / Income switch, amount, **Account dropdown** (starts on the default account), **Category dropdown** (only categories of the chosen type), date (today), note (optional). The error message names the missing field. |
| **Accounts** | Every account with type, balance and a "Default" tag. Tap to edit; "Add account" button. |
| **Add / edit account** | Name (unique in the book), type (Cash, Bank, Debit card, UPI, Credit card, Loan, Investment, Other), starting balance, "use as default account". Credit cards and loans ask for the **amount owed** as a plain number and store it as negative. Credit cards also have bill date, due date and auto-pay. When editing, the form shows today's balance after all entries. |
| **Settings** | App language (Tamil / English; Hindi shown as coming soon), read replies aloud, speaking speed, which phone voice is used (with install help if Tamil is missing), accounts summary, reset sample data, and the voice usage log (mode, language, action, outcome, follow-ups). |
| **Voice panel** | Conversation, mic button, text box for Wispr Flow, Speak/Type switch, state line (Ready / Listening / Understanding / Speaking), "Try saying" sample sentences, and a small "Gemini key not set" label in the header. |

### 8.5 Voice loop rules the prototype follows

1. Opening the panel focuses the text box (so Wispr Flow types into it) and says "Speak now."
2. In Speak mode, the text is sent when it stops changing for 2 seconds (a progress bar shows this) or on Send. Type mode sends only on Send or Enter.
3. No text within 10 seconds of opening: "I didn't hear anything. Please try again."
4. Missing details are asked one at a time (amount, then account, then category), with options read aloud and shown as big buttons. The answer is merged with the earlier turn.
5. Confirm card: amount shown as ₹ and in words, read aloud. "Yes / okay / save / சரி" saves; "no / cancel / வேண்டாம்" cancels; anything else ("make it 250", "change to bank") updates the card, and the old card is marked Changed.
6. Amount more than 10 times the category's usual (median) amount: extra check, "That's twenty thousand rupees. Is that right?", plus a warning on the card.
7. After saving: "Saved. Say undo within 10 seconds to remove it." Undo works by voice ("undo", "அழி") or button.
8. Questions ("How much did we spend this month?", "How much did I spend last week?", "What is my cash balance?") are answered aloud with a small chart. Periods understood: today, yesterday, this week, last week, this month, last month. Totals are always counted by code from the entries.
9. First unclear sentence: "Sorry, I didn't catch that." Second: offers the form, logged as FAILED.
10. "Close" or "மூடு" closes the panel.
11. Replies come from fixed English and Tamil templates in the app language, whatever language was spoken.
12. Every request is logged: mode (SPEECH/TEXT), language (en/ta/mixed), action, outcome (CONFIRMED, EDITED, CANCELLED, FAILED, ANSWERED, UNDONE), follow-up count.

Sentences the parser handles without a key: "Lunch 200 rupees, paid in cash", "Petrol 500 on the card", "Got pension 25000 in Canara bank", "Yesterday I gave two fifty for the bus from cash", "காய்கறி 150 ரூபாய், கையில கொடுத்தேன்", "மருந்து இருநூற்று ஐம்பது ரூபாய் கார்டு", "இந்த மாதம் எவ்வளவு செலவு?". New account names work right away ("Paid 300 from SBI for medicine" after adding "SBI Savings").

### 8.6 Decisions made while building the prototype

- **Look:** Voxpense's own calm, high-contrast style, not the WCA 2034 Design System.
- **Language switch** lives only in Settings, not in the title bar.
- **Account and category** are dropdowns in the entry form.
- **"Understanding engine" card removed from Settings.** It only explained the missing Gemini key, which matters to judges and developers, not to elderly users. A small "Gemini key not set" label stays in the voice panel header, as the brief allows "key not set" for features that need a key. Hide it when the key is set (live link).
- **Account delete** is blocked while entries use the account, and the last account cannot be deleted.
- **Credit card and loan** balances are entered as amount owed and shown as "due".
- **Silence message** only after the panel opens, not after every reply (it nagged otherwise).
- **Tamil spoken amounts** use numerals ("150 ரூபாய்") read by the phone's Tamil voice until a Tamil number-to-words function exists.

### 8.7 From prototype to the real build

| Prototype part (in the HTML) | Real build | Owner |
| --- | --- | --- |
| `understand()`: returns the same shape as Gemini tool calls (`create_transaction`, `fetch_report`) | `POST /api/ai` with Gemini function calling; this parser becomes the no-key fallback | Muthu |
| `T` object: English and Tamil strings and reply templates | Backend reply templates + react-i18next label files | Muthu + Frontend friend |
| `range()`, `total()`, `balance()`, `usual()`, Home spend tables | SQL queries in FastAPI: `/api/summary?period` returning spent, income, and spend grouped by category and by account (Home); `/api/transactions?from&to&account_id&category_id&type` (Entries filters); balances; median for the unusual-amount check | Server friend |
| localStorage data and `seedTxns()` / `seedAccounts()` | SQLite tables + seed data loaded at startup | Server friend |
| Screens, voice panel, Web Speech API mic, `speechSynthesis` | React (Vite) components | Frontend friend |
| Usage log in Settings | `ai_requests` table | Server friend |

**API contract additions the prototype needs** (not in section 6 yet):
- `POST /api/accounts`, `PUT /api/accounts/{id}`, `DELETE /api/accounts/{id}`. Delete returns 409 with the entry count when entries still use the account.
- `PUT /api/transactions/{id}` for editing from the Entries list.
- `GET /api/ai-requests` for the usage log.

**Table additions:** `accounts.bill_day`, `accounts.due_day`, `accounts.autopay` (credit cards), and the user's default account (`users.default_account_id` or `accounts.is_default`).

### 8.8 Not yet tested

- On a real Android phone: the in-app mic, the Tamil phone voice and TalkBack.
- The parser only covers simple sentences; long and mixed sentences need Gemini.

---

## 9. Decisions after the prototype (28 Nov 2026)

### 9.1 Repository

- **One repo for web and server.** The brief needs one `docker-compose.yml` that starts everything with one command, so frontend and backend live together.
- **GitHub:** https://github.com/Muthu2627/Voxpense (public, as the brief requires).
- **Skeleton pushed to `main`** (commit `31da5a9`, "Add project skeleton: FastAPI + React (Vite) in one Docker image"):

| Path | What it is |
| --- | --- |
| `docker-compose.yml` | One service, port `3000:3000`, passes `GEMINI_API_KEY: ${GEMINI_API_KEY:-}` |
| `Dockerfile` | Stage 1 `node:20-alpine` builds the React app; stage 2 `python:3.12-slim` runs `uvicorn app.main:app` on port 3000 and serves the build from `static/` |
| `.env.example` | `GEMINI_API_KEY=` (empty). The app starts without `.env` |
| `backend/app/main.py` | FastAPI: `GET /api/health` returns `{status, ai_engine: "gemini" or "parser", gemini_key_set}`; every other path serves the React app (deep links work, unknown `/api/...` gives 404, path traversal blocked) |
| `backend/app/config.py` | Reads `GEMINI_API_KEY` from the environment |
| `backend/requirements.txt` | `fastapi==0.115.5`, `uvicorn[standard]==0.32.1` (add sqlalchemy, google-genai, pytest as needed) |
| `frontend/` | React 18.3.1 + Vite 5.4.10; starter page calls `/api/health` and shows the engine; Vite dev server on 5173 forwards `/api` to 8000 |
| `docs/` | `voxpense-prototype.html` (target UI) and this planning file |
| `.gitignore`, `.gitattributes`, `.dockerignore` | GitHub's Python ignore list plus Node, real `.env` files and databases; LF line endings for Dockerfile, YAML and shell files |
| `README.md` | Run with Docker, run without Docker, layout, team areas, branch workflow |

- **Tested:** the backend with FastAPI's test client (no key, with key, React files, deep links, 404s, path traversal). **Not yet tested:** `docker compose up --build`, because the laptop used has no Docker or Node.
- **Repo-only Git settings on Muthu's laptop:** commits use the GitHub private address `93392581+Muthu2627@users.noreply.github.com`, so the work email is not public. The remote is `https://Muthu2627@github.com/Muthu2627/Voxpense.git` with `credential.https://github.com.useHttpPath true`, because a different (work) GitHub account was saved on the laptop and the first push was refused with 403.
- **How the team works:** `git pull` on `main`, make a branch (`git switch -c your-feature`), push it, open a pull request, someone else reviews and merges.
- **Still to do:** invite both friends (repo › Settings › Collaborators › Add people › Write), and have someone with Docker run `docker compose up --build` and check http://localhost:3000.

### 9.2 Wispr Flow

- **A Pro subscription covers the Flow app, not the developer API.** Wispr's API is approval-only. Their own quickstart says they are not offering the API or taking new partners; a third-party guide from August 2026 says access is approval-based through `platform.wisprflow.ai`; a GitHub project was still blocked on approval in October 2026.
- **No API needed.** Flow runs on the phone or laptop and types into whichever text box has focus, including the voice panel's text box. Muthu (Pro user) uses Flow in the demo video. The in-app mic (browser Web Speech API) stays as the zero-install option.
- Emailing the organisers about API access is optional; do not plan around it.
- **Update (section 10.1):** the in-app mic can use Wispr's REST API when `WISPR_API_KEY` is set, through a server proxy; without it, the mic uses Web Speech and Flow typing works as before.

### 9.3 AI key, Docker and fallbacks

- **Key in `.env`:** `GEMINI_API_KEY=your-key` in a `.env` file next to `docker-compose.yml` (never committed; `.env` is in `.gitignore`). Docker Compose reads it automatically and passes it to the server.
- **No `.env`** (a judge's fresh clone): `${GEMINI_API_KEY:-}` makes it empty instead of failing, the app starts, and the AI uses the simple parser and shows "key not set". This meets the brief.
- **Live link:** put the key in the host's environment settings (for example Render's dashboard), never in GitHub. If a key leaks, delete it in Google AI Studio and make a new one.
- **The parser cannot cover every language and accent.** Accents are mainly the speech-to-text step's job (Wispr Flow or the browser mic); the server only receives text. Varied wording and mixed Tamil-English sentences need Gemini.
- **Order:** Gemini Flash-Lite first → Gemma when Gemini is over its limit (HTTP 429) → the parser only when there is no key or both models fail. Free-tier content may be used by Google, so demo with sample data.

### 9.4 Theme and colours

- **Light (white) is the default, and dark mode follows the phone's own setting.** The prototype already does this.
- **Why light:** readable outdoors and on dim budget phones; near-black on white is the highest contrast for cataracts and low vision; it feels like the paper notebook it replaces.
- **Why ink blue for buttons:** people read blue as "tap here"; green and red stay reserved for income and spending; blue is safe for red-green colour blindness; banking and payment apps use blue, so it feels trustworthy; the dark ink shade passes contrast with white text. Turmeric yellow is used only for the "listening" state.
- **Later (not needed for Round 2):** a Settings › Theme option with Auto / Light / Dark, for users who don't know how to change the phone's dark mode, or a family member setting it up for them.

### 9.5 Default categories (final)

22 expense and 8 income categories. Names are unique within a book, so the catch-alls are "Other expenses" and "Other income", not two categories both called "Other". Seed format:

```js
const categories = [
  { id: 1, name: "Food & dining", kind: "expense" },
  { id: 2, name: "Groceries", kind: "expense" },
  { id: 3, name: "Vegetables & fruits", kind: "expense" },
  { id: 4, name: "Milk & dairy", kind: "expense" },
  { id: 5, name: "House rent", kind: "expense" },
  { id: 6, name: "Bills & utilities", kind: "expense" },
  { id: 7, name: "Travel", kind: "expense" },
  { id: 8, name: "Fuel", kind: "expense" },
  { id: 9, name: "Medical", kind: "expense" },
  { id: 10, name: "Education", kind: "expense" },
  { id: 11, name: "Shopping", kind: "expense" },
  { id: 12, name: "Clothes", kind: "expense" },
  { id: 13, name: "Household items", kind: "expense" },
  { id: 14, name: "Personal care", kind: "expense" },
  { id: 15, name: "Gift & donation", kind: "expense" },
  { id: 16, name: "EMI & loan payments", kind: "expense" },
  { id: 17, name: "Insurance", kind: "expense" },
  { id: 18, name: "Taxes", kind: "expense" },
  { id: 19, name: "Entertainment", kind: "expense" },
  { id: 20, name: "Repairs & maintenance", kind: "expense" },
  { id: 21, name: "Bank charges", kind: "expense" },
  { id: 22, name: "Other expenses", kind: "expense" },
  { id: 23, name: "Salary", kind: "income" },
  { id: 24, name: "Pension", kind: "income" },
  { id: 25, name: "Interest", kind: "income" },
  { id: 26, name: "Government benefit", kind: "income" },
  { id: 27, name: "Gift received", kind: "income" },
  { id: 28, name: "Refund & cashback", kind: "income" },
  { id: 29, name: "Sold items", kind: "income" },
  { id: 30, name: "Other income", kind: "income" },
];
```

Suggested Tamil names and words people say (system-created items need native-language and English names; Hindi to follow):

| id | English | Tamil | Words people say |
| --- | --- | --- | --- |
| 1 | Food & dining | உணவு | lunch, tea, hotel, snacks, சாப்பாடு, டீ |
| 2 | Groceries | மளிகை | rice, oil, dal, provisions, அரிசி |
| 3 | Vegetables & fruits | காய்கறி & பழங்கள் | tomato, onion, banana |
| 4 | Milk & dairy | பால் | milk, curd, ghee, தயிர் |
| 5 | House rent | வீட்டு வாடகை | rent, வாடகை |
| 6 | Bills & utilities | பில் & கட்டணங்கள் | EB bill, current bill, water, gas cylinder, recharge, Wi-Fi |
| 7 | Travel | பயணம் | bus, auto, train, ticket |
| 8 | Fuel | பெட்ரோல் | petrol, diesel |
| 9 | Medical | மருத்துவம் | tablets, doctor, hospital, மருந்து |
| 10 | Education | கல்வி | school fees, tuition, books |
| 11 | Shopping | ஷாப்பிங் | general purchases |
| 12 | Clothes | உடைகள் | saree, shirt, uniform, துணி |
| 13 | Household items | வீட்டுப் பொருட்கள் | soap, bucket, utensils |
| 14 | Personal care | அழகு & பராமரிப்பு | salon, haircut |
| 15 | Gift & donation | அன்பளிப்பு & நன்கொடை | wedding moi (மொய்), gift, temple donation |
| 16 | EMI & loan payments | EMI & கடன் தவணை | EMI, loan due |
| 17 | Insurance | காப்பீடு | LIC, health insurance |
| 18 | Taxes | வரிகள் | property tax, income tax |
| 19 | Entertainment | பொழுதுபோக்கு | movie, outing, OTT |
| 20 | Repairs & maintenance | பழுது & பராமரிப்பு | plumber, electrician, bike service |
| 21 | Bank charges | வங்கிக் கட்டணம் | bank fee, transfer charge (transfer fees are saved here) |
| 22 | Other expenses | மற்ற செலவுகள் | anything else |
| 23 | Salary | சம்பளம் | salary |
| 24 | Pension | ஓய்வூதியம் | pension, பென்ஷன் |
| 25 | Interest | வட்டி | FD interest, savings interest |
| 26 | Government benefit | அரசு உதவித்தொகை | Magalir Urimai Thogai, old-age pension, PM-Kisan |
| 27 | Gift received | பெற்ற அன்பளிப்பு | gift money, moi received |
| 28 | Refund & cashback | பணத்திருப்பம் & கேஷ்பேக் | refund, cashback |
| 29 | Sold items | பொருள் விற்பனை | sold old phone, scrap, gold |
| 30 | Other income | மற்ற வருமானம் | anything else |

- **Left out on purpose:** separate Electricity, Water, Cooking gas and Mobile & internet (all inside Bills & utilities); House help; Temple & festivals; income Rent received, Business income, Money from family and Agriculture.
- **Not categories:** transfers between your own accounts and loan principal. Only loan interest counts as income or expense.
- **The prototype still uses its older list** (9 expense, 3 income). Update its `CATS` array and parser keywords to this list.

### 9.6 Next steps

1. Invite both friends to the repo with Write access.
2. Run `docker compose up --build` on a machine with Docker; confirm the page on port 3000 shows "Simple parser (Gemini key not set)".
3. Agree the API contract (section 6 plus additions in 8.7), then build in parallel: backend tables and APIs with the categories above as seed data; React screens from `docs/voxpense-prototype.html`; Gemini function calling with the parser fallback.
4. Update the prototype to the final category list.
5. Live hosting on Render with the key in its environment settings; record the demo with Wispr Flow.

---

## 10. AI voice loop: the five stages (planned 28 Nov 2026)

> The plan. What was actually built, and where it differs, is in section 11.

| # | Stage | Runs on | Needed for | Main tech |
| --- | --- | --- | --- | --- |
| 1 | Speech to text | Browser, plus a server proxy for Wispr | Voice users only | Wispr Flow API if `WISPR_API_KEY` is set; otherwise the browser's Web Speech API; the Flow app typing into the text box always works |
| 2 | Text to server to AI | Browser → FastAPI → Gemini | Everyone | `POST /api/ai`; Gemini Flash-Lite → Gemma → parser |
| 3 | Process the action, build the reply | FastAPI | Everyone | Pydantic checks, SQL, reply templates |
| 4 | Response to client | FastAPI → Browser | Everyone | One JSON envelope with `reply.text` (to show) and `reply.speak` (to say) |
| 5 | Text to speech | Browser | Voice users, or "Read replies aloud" on | `speechSynthesis` with ta-IN / en-IN voices |

Typing users skip stages 1 and 5. Stages 2 to 4 are the same code for typed text, Web Speech text, Flow-typed text and Wispr API text.

```mermaid
sequenceDiagram
  actor U as User
  participant B as Browser (React)
  participant S as FastAPI
  participant W as Wispr API
  participant G as Gemini / Gemma
  U->>B: taps Speak and talks
  B->>S: POST /api/stt {audio}
  S->>W: POST /dash/api (server key)
  W-->>S: {text, detected_language}
  S-->>B: {text}
  B->>S: POST /api/ai {text, state, reply_lang}
  S->>G: prompt + accounts + categories + tools
  G-->>S: exactly one tool call
  S->>S: validate, decide, SQL, fill template
  S-->>B: {action, reply {text, speak}, card, state}
  B->>U: chat bubble + spoken reply
```

### 10.1 Stage 1: Speech to text

**What the Wispr docs say (read 28 Nov 2026).** The link `rest_api_transaction` returns 404; the content is now at `rest_api_transcribe`, `client_api_transcribe` and `rest_api_quickstart` on api-docs.wisprflow.ai.

| Item | Detail |
| --- | --- |
| Endpoint (server key) | `POST https://platform-api.wisprflow.ai/api/v1/dash/api`, header `Authorization: Bearer fl-...`. The docs say to keep this key on the backend. |
| Endpoint (browser) | `POST .../dash/client_api` with a short-lived JWT from `POST .../dash/generate_access_token` (body `client_id`, `duration_secs`; returns `access_token`, `expires_in`) |
| Warm-up | `GET .../dash/warmup_dash` → `{"status": "warmed"}`. Call when the mic opens; it lasts about 60 s |
| Body | `audio`: **base64 of a 16 kHz, mono, 16-bit PCM WAV**, max 25 MB or 6 minutes. `language`: array of ISO 639-1 codes; one code forces that language, empty means autodetect. `context`: `app {name, type}`, `dictionary_context` (words to spell right), `textbox_contents`, `conversation`. The v2 spec lists `audio`, `language` and `context` as required, so always send all three. |
| Response | `{"id", "text", "detected_language", "total_time" (ms), "generated_tokens"}` |
| Errors | 400 no audio, 401 bad or expired key/token, 413 over 25 MB, 500 inference error (retry is fine) |
| Languages | "100+ languages"; **Tamil is not named anywhere in the docs** — must be tested |
| Price, limits | Billed by tokens per contract; no rate limits or free credits published |
| Access | Still approval-only: "Flow API is only available by exclusive access" (quickstart). Contact in the docs: enterprise@wisprflow.ai |

**Decision: three ways in, chosen automatically, so the app never depends on getting API access.**

1. `WISPR_API_KEY` set on the server → the in-app mic records audio and Wispr's API turns it into text.
2. No key → the in-app mic uses the browser's Web Speech API (as the prototype does). Chrome and Edge only; needs HTTPS or localhost.
3. Always → the text box takes text from the Wispr Flow app (Muthu's Pro plan) or the keyboard.

`GET /api/health` adds `stt_engine: "wispr_api" | "browser"`; the panel picks the mic path from it at startup. If `/api/stt` fails, the panel says "Sorry, I didn't catch that" and uses Web Speech for the next try.

**Why the server proxies Wispr instead of the browser calling it directly:** the key never reaches the browser, there is one less token flow to build, and the extra hop costs about 100 ms. Later, switch to `generate_access_token` + `client_api` to save that hop.

**Recording steps in the browser (Wispr path)**

1. Tap Speak → `getUserMedia({audio: {channelCount: 1, echoCancellation: true, noiseSuppression: true}})`; fire-and-forget `GET /api/stt/warmup`.
2. `MediaRecorder` starts; state line shows "Listening" in turmeric yellow; an `AnalyserNode` drives a level meter.
3. Stop when: the user taps again, **1.5 s of silence after speech** (`AnalyserNode` level below a threshold), or 30 s. No speech in 10 s → "I didn't hear anything. Please try again."
4. Convert the recording (Chrome gives webm/opus) to a 16 kHz mono 16-bit WAV, then base64 (code below). 10 s of speech ≈ 320 KB WAV ≈ 430 KB base64.
5. `POST /api/stt {audio}` → `{text, detected_language, provider, stt_ms}`.
6. The text goes into the text box so the user sees it, then follows the existing rule: sent after 2 s unless the user starts editing (section 8.5 rule 2). Same path as Flow typing.

```js
// frontend/src/voice/recordWav.js
export async function startRecording() {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
  });
  const rec = new MediaRecorder(stream);
  const chunks = [];
  rec.ondataavailable = (e) => chunks.push(e.data);
  rec.start();
  return {
    stream, // feed to an AnalyserNode for the level meter and silence stop
    stop: () => new Promise((resolve) => {
      rec.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        resolve(await toWav16kBase64(new Blob(chunks, { type: rec.mimeType })));
      };
      rec.stop();
    }),
  };
}

async function toWav16kBase64(blob) {
  const ctx = new AudioContext();
  const decoded = await ctx.decodeAudioData(await blob.arrayBuffer());
  ctx.close();
  // 1 channel at 16 kHz: the offline context resamples and mixes down to mono
  const off = new OfflineAudioContext(1, Math.ceil(decoded.duration * 16000), 16000);
  const src = off.createBufferSource();
  src.buffer = decoded; src.connect(off.destination); src.start();
  const pcm = (await off.startRendering()).getChannelData(0);

  const buf = new ArrayBuffer(44 + pcm.length * 2);
  const v = new DataView(buf);
  const str = (o, s) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
  str(0, "RIFF"); v.setUint32(4, 36 + pcm.length * 2, true); str(8, "WAVE");
  str(12, "fmt "); v.setUint32(16, 16, true); v.setUint16(20, 1, true);   // PCM
  v.setUint16(22, 1, true); v.setUint32(24, 16000, true);                 // mono, 16 kHz
  v.setUint32(28, 32000, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  str(36, "data"); v.setUint32(40, pcm.length * 2, true);
  pcm.forEach((s, i) => v.setInt16(44 + i * 2, Math.max(-1, Math.min(1, s)) * 0x7fff, true));

  let bin = ""; const bytes = new Uint8Array(buf);
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(bin);
}
```

```python
# backend/app/stt.py  (sketch; WISPR_API_KEY read in config.py like GEMINI_API_KEY)
import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from .config import WISPR_API_KEY

router = APIRouter()
WISPR = "https://platform-api.wisprflow.ai/api/v1/dash"
client = httpx.AsyncClient(timeout=15)          # one shared client keeps the connection warm
auth = lambda: {"Authorization": f"Bearer {WISPR_API_KEY}"}

class SttIn(BaseModel):
    audio: str = Field(max_length=2_000_000)    # about 45 s of 16 kHz mono, base64

@router.get("/api/stt/warmup")
async def warmup():
    if WISPR_API_KEY:
        try: await client.get(f"{WISPR}/warmup_dash", headers=auth())
        except httpx.HTTPError: pass
    return {"ok": True}

@router.post("/api/stt")
async def stt(body: SttIn):
    if not WISPR_API_KEY:
        raise HTTPException(503, "wispr_key_not_set")      # panel falls back to Web Speech
    r = await client.post(f"{WISPR}/api", headers=auth(), json={
        "audio": body.audio,
        "language": [],                                   # autodetect: users mix Tamil and English
        "context": {"app": {"name": "Voxpense", "type": "other"},
                    "dictionary_context": dictionary_words()},  # account + category names, ரூபாய், EB bill...
    })
    if r.status_code != 200:
        raise HTTPException(502, f"wispr_{r.status_code}")
    d = r.json()
    return {"text": d["text"].strip(), "detected_language": d.get("detected_language"),
            "provider": "wispr_api", "stt_ms": d.get("total_time")}
```

- `dictionary_context`: the book's account names ("Canara Bank", "HDFC card"), category names in both languages and words like "EB bill", "ரூபாய்", "UPI", so Wispr spells them the way the parser and Gemini expect.
- **Language to test first:** send `[]` (autodetect) because people mix Tamil and English. If Tamil comes back wrong, try `["ta"]` when the app language is Tamil. Check whether Tamil comes back in Tamil script or in Latin letters ("saapadu"); stage 2 must accept both.
- **Web Speech fallback:** `SpeechRecognition` with `lang` "ta-IN" or "en-IN", `interimResults: true` (text appears live in the box), `continuous: false`. Firefox has none → hide the mic, keep the text box.

### 10.2 Stage 2: Text to server to AI

**Request:** `POST /api/ai` (replaces the shape in section 6's API contract)

```json
{
  "text": "lunch 200 cash",
  "choice": null,
  "input": { "mode": "speech", "stt": "wispr_api", "detected_language": "en" },
  "reply_lang": "ta",
  "state": null
}
```

- `choice`: set instead of `text` when the user taps a button: `{"type": "pick", "field": "account_id", "value": 2}`, `{"type": "confirm"}`, `{"type": "cancel"}`, `{"type": "undo"}`. Button taps never go to the AI.
- `state`: copied unchanged from the previous response; `null` starts a new conversation. It holds the draft entry, what is being asked, retry and follow-up counts, the last saved id, and the last two user sentences. The server keeps nothing between calls, so it survives Render restarts and works across tabs; it re-checks every id anyway.
- `stt` is one of `wispr_api`, `web_speech`, `flow_app`, `keyboard` (logged, for the usage report).

**Server order inside `/api/ai`**

1. Clean the text: trim, Unicode NFC, collapse spaces, cut at 300 characters. Empty → `retry` "I didn't hear anything."
2. **Quick rules, no AI** (saves quota and about a second): while waiting for a confirm, "yes / ok / save / சரி / ஆமா / sari" → confirm and "no / cancel / வேண்டாம்" → cancel; "undo / அழி" and "close / மூடு" anywhere; while asking for a field, an exact option name ("cash", "கையில") fills it.
3. Otherwise ask the understanding engine: **Gemini Flash-Lite → Gemma (on HTTP 429, 5xx or a 6 s timeout) → parser** (no key, or both failed). All three return the same Pydantic `ToolCall`, so stage 3 does not care which one answered.

**System instruction sent to Gemini** (the lists are filled from the database per request):

```text
You turn one sentence from an Indian household money app into exactly one tool call.
Users speak Tamil, English or both, in Tamil script or Latin letters, and say numbers
as words ("two fifty" = 250, "ஒன்றரை லட்சம்" = 150000).
Today is 2026-11-28 (Asia/Kolkata). Turn "yesterday" or "last Friday" into YYYY-MM-DD.
Use only ids from the lists below. If unsure, leave the field null; never guess an id.
Never calculate totals and never write reply text.
If a draft exists and the user changes it ("make it 250", "bank-la"), call
create_transaction with only the changed fields.
Accounts: [{"id":1,"name":"Cash","type":"CASH"},{"id":2,"name":"Canara Bank","type":"BANK"}, ...]
Categories: [{"id":1,"name":"Food & dining","ta":"உணவு","kind":"expense","words":"lunch, tea, hotel, சாப்பாடு"}, ...]
Draft: {"type":"expense","amount":200,"account_id":null,"category_id":1,"date":"2026-11-28"}
```

The user's sentence goes as the user message.

| Tool | Arguments | When |
| --- | --- | --- |
| `create_transaction` | `type` (expense, income), `amount`, `account_id`, `category_id`, `date`, `note` — all nullable | A new entry, or a change to the draft |
| `fetch_report` | `metric` (spent, income, balance, left), `period` (today, yesterday, this_week, last_week, this_month, last_month, custom), `from`, `to`, `account_id`, `category_id` | A question |
| `control` | `intent` (confirm, cancel, undo, close) | Yes / no / undo said in words the quick rules missed ("seri, podu") |
| `not_understood` | `reason` | Noise, off-topic, too vague |

Settings: temperature 0, function calling mode ANY (exactly one call), about 200 output tokens, 6 s timeout. **`ask_followup` is dropped:** the server decides what is missing from the null fields, which is predictable, costs no extra call and works the same with the parser. Transfers and loans stay out of the tools for Round 2 (section 6 scope).

- **Gemma:** check on day one whether its API accepts tool definitions. If not, send the same prompt asking for `{"tool": "...", "args": {...}}` as plain JSON and parse it into the same `ToolCall`.
- **Parser:** port the prototype's `understand()` to Python with the 30 final categories and their Tamil words (section 9.5); it returns the same `ToolCall`.

### 10.3 Stage 3: Process the action and build the reply

**Checks after the engine answers** (bad values become null, which leads to a question, never an error):
- `account_id` and `category_id` must exist in the book; the category's kind must match the type; if `type` is null, take it from the category.
- `amount` above 0 and up to ₹1 crore, rounded to paise.
- `date` not in the future and not more than a year back; null means today.

| Engine result | Server does | `action` sent |
| --- | --- | --- |
| `create_transaction` | Merge into `state.draft`. Required: amount, account, category (date defaults to today). Ask the first missing one, in that order | `ask` |
| … all required present | Unusual check: more than 10 × the category's median → `warning: true` and "That's twenty thousand rupees. Is that right?" | `confirm` |
| `control: confirm` with a full draft | Insert the entry (source `AI_SPEECH` or `AI_TEXT`), update the balance, audit row, `undo_until` = now + 10 s | `saved` |
| `control: cancel` | Clear the draft | `cancelled` |
| `control: undo` within 10 s of a save | Delete that entry | `undone` |
| `control: close` | — | `closed` |
| `fetch_report` | SQL sum or group-by for the period | `answer` |
| `not_understood`, first time | `retries + 1` | `retry` |
| `not_understood` twice, or every engine failed | Offer the form | `error` |

**Replies come only from templates** (section 3 rule), in `reply_lang`, never from the AI. Each template gives two strings: `text` with ₹ and Indian grouping (₹1,50,000) for the screen, and `speak` with amounts in words ("one lakh fifty thousand rupees", "இருநூறு ரூபாய்") for the voice. The Tamil number-to-words function is ours to write (open item in section 7); until then `speak` uses numerals for Tamil.

| Key | English | Tamil |
| --- | --- | --- |
| `ask_account` | Which account? {options}? | எந்த கணக்கிலிருந்து? {options}? |
| `confirm_expense` | Expense, {amount}, {category}, from {account}, {day}. Shall I save? | செலவு, {amount}, {category}, {account} இலிருந்து, {day}. சேமிக்கவா? |
| `saved` | Saved. Say undo within 10 seconds to remove it. | சேமித்தேன். நீக்க 10 வினாடிக்குள் "அழி" என்று சொல்லுங்கள். |
| `answer_spent` | You spent {amount} {period}. | {period} {amount} செலவு. |

Every call writes one `ai_requests` row: mode, STT source, detected language, engine (`gemini`, `gemma`, `parser`, `rules`), action, outcome, follow-up count and time per stage.

### 10.4 Stage 4: Response to client

Every reply has the same envelope; fields that do not apply are `null`.

```json
{
  "request_id": "7c1e9a",
  "action": "ask | confirm | saved | answer | cancelled | undone | retry | error | closed",
  "reply": { "lang": "ta", "text": "shown in the chat", "speak": "said aloud" },
  "card": null,
  "ask": null,
  "answer": null,
  "saved": null,
  "state": { "draft": null, "awaiting": null, "retries": 0, "followups": 0, "last_saved": null, "turns": [] },
  "meta": { "engine": "gemini", "ms": 1180, "offer_form": false }
}
```

**Ask** (Tamil app, "lunch 200" with no account):

```json
{
  "action": "ask",
  "reply": { "lang": "ta",
             "text": "எந்த கணக்கிலிருந்து? Cash, Canara Bank அல்லது HDFC card?",
             "speak": "எந்த கணக்கிலிருந்து? Cash, Canara Bank அல்லது HDFC card?" },
  "ask": { "field": "account_id",
           "options": [ {"id": 1, "label": "Cash"}, {"id": 2, "label": "Canara Bank"}, {"id": 3, "label": "HDFC card"} ] },
  "card": { "type": "expense", "amount": 200, "account": null,
            "category": {"id": 1, "label": "உணவு"}, "date": "2026-11-28", "note": "lunch" },
  "state": { "draft": {"type": "expense", "amount": 200, "account_id": null, "category_id": 1, "date": "2026-11-28", "note": "lunch"},
             "awaiting": "account_id", "retries": 0, "followups": 1, "last_saved": null, "turns": ["lunch 200"] },
  "meta": { "engine": "gemini", "ms": 1240, "offer_form": false }
}
```

**Confirm** (English app):

```json
{
  "action": "confirm",
  "reply": { "lang": "en",
             "text": "Expense ₹200, Food & dining, from Cash, today. Shall I save?",
             "speak": "Expense, two hundred rupees, Food and dining, from Cash, today. Shall I save?" },
  "card": { "type": "expense", "amount": 200, "amount_words": "two hundred rupees",
            "account": {"id": 1, "label": "Cash"}, "category": {"id": 1, "label": "Food & dining"},
            "date": "2026-11-28", "note": "lunch", "warning": false },
  "state": { "draft": { "...": "..." }, "awaiting": "confirm", "followups": 1 }
}
```

**Saved:**

```json
{
  "action": "saved",
  "reply": { "lang": "en", "text": "Saved. Say undo within 10 seconds to remove it.", "speak": "Saved. Say undo within 10 seconds to remove it." },
  "saved": { "transaction_id": 57, "undo_until": "2026-11-28T13:05:10+05:30" },
  "state": { "draft": null, "awaiting": null, "last_saved": {"id": 57, "until": "2026-11-28T13:05:10+05:30"} }
}
```

**Answer** (Tamil, "இந்த மாதம் எவ்வளவு செலவு?"):

```json
{
  "action": "answer",
  "reply": { "lang": "ta", "text": "இந்த மாதம் ₹18,400 செலவு.", "speak": "இந்த மாதம் பதினெட்டாயிரத்து நானூறு ரூபாய் செலவு." },
  "answer": { "metric": "spent",
              "period": {"from": "2026-11-01", "to": "2026-11-28", "label": "இந்த மாதம்"},
              "total": 18400,
              "breakdown": [ {"label": "உணவு", "amount": 5200}, {"label": "மளிகை", "amount": 4100} ] }
}
```

### 10.5 Stage 5: The client shows the chat and speaks

**In the chat**
- User bubble: the text as sent, with a small mic or keyboard icon.
- Assistant bubble: `reply.text`, plus by `action`: `ask` → option buttons (60 px tall); `confirm` → the big card with Confirm / Cancel (an older card is marked "Changed"); `answer` → the total in large type and small bars from `breakdown`; `saved` → Undo button counting down to `undo_until`; `error` → "Open form" button.
- Keep `state` from the reply and send it with the next request.

**Speaking**

```js
// frontend/src/voice/speak.js
let voices = [];
const loadVoices = () => (voices = speechSynthesis.getVoices());
loadVoices();
speechSynthesis.onvoiceschanged = loadVoices;     // voices load late on Android

export function speak(reply, { rate = 0.95 } = {}) {
  return new Promise((resolve) => {
    speechSynthesis.cancel();                       // stop any older reply first
    const tag = reply.lang === "ta" ? "ta-IN" : "en-IN";
    const voice = voices.find((v) => v.lang.replace("_", "-") === tag)
               || voices.find((v) => v.lang.startsWith(reply.lang));
    const u = new SpeechSynthesisUtterance(reply.speak);
    u.lang = tag; u.rate = rate;
    if (voice) u.voice = voice;                     // none → Settings shows Tamil voice install help
    u.onend = u.onerror = resolve;
    speechSynthesis.speak(u);
  });
}
```

Rules:
- Speak when the input was spoken, or when Settings › "Read replies aloud" is on (default on for this audience).
- **Never listen while speaking**, or the mic records our own voice. After `speak()` resolves on an `ask` or `confirm`, reopen the mic in Speak mode.
- Chrome only allows speech after a tap; the Speak button tap counts.
- Reply language follows the app language, not the spoken language (section 8.5 rule 11).
- Split long answers into sentences, since some Chrome versions stop long utterances.
- TalkBack: a live region on the chat would make TalkBack read the reply while our voice also reads it. When "Read replies aloud" is on, keep assistant bubbles out of the live region and move focus to the card or buttons. Test on a real phone.

### 10.6 Time from "stop speaking" to "hearing the reply" (estimates, to measure)

| Step | Target |
| --- | --- |
| Silence auto-stop | 1.5 s |
| WAV encoding | under 0.1 s |
| Wispr STT (docs example: 432 ms) | 0.5–1.5 s |
| Edit window before auto-send | 2 s (could drop to 1 s on the Wispr path) |
| Gemini call | 1–2 s |
| Checks, SQL, template | under 0.05 s |
| Speech starts | almost at once |
| **Total** | **about 5–7 s**; "yes" / "no" via quick rules about 2 s |

### 10.7 Settings and files

- `.env.example`: `GEMINI_API_KEY=`, `GEMINI_MODEL=` (Flash-Lite id from AI Studio), `GEMMA_MODEL=`, `WISPR_API_KEY=` (optional; approval-only). `docker-compose.yml` passes each as `${NAME:-}` so the app still starts with none of them.
- Backend: `app/stt.py`; `app/ai/tools.py` (Pydantic `ToolCall` and tool schemas), `app/ai/engine.py` (Gemini → Gemma → parser), `app/ai/parser.py`, `app/ai/flow.py` (the stage 3 decision table), `app/ai/templates.py`, `app/ai/numwords.py`.
- Frontend: `src/voice/recordWav.js`, `src/voice/webSpeech.js`, `src/voice/speak.js`, `src/components/VoicePanel.jsx`.

### 10.8 Who builds what

| Person | Owns |
| --- | --- |
| Muthu | `tools.py`, the Gemini prompt, `engine.py` with fallbacks, `flow.py`, templates, number-to-words, Python parser, 30 test sentences through the whole loop |
| Server friend | `/api/ai` and `/api/stt` routes, `state` handling, report SQL, saving and undo, `ai_requests` log, env settings, `/api/health` `stt_engine` |
| Frontend friend | `recordWav.js` with silence stop, Web Speech fallback, chat rendering per `action`, `speak.js`, auto re-listen, TalkBack focus |

### 10.9 To check

- Wispr API access: approval-only, so the code stays behind `WISPR_API_KEY`; Flow typing and Web Speech carry the demo either way.
- With a key: Tamil and mixed sentences through Wispr — accuracy, Tamil script or Latin letters, `[]` versus `["ta"]`.
- Whether Gemma accepts tool definitions.
- On a real Android phone: mic permission, the 1.5 s silence stop with background noise, Tamil voice, TalkBack double reading.

---

## 11. Voice assistant as built (29 Nov 2026)

**Where it is:** branch `feature/ai-chat-flow`, pull request Muthu2627/Voxpense#3 (open, not merged yet).

| Commit | By | What |
| --- | --- | --- |
| `78664c5` | Muthu (with Claude Code) | The voice assistant: Gemini understanding, voice panel, usage log (41 files) |
| `0fb2683` | Shobana | Logo; Speak renamed **"Talk to Vox"** ("Vox" on the phone tab bar) with a voice-wave icon; History renamed **Transactions** ("Add transaction"); pydantic raised to 2.12.5 because google-genai 3.6.1 needs it |

97 backend tests pass (`pytest`). The frontend builds. A new session should read this section first: it describes the code as it is, while section 10 was the plan.

### 11.1 What changed from the plan in section 10

| Section 10 planned | Built instead | Why |
| --- | --- | --- |
| `POST /api/stt` proxy to Wispr's API (`WISPR_API_KEY`) | Not built. In-app mic = the browser's Web Speech API (ta-IN / en-IN). Wispr Flow still types into the text box | Wispr's API is approval-only; Web Speech needs no key |
| Sarvam as speech provider | Not used | Kept for later (deck: backup speech provider) |
| Server keeps an opaque `state` | The **client** keeps the conversation (`request_id`, `pending` card or `pending_items`, last turns) and the server is stateless | The team's API contract (`docs/API.md`) already worked this way, with tests |
| Reply as `{text, speak}` | One `speak_text`, with amounts in words in both languages; the screen shows ₹ figures from the card or answer | Same effect, fewer fields |
| `ask_followup` tool | Not used: the server works out what is missing from the empty fields | Predictable, and the parser behaves the same |
| `/speak` as a screen | A panel over any screen: drawer on the right (900 px and wider), chat popup from the bottom on phones. `/speak` redirects to Home with the panel open | Requested after the first test |

### 11.2 How one sentence travels

```
mic (Web Speech) or typing / Wispr Flow
  → VoicePanel: quick words first (yes / no / undo / close), else POST /api/ai
      {text, mode, lang, request_id?, pending? | pending_items? + item_index?, op?, target_id?, original?, history, pick?}
  → server: understander chain  Gemini 3.5 Flash-Lite → Gemma 4 → rule-based parser
      (a model that errors, times out or is rate limited is skipped; "not understood" ends the chain)
  → one tool call → checked against the database → ask | confirm | answer | control | error
  → reply sentence from fixed templates (English / Tamil), never written by the AI
  → panel shows a bubble or card, reads speak_text aloud, listens again
  → "yes": POST / PUT / DELETE /api/transactions with ai_request_id (closes the usage-log row)
```

**Gemini tools** (`backend/app/ai/gemini.py`): `create_transaction`, `create_transactions` (several in one sentence), `fetch_report`, `change_transaction` (edit or delete a saved entry), `app_action` (open a page, switch language), `control` (yes / no / undo / close / list), `not_understood`. Temperature 0, tool mode ANY, timeout 10 s (the API refuses less).

### 11.3 What the assistant understands

| People say | Result |
| --- | --- |
| "Lunch 200 cash", "நேத்து lunch-ku 200 kuduthen in cash" | Confirm card: ₹200, Food & dining, Cash, yesterday |
| "tea 20 cash, bus 30 and petrol 500 on hdfc card" | One card with 3 entries, "Save all 3"; missing details are asked entry by entry |
| "make it 250", "from bank" on a card | The card is updated; the old one is marked "Changed" |
| "சரி", "ஆமா சேவ் பண்ணு", "அப்படியே சேமிச்சுடு", "ok" / "வேண்டாம்", "no" | Save / cancel. A card waiting for yes is never dropped; unclear replies get "Shall I save it? Say yes or no" again |
| "அழி", "அழிச்சிடு", "undo", "remove" within 30 s of saving | Undo (also undoes an edit or a delete) |
| "delete the last entry", "கடைசி பதிவை நீக்கு", "change yesterday's lunch to 250", "நேத்து பெட்ரோல் 600 ஆக மாத்து" | Change or delete card (old value struck through), then yes |
| "How much did I spend this month?", "this week", "last month" | Total spent with the top categories as bars |
| "overall balance", "ஓவரால் பேலன்ஸ்", "what's my balance?" (no account) | All accounts added up, with a bar per account |
| "cash balance" | One account's balance (cards and loans as money owed) |
| "highest spending category", "எதுக்கு அதிகமா செலவு" | Category with the most spending |
| "lesser / lowest expense", "குறைவா" | Category with the least spending |
| "biggest expense", "smallest single entry" | One entry, with its date and note |
| "how much did I save", "மீதம் எவ்வளவு" | Income minus spending |
| "how many entries this week" | Count |
| "list", "பட்டியல்", "என்னென்ன இருக்கு" while asked a question | Reads the choices out (they are always shown as buttons) |
| "open the form", "படிவத்தைத் திற" | Add transaction, pre-filled with what was said so far |
| "show my transactions", "go home", "open accounts / settings" | Opens that page (the panel closes) |
| "switch to English", "தமிழ்ல பேசு" | Switches the app language and answers in it |
| "close", "மூடு" | Closes the panel |

### 11.4 Rules the server and panel follow

- **No account said:** the default account, and the reply says "Cash (your default account)". The card shows "default account". Say "no, from the card" to change it.
- **Account that doesn't exist** ("sbi card"): the default account, and the reply says "There is no account called sbi card, so I'll use your default account."
- **Category of the other kind** ("got 500 for food") or **one that doesn't exist:** "Other income" / "Other expenses", and the reply says why. Income or expense is only set when the words say it (got, received, paid, spent); otherwise the category decides, so "pension 25000" is income.
- **Category not said:** asked ("Which category?"), choices as buttons, read out only on "list". The first question adds "say 'list' to hear the choices".
- **Unusual amount:** more than 10 × the category's median → "That's twenty thousand rupees. Is that right?" and a warning on the card.
- **Amounts in speech** are words in both languages (`templates.py` has Tamil number words: 18,400 → "பதினெட்டு ஆயிரத்து நானூறு"). Older dates are said as "நவம்பர் 15".
- **Category names:** the 30 system categories have a stable `key` (`food_dining`) and are shown and spoken in the app language (`backend/app/i18n.py` for speech, `categoryNames` in `frontend/src/i18n/ta.js` for the screen, both lists kept in step). Categories a user creates have no key and show as typed. Adding Hindi = a block in each file, no database change. Renaming a system category should clear its key (rule for the future category editor). Older databases get the `key` column and values on startup (`db.py`, `seed.py`).
- **Listening:** continuous recognition; a sentence ends after **2.5 s of quiet**. In Speak mode the mic reopens after every reply and whenever the browser stops it, until **a minute** passes with nothing said; tapping the mic off keeps it off. Typed text (Wispr Flow) is sent 3 s after typing stops.
- **Reading aloud:** the phone's voice for the language; for Tamil with no phone voice, a bundled Tamil voice (Meta MMS-TTS run in the browser with Transformers.js, about 38 MB, downloaded once, licence CC-BY-NC); otherwise text only.
- **Undo:** 30 s, counted after "Saved…" has been read out. Later, "delete the last entry" works at any time.
- **The page behind** reloads when the panel closes after a save, edit, delete or undo. Back and Escape close the panel.

### 11.5 API changes (also in `docs/API.md` where it matters)

- `POST /api/ai`: request adds `pick` (tapped option), `pending_items` + `item_index` (several entries), `op` + `target_id` + `original` (correcting an edit or delete card). Response adds action `control` with `intent` (`confirm`, `cancel`, `undo`, `close`, `list_options`, `open`, `set_language`) and `target`; `cards`, `item_index`; `op`, `target_id`, `original`, `source` for edit and delete; card fields `account_default`, `account_said`, `category_said`; answer metrics `total_balance`, `left`, `top_category`, `lowest_category`, `largest_expense`, `smallest_expense`, `count`.
- `GET /api/meta`: each category has `key`.
- `PUT /api/transactions/{id}` and `DELETE /api/transactions/{id}` accept `ai_request_id` (a voice edit or delete closes its usage-log row).
- `GET /api/ai-requests?limit` feeds Settings › Voice usage log (summary: accepted, accepted with changes, rejected, undone, answered, not understood, unfinished; the latest 10 in a scrolling list). Actions logged: create, fetch, edit, delete, open, language.

### 11.6 Where the code is

| Area | Files |
| --- | --- |
| AI layer | `backend/app/ai/gemini.py` (tools, prompt), `engine.py` (chain), `parser.py` (no-key fallback, fuzzy Tamil matching), `templates.py` (reply sentences, number words) |
| Voice route | `backend/app/routers/ai.py` (merge, defaults and fallbacks, ask / confirm / answer / edit / delete) |
| Category names | `backend/app/i18n.py`, `frontend/src/i18n/ta.js` (`categoryNames`), `frontend/src/utils/categories.js` |
| Voice panel | `frontend/src/components/VoicePanel.jsx` + `.css`, `frontend/src/voice/listen.js`, `speak.js`, `VoiceContext.jsx`; opened from `AppShell.jsx` and Home |
| Usage log | `frontend/src/components/UsageLog.jsx` + `.css`, shown in `pages/Settings.jsx` |
| Tests | `backend/tests/test_gemini.py`, `test_voice_more.py`, `test_voice_edit.py`, `test_category_keys.py` (models are faked; no network) |

### 11.7 Running it (Windows laptop, no Docker)

Settings (`.env` next to `docker-compose.yml`, never committed): `GEMINI_API_KEY`; optional `GEMINI_MODEL` (default `gemini-3.5-flash-lite`) and `GEMMA_MODEL` (default `gemma-4-26b-a4b-it`). Without a key the parser answers and the panel shows "Simple parser · Gemini key not set".

Two terminals, Node 20 and Python 3.12 installed:

```powershell
cd C:\Users\muthu-17234\Downloads\MySpace\ZfRepo\Voxpense\Voxpense-repo\backend; .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000 --env-file ..\.env
```

```powershell
cd C:\Users\muthu-17234\Downloads\MySpace\ZfRepo\Voxpense\Voxpense-repo\frontend; npm run dev
```

Open http://localhost:5173. First time only: `python -m venv .venv` and `pip install -r requirements.txt` in `backend`, `npm install` in `frontend`. The uvicorn auto-reload on Windows sometimes keeps old code; restart it if a change doesn't show.

### 11.8 Not yet done or checked

- **Microphone:** not tested in desktop Chrome or on an Android phone (the in-app browser used for testing blocks the mic): the 2.5 s pause, the one-minute keep-alive, Tamil recognition with mixed English.
- **Bundled Tamil voice:** slow, and the page pauses while it prepares a reply; it also skips English words (account names) inside Tamil replies.
- **Gemini** occasionally misses that an account name doesn't exist; the card still uses the default account.
- **Docker:** `docker compose up --build` not yet run on a machine with Docker; the image now also carries the 21 MB speech engine file for the bundled voice.
- **Gemini key:** the development key was pasted in a chat; make a new one in AI Studio before the public demo, and keep using sample data (free-tier content may be used by Google).
- **Next:** review and merge PR #3; Docker test from a fresh clone with no `.env`; live hosting (Render) with the key in its settings; demo video with Wispr Flow; deck slides on the voice flow and on dependencies (Gemini / Gemma / parser, Web Speech, Wispr Flow, Sarvam as backup).

## 12. Understanding and replies: architecture, coverage and fixes (29 Nov 2026, evening)

Built on branch `feature/ai-chat-flow` after friends tested the assistant. Not committed yet at the time of writing.

### 12.1 How a sentence is understood and answered

```
 voice ─► speech to text ─► text ─► understanding ─► one tool call ─► server checks it ─► fixed reply ─► screen + voice
          (12.4)                    (Gemini → Gemma → parser)        (ids, ledger maths)   (templates.py)
```

| Layer | What it does | Files |
| --- | --- | --- |
| Speech to text | The browser's own recogniser (Chrome, Edge, Safari), or recording in the page sent to `POST /api/stt` (Firefox, Brave, or when the browser's recogniser fails), or Wispr Flow / typing into the box | `frontend/src/voice/listen.js`, `record.js`, `backend/app/routers/stt.py` |
| Quick words | yes / no / undo / close caught in the panel without a server call | `VoicePanel.jsx` (`WORDS`) |
| Understanding | Turns the text into **one tool call**. Chain: Gemini Flash-Lite → Gemma (on 429 / timeout / error) → rule-based parser (no key, or both models failed). The AI never writes reply text and never adds numbers | `backend/app/ai/engine.py`, `gemini.py`, `parser.py`, `lexicon.py` |
| Tools | `create_transaction`, `create_transactions`, `fetch_report`, `change_transaction` (edit / delete; `which` = last, match or **shown**), `find_entries` (read entries out), `create_account`, `app_action` (open a page, language), `control` (yes / no / undo / close / list), `chat` (small talk), `not_understood` | `gemini.py` (`TOOLS`) |
| Checking | Every id is checked against the database; unknown accounts fall back to the default account, wrong-kind categories to "Other …", and the reply says so | `backend/app/routers/ai.py` (`_merge`) |
| Maths | Totals, balances, highest / lowest, entry lists: SQL in the ledger | `backend/app/ledger.py`, `ai.py` (`_answer`, `_entries`) |
| Reply | A fixed sentence per language with amounts in words ("இருநூறு ரூபாய்"), so what is spoken always equals what is saved | `backend/app/ai/templates.py` |
| Voice out | Device voice; Tamil without a device voice uses the bundled Tamil voice; else text only | `frontend/src/voice/speak.js` |
| Logging | One usage-log row per request; the exact words are kept when it went wrong (12.5) | `models.py` (`AiRequest`), `UsageLog.jsx` |

The rule-based parser reads a sentence in four steps: (1) normalise (₹, "/-", 1,00,000, "2k", digits split from Tamil endings); (2) numbers, including English and Tamil number words, Tamil compounds (இருபத்தஞ்சு, முப்பத்தஞ்சாயிரம்) and "one and a half lakh"; the amount is the number marked as rupees, else the biggest one that is not a quantity ("2 kg", "3 people", "5 pm"); (3) categories and accounts from the database keywords plus `lexicon.py` (about 900 everyday English and Tamil words); Tamil words match by their start, so மருந்து also finds மருந்துக்கு; income words prefer income categories; (4) the intent, in a fixed order: change or delete a saved entry → yes / no / undo / close → small talk → open a page / language → follow-up answer → read entries out → question → one or several entries → not understood.

### 12.2 What was fixed or added

| Problem reported | Now |
| --- | --- |
| "Highest / lowest income" gave no answer | New answers: income category that brought the most / least, and the single biggest / smallest income entry (`top_income_category`, `lowest_income_category`, `largest_income`, `smallest_income`) |
| "How are you" → "not understood" | Small talk: greeting, how are you, thanks, who are you, help ("what can you do"), bye (closes the panel), praise, sorry, today's date. A card waiting for yes is kept and reminded |
| Tamil card said சேமி / ரத்து | Card asks "… சரியா?"; buttons **சரி** / **வேண்டாம்**; "சேர்த்துவிட்டேன்" after saving. Accepted replies include சரி, ஆமா, ஓகே, போடு, சேவ் பண்ணு, வேண்டாம், இல்ல, விடு, கேன்சல் |
| Parser too weak without a key | Rewritten (12.3) |
| Speech did not work in some browsers | 12.4 |
| Failures not traceable | 12.5 |
| (new) Add an account by voice | "add a new bank account called SBI Savings with 5000", "புது கணக்கு சேர் இந்தியன் பேங்க்": card with name, type, starting balance (amount owed for a card or loan); asks the name if missing; refuses a name that exists; yes adds it, undo removes it |
| (new) Look up entries | "what was my last entry", "when did I last buy milk", "read yesterday's entries", "கடைசி பதிவு என்ன", "நேத்து என்னென்ன செலவு பண்ணேன்" → read out with a list on screen |
| (new) Change or delete the entry just read out | "delete it", "change it to 300", "அதை நீக்கு", "அதை 250 ஆக மாத்து" (the panel sends `focus_id`) |

### 12.3 Coverage: how much is understood

Labelled test sentences in `backend/tests/corpus/` were written by separate helpers from how people talk, without seeing the parser: `en.jsonl` (542) and `ta.jsonl` (525) across all intents and all 30 categories; sentences with an amount in digits are also tried with three other amounts, giving **984 English and 930 Tamil** test sentences. `holdout_en.jsonl` and `holdout_ta.jsonl` (160 each) were written later and **never used for tuning**, so they give the honest figure. A sentence counts only if everything matches: tool, type, amount, account, category and day (or metric and period for a question).

| Engine | English | Tamil |
| --- | --- | --- |
| Rule-based parser before (test set) | 57% | 47% |
| Rule-based parser now (test set, tuned on it) | 98% | 96% |
| **Rule-based parser now, unseen sentences** | **90%** | **91%** |
| Gemma 4 (fallback model), unseen sentences | not measured: most calls hit the free-tier rate or time limit (11 of the 14 English calls that answered were right) | not measured |

The goal was a parser that handles at least 70% of what the AI handles; on unseen sentences it is about 90%. Real speech will be messier than written test sentences, so the phrases logged in Settings (12.5) are the true measure. Run it:

```powershell
cd C:\Users\muthu-17234\Downloads\MySpace\ZfRepo\Voxpense\Voxpense-repo\backend; .\.venv\Scripts\python.exe -m tests.corpus.score
```

Add `--holdout --no-variants` for the unseen set, `--lang ta --show 30` to list misses, `--engine gemma` or `--engine gemini --limit 50` to score a model (uses the key in `..\.env`; Gemini Flash-Lite allows about 500 requests a day, so keep the limit small). `tests/test_voice_nov29.py` fails if the parser drops below 90% on the test set or 80% on the unseen set.

### 12.4 Speech in every browser

| Browser | Speech to text | Reading aloud |
| --- | --- | --- |
| Chrome, Edge (desktop and Android) | Browser recogniser | Device voices. Desktop Chrome on Windows has **no Tamil voice**, so Tamil replies use the bundled voice (38 MB, downloaded once, slow the first time). This is the likely cause of "no voice in Chrome" when the app is in Tamil. Edge on Windows has online Tamil voices |
| Safari (Mac, iPhone) | Browser recogniser (needs Siri / dictation on); if it refuses, recording + Whisper in the browser | Device voices |
| Firefox | Recording in the page + **Whisper in the browser** (no key, no server). Firefox's own on-device recogniser is never used: its first use pops up "Set up speech recognition?" with a ~785 MB download, and it heard Tamil as English ("language two", "or") | Device voices |
| Brave | Its recogniser always fails ("network"): recording + Whisper in the browser | Device voices; if Brave hides the voice list, English uses the browser's default voice |

- Firefox test on 29 Nov: no live words (expected: the server way only sees the sentence when you stop) and Tamil less clear than Chrome / Edge. Improved the same evening: the microphone stays open while the panel is open (it was re-opened for each sentence and cut the first word) with 0.7 s kept from just before each sentence; browser noise suppression is off (it clipped soft syllables); the end of a sentence is 2.2 s of quiet measured against the room's own background noise, so quiet words don't end it early; the button glows with the voice level and the status says "words appear when you pause", then "writing down what you said". Gemini is told it is everyday spoken Tamil (keep குடுத்தேன், நேத்து; English words like cash-ல stay in English letters; Tamil number words become digits; never translate) and is given the book's account and category names in both languages. Not yet re-tested with real Tamil speech.
- Live words in Firefox would need a streaming speech service (for example Google Cloud Speech-to-Text or Sarvam, both with Tamil); not built.
- **Whisper in the browser (added 29 Nov night)** for every browser whose own recogniser is missing or fails: Transformers.js runs OpenAI's Whisper inside a web worker (`frontend/src/voice/whisper.worker.js`, `whisper.js`), on the graphics card (WebGPU) when the browser allows, else the processor (WASM). Models from the Hugging Face hub, downloaded once and cached: `onnx-community/whisper-base` (~77 MB) for English, `onnx-community/whisper-small` (~250 MB) for Tamil. The download starts when the voice panel opens ("Getting listening ready (one time only)… 45%"). Settings › "Listening in this browser" lets the user switch to the server (Gemini) instead; the server is also the automatic backup if Whisper can't load.
- Tested in the in-app browser (Chromium, WebGPU), feeding audio directly (the pane blocks the mic): English clip → "Lunch 200 Rs paid in cash" in 0.6 s. Tamil (audio from the bundled MMS Tamil voice, so robotic): Tamil script and digits always; about 1.5 s a sentence once loaded; spelling slips (சம்பலம் for சம்பளம், நிக்க for நீக்கு, வெட்தோல் for பெட்ரோல்). Of 5 sentences, the parser got 3 exactly right, 1 asked for the category, 1 (a question) was not understood. Not tested: real Tamil speech, the WASM (no graphics card) speed, phones.
- **Bug found 29 Nov night (Muthu: "in Firefox nothing is printed", with both Whisper and Gemini):** the end-of-sentence check learned the room's background noise only before speech started, and browser noise suppression had been turned off, so on a normal microphone the background itself counted as speech and the recording never ended (it waited for the 30 s limit). Simulated: old check never ends in a noisy room; new check (`createVad` in `record.js`: background learned all the time, start at 3x background, end below 1.8x, 2.2 s of quiet) ends about 2.2 s after speech in quiet, noisy and very noisy rooms. Limit now 15 s.
- End-to-end check in the in-app browser with a fake noisy microphone playing the test clip: live words appeared while speaking ("Lunch 200" at 4.3 s), the sentence ended about 2 s after the speech, final text at 6 s; the panel showed "Whisper · GPU".
- Live words: while Whisper runs on the graphics card, the words so far are transcribed every 1.5 s and shown in the text box. Not with Whisper on the processor or with Gemini (too slow / uses quota).
- The voice panel shows which engine listens in browsers that record ("Whisper · GPU", "Whisper · CPU", "Gemini"), to tell from a screenshot which path ran. A graphics-card model start that takes over 4 minutes falls back to the processor.
- **Firefox test 29 Nov ~10:40 pm (screenshots):** English with "Whisper · GPU" came back as "." twice (what Whisper writes for near-silence: the recorded sound was almost empty); Tamil stayed on "writing down what you said" with no result. Changes: the browser's noise suppression is back on (it was off since earlier that evening, when Firefox still produced words), the recorder's output goes through a muted gain node (Firefox's echo cancellation can remove the voice if the recorder is wired straight to the speakers), results without any letter or digit count as nothing heard, and a sentence Whisper hasn't finished within 25 s (once the model is ready) goes to the server instead, for the rest of the visit. Settings › "Play my last recording" plays back what Vox recorded, with its length and loudest point, to tell a microphone problem from a recognition one. Not yet re-tested in Firefox.
- **Firefox retest 29 Nov ~11 pm:** after those fixes the recording works: the label showed "Gemini", Tamil was written correctly ("இந்த மாசம் என்ன வகை செலவு அதிகமா செஞ்சிருக்கோம்" → top category answered, "சரி" saved the card). Gemini was used instead of Whisper, either because Settings said "On the server" or because Whisper failed or was too slow in Firefox; the panel now says "Gemini (backup)" in the second case and Settings shows the reason.
- **Muthu, 29 Nov ~11:15 pm:** in Firefox Whisper failed every time (first sentence "nothing heard", then the switch to Gemini), while Gemini wrote the same recordings correctly. Likely Firefox's WebGPU giving Whisper wrong numbers. Decision and changes:
  - **When the server has the Gemini key, browsers that record (Firefox, Brave, Safari with Siri off) use Gemini first** (default of Settings › "Listening in this browser" is now "On the server"). Whisper is used when the server can't transcribe (a fresh clone with no key), or when chosen in Settings.
  - In Firefox, Whisper never uses the graphics card, only the processor (`voxpense.whisperDevice` = `wasm` in localStorage forces that anywhere, for testing). On the processor it gets twice the time (50 s) before falling back.
  - Measured on Muthu's laptop, processor only (in-app browser with the graphics card switched off): English about 3 s a sentence, correct; Tamil about 11–12 s a short sentence and less accurate ("சம்பளம் இருபத்தஞ்சாயிரம் வந்தது" → "சம்வலம் இருபத்து தண்ணியாக இரம் வந்தது", amount lost). So Firefox without a key works for English but Tamil is slow and weak.
- **Final decision, 29 Nov ~11:30 pm (Muthu: judges may run the GitHub code, with no key, in Firefox; Firefox's own recogniser worked at the start, only its popup was the problem):**
  - Every browser with its own recogniser uses it again, **Firefox included** (live words, no key). Before Firefox's first use the panel explains the popup and reads it out: "Firefox listens on your computer. The first time, Firefox asks 'Set up speech recognition?' and downloads about 785 MB once. Tap 'Set it up', then 'Continue' in Firefox's box. Or type instead." Buttons: **Set it up** / **Type instead**; tapping the mic also counts as yes; remembered in the browser.
  - "Not Now" on Firefox's popup (or its recogniser failing) switches to recording for the rest of the visit, instead of "mic blocked".
  - **Tamil in Firefox never uses Firefox's engine** (it typed English for Tamil speech; and on 30 Nov Firefox reported Tamil as available, showed its set-up popup, and the set-up never finished, while English worked): Gemini when the server has the key, else Whisper on the processor (slow, ~12 s, weak).
  - Recording browsers pick automatically: Whisper when it can use the graphics card (fast, live words; e.g. Brave), else Gemini if the server has the key, else Whisper anyway. Settings › "Listening in this browser": Automatic (default) / On this device / On the server.
  - Checked by pretending to be Firefox in the in-app browser: no key → English uses Firefox's engine with the note, Tamil uses Whisper; with key → English Firefox's engine, Tamil Gemini; after "Not Now" → recording. Not yet tried in real Firefox.
- If Firefox stays poor, the robust option is a cloud speech service that streams from any browser, like Edge does: Microsoft Azure Speech (the engine behind Edge's Tamil; JavaScript SDK works in Firefox, Safari and Brave, live words, ta-IN; free tier about 5 audio hours a month; needs an Azure Speech key, kept on the server with short-lived tokens for the page) or Google Cloud Speech-to-Text (ta-IN, streaming through the server). Sarvam (Indian, good with Tamil-English mixing) is another.
- Better Tamil later: a Tamil-trained Whisper (`vasista22/whisper-tamil-small`, the most used) converted to ONNX and hosted; a browser-ready Tamil-trained `santhosh63/whisper-tamil-medium-web` exists but is ~780 MB and slow.
- Recording uses the Web Audio API (every modern browser, only the usual microphone permission, nothing to install). The page finds the end of the sentence (2 s of quiet), makes a 16 kHz WAV and the server sends it to Gemini to transcribe. Needs the Gemini key; without it these browsers use typing or Wispr Flow, and the panel says so. Checked: a spoken test clip came back as "Lunch 200 rupees paid in cash".
- Reading aloud now: keeps each utterance alive until it ends (Chrome otherwise drops it silently), resumes a paused engine, waits a moment after cancel, reads long replies sentence by sentence (Chrome's online voices stop after about 15 s), gives up after a timeout so the mic always reopens, and treats a blocked start as "text only".
- The Firefox "install" prompt was Firefox's own speech recognition set-up ("Firefox runs speech recognition locally … a ~785 MB download"), seen in a screenshot on 29 Nov; it is now avoided as above. The page is also marked `translate="no"` so browsers don't offer to translate it.

- Tamil replies in Chrome and Firefox (no Tamil device voice, so the bundled voice speaks): the bundled voice can only read Tamil letters and used to skip English words ("SBI Savings", "Cash"). They are now written the way they sound in Tamil letters first (`frontend/src/voice/tamilize.js`): a list of common words (bank → பேங்க், cash → கேஷ், GPay → ஜி பே), short capitals letter by letter (SBI → எஸ் பி ஐ, HDFC → ஹெச் டி எஃப் சி), and other names sounded out (Kavitha → கவிதா, Lakshmi Stores → லக்ஷ்மி ஸ்டோர்ஸ்). Edge has a Tamil device voice and needs none of this, which is why Edge sounds best.
- Firefox wrote Tamil words in English letters: the transcription instruction now says every Tamil word must be in Tamil script, with examples (நேத்து, not nethu).
- Tested by Muthu on 29 Nov night: Edge best, Chrome fine, Firefox worst (no live words; Tamil less accurate). Recommendation for users: Edge or Chrome, or Wispr Flow.

### 12.4a Balance rules (29 Nov)

- An expense may not take a Cash, bank, UPI, debit card, investment or other account below zero; income may not take a credit card or loan above zero (paying more than is due). Down to exactly zero is allowed. Checked by the server on every save and edit (`ledger.balance_problem`, `POST` / `PUT /api/transactions` answer 422 `not_enough_balance` or `more_than_due` with the balance), so the form and the voice panel both obey it.
- Voice: "Cash has only four thousand rupees, so an expense of five thousand rupees would take it below zero. Which account?", with the other accounts as buttons; several entries at once are counted together. If there is no other account (a new book, Cash at ₹0), Vox says to set the balance in Accounts or add an account. A voice edit that would break the rule is refused with the reason.
- Form: the message shows above the amount ("This account has only ₹0. Choose another account or a smaller amount.").
- Not covered: deleting or undoing an income entry can still leave an account below zero.

### 12.5 Tracking what went wrong

- Every request row keeps **the user's words exactly as heard or typed, one line per turn** (`ai_requests.text`), the assistant's last reply (`reply`) and how many turns were not understood (`misses`). New columns are added to older databases on startup.
- The words are dropped when a request ends well (saved or answered as understood) unless `LOG_AI_TEXT=true`; they are kept for not understood, unfinished, cancelled, corrected and undone requests. `LOG_MISSED_TEXT=false` turns this off.
- Settings › Voice usage › **Phrases to improve** lists them (newest first) with the outcome and Vox's reply, with **Copy** and **Download** (JSON) to turn them into lexicon words, parser rules, prompt changes or new test sentences.

### 12.6 Not done or not checked

- Recording + server speech to text in a real Firefox, Brave or Safari with a microphone (the test browser blocks the mic); the end-of-sentence detection may need tuning in noisy rooms. The server route itself was checked with a recorded clip.
- Gemini Flash-Lite was checked on 12 sentences only (all new tools worked; it reads "highest income" as the single biggest credit, also a sensible answer). A full Gemma run on the unseen set failed on rate / time limits at one request every 2 s; rerun slower (or on a paid key) to get a real score.
- During the browser check on 29 Nov, a preview server ignored its scratch-database setting and the local `backend/data/voxpense.db` was reset to the sample book. Any test entries and usage-log rows in it were lost; the shared demo data is unaffected.

## 14. Loans as accounts, and voice for loans, transfers, books and sharing (10 Dec 2026)

**Why:** the judges want a complete product. Loans were a separate list with their own repayments; a loan never showed in balances or net worth, and voice could not touch loans, transfers, books or sharing. Muthu (10 Dec): "support voice for loans and loan account creation edit delete, repayment, interest paid collected, loan balance, interest or statement questions, new book or sharing questions; if a question is not supported but the module is understandable, ask and open that form."

**Loans are accounts** (`backend/app/loans.py`, `routers/loans.py`, `routers/statement.py`, `scheduler.py`)
- Each loan is a `LOAN` account with a direction. Lent = positive balance, its interest is income "Interest"; borrowed = negative balance, its interest is expense "EMI & loan payments". Money given, payments and top-ups are transfers; payments clear interest first.
- Simple or compound interest, monthly or yearly rate, optional interest day, optional due date (Overdue badge). A daily job at 00:05 adds the interest that is due (`VOXPENSE_JOBS=0` turns it off; tests do).
- Any add, edit or delete on a loan's transfers works the whole loan out again from its first day (`loans.run`, a pure replay), so the interest entries always match. Overpaying is refused; reaching zero settles the loan; Close writes off what is owed (reopen undoes it).
- Same person again: the loan form has "Add to an existing loan". With none picked and an open loan of the same direction, name and terms, the server answers 409 `same_loan` and the form asks: **Add to Ravi**, **Make a new loan** ("Ravi 2") or Cancel.
- Every account has a statement (`GET /api/accounts/{id}/statement`): running balance, money in / out, the interest / loan split on loan payments. Home and Accounts show net worth (loans included). Old `loans` / `loan_repayments` tables are converted on startup (`db._convert_old_loans`), so the live database moves over by itself.
- This replaces the loan module from PR #5 (teammates: the screens and API changed; see `docs/API.md` › Loans).

**Voice** (`backend/app/routers/ai_money.py` answers; changed 13 Dec: Gemini understands these too)
- 13 Dec: these sentences go Gemini → Gemma → parser like everything else. Gemini has `loan`, `transfer`, `account_report` and `book` tools and is given the loans and books; the rules in `backend/app/ai/money_talk.py` are now part of the rule-based parser (the fallback, and the only step with no key). A loan, payment or transfer with a detail missing is asked about by voice (who, how much, which loan, which account) instead of opening the form; the draft travels as `money`. Defaults (default account, today, no interest, lent) are read out in the confirm, and a confirm can be corrected by voice before "yes". Loan edit by voice covers interest, due date and name. Tests: `backend/tests/test_voice_money_followups.py`.
- The rules: English, Tamil and Tanglish. Tamil names are matched to English ones by a rough transliteration (ரவி = Ravi, தோட்டம் = Thottam; voicing ignored since Tamil script doesn't mark it), with Tamil case endings removed (ரவிக்கு, சுரேஷிடம், மீனாவுக்கு).
- **Loans:** new loan lent / borrowed with rate, period, simple / compound, account and date ("lent 5000 to Suresh at 2% a month from canara bank", "குமார் கிட்ட 20000 கடன் வாங்கினேன்", "Ravi kitta 5000 kadan vaanginen"); more on an open loan; payments in both directions with the interest / loan split read out; close (write-off), reopen, delete, change rate. Questions: what one person owes, interest so far, due date, overdue, repaid; totals lent / borrowed, interest paid or received (this month, last month, this year), overdue list, count, list.
- **Transfers:** bank ↔ cash, ATM withdrawal, deposit, card bill ("பேங்க்ல இருந்து கேஷ்க்கு 2000 மாத்தினேன்"); how much was moved. **Statements and net worth:** "canara bank statement", "ரவி கடன் அறிக்கை", "what is my net worth", "when is my card bill due".
- **Books and sharing:** which book, list, switch ("அம்மா புத்தகத்துக்கு மாறு" switches at once), new / rename / delete / leave (opens Books), share / invite / remove someone / change a role (opens Family; only an owner can invite), members, my role, what the roles mean.
- **Other screens:** "how do I add a bank account", "delete an account", "move money" open the right screen; export, print, budgets and reminders get "Voxpense can't do that yet."
- Reply shapes: a change is a confirm card (`op: "call"`); "yes" makes the API call the server planned, so nothing is saved by the AI. Questions come back as `info` with buttons. A detail missing ("lent money to Ravi") opens the form with what was said filled in. Viewers can ask but not change.
- Kept apart from everyday entries: "home loan EMI 18500", "rent 15000 by bank transfer", "ATM charge 23", "FD interest 500", "bought a book 300" stay normal entries. A payment with no person named goes to the only open loan that way, or none if the book has no such loan.

**Question bank** (`backend/tests/test_voice_money_corpus.py`, every sentence checked for kind and key details)
- Part A, loans / payments / transfers / statements: **1,527 sentences** from 220 templates (names and amounts filled in), 547 in Tamil script, the rest English and Tanglish. All pass.
- Part B, books / sharing / roles / other screens: **560 sentences** from 274 templates, 311 without the "please / hey / ok" variants, 115 in Tamil script. All pass.
- Plus 19 everyday sentences that must be left alone, and the old entry corpus: with no loans in the book none of its 1,000+ sentences is taken by the new rules.
- 235 backend tests pass; `vite build` clean.

**Checked in the browser (10 Dec, local, typed into Talk to Vox):** "how much does Ravi owe me" → amount, due date, "9 days ago", Open Ravi; "Ravi returned 1000 in cash" → card → Yes → saved, balance down by ₹1,000; "குமார் கிட்ட கடன் வாங்கினேன் மாதம் 2% வட்டி" → loan form opened with I borrowed, குமார், 2% a month; "which book am i in"; "withdrew 500 from ATM" → card (declined); mobile width fine.

**Not done / not checked:** spoken (microphone) input of these sentences on real phones; Gemini does not know these intents (the rules answer first, so it doesn't need to); a top-up or payment by voice has no "undo" (the loan page changes it); loan voice replies on a book with many people of similar names.

## Appendix A: Prototype HTML source (`voxpense-prototype.html`)

Save everything inside the block below as `voxpense-prototype.html` and open it in Chrome. It is the same as the separately shared file.

````html
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Voxpense Prototype</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Baloo+Thambi+2:wght@500;600;700;800&family=Noto+Sans+Tamil:wght@400;500;600;700&family=Noto+Sans:wght@400;500;600;700&display=swap">
<style>
/* Layout: one responsive app. Phones get a top bar + bottom tab bar with a centre Speak button and a full-screen voice sheet;
   desktops (900px+) get a left sidebar, wider two-column screens and a voice drawer on the right.
   Look: calm, high-contrast "ink on a ruled notebook" — ink blue for actions, turmeric for listening. */
:root{
  --paper:#F6F8FC; --surface:#FFFFFF; --sunk:#ECF0F7;
  --ink:#0D1730; --ink-2:#47536E; --line:#D3DAE7; --rule:#E6EBF3;
  --accent:#1A39BF; --accent-soft:#E2E8FF; --on-accent:#FFFFFF;
  --haldi:#E3A20E; --haldi-soft:#FFF2CF;
  --income:#0A7646; --expense:#B0261E; --warn-bg:#FFF1C9; --warn-ink:#674300;
  --shadow:rgba(13,23,48,.18); --scrim:rgba(13,23,48,.38);
  --c1:#2D6BDA; --c2:#D47A1F; --c3:#23935F; --c4:#A743C0; --c5:#D23F3F; --c6:#178FA4; --c7:#6D5FE6; --c8:#7E8A1E;
  --f-display:"Baloo Thambi 2","Noto Sans Tamil",system-ui,sans-serif;
  --f-body:"Noto Sans","Noto Sans Tamil",system-ui,-apple-system,"Segoe UI",sans-serif;
}
@media (prefers-color-scheme: dark){
  :root:not([data-theme="light"]){
    --paper:#0C1222; --surface:#151D31; --sunk:#1B2439;
    --ink:#EEF2FA; --ink-2:#A9B4CB; --line:#29344E; --rule:#1C2640;
    --accent:#93A9FF; --accent-soft:#1F2A4F; --on-accent:#0A1022;
    --haldi:#F4C24B; --haldi-soft:#3A2F10;
    --income:#4FD99A; --expense:#FF8E80; --warn-bg:#3A2E0E; --warn-ink:#F6D58C;
    --shadow:rgba(0,0,0,.5); --scrim:rgba(0,0,0,.6);
    --c1:#6E9BFF; --c2:#F0A35A; --c3:#4CCB8E; --c4:#D88AEC; --c5:#FF8080; --c6:#4FC6D9; --c7:#A79CFF; --c8:#C3CE5A;
    color-scheme:dark;
  }
}
:root[data-theme="dark"]{
  --paper:#0C1222; --surface:#151D31; --sunk:#1B2439;
  --ink:#EEF2FA; --ink-2:#A9B4CB; --line:#29344E; --rule:#1C2640;
  --accent:#93A9FF; --accent-soft:#1F2A4F; --on-accent:#0A1022;
  --haldi:#F4C24B; --haldi-soft:#3A2F10;
  --income:#4FD99A; --expense:#FF8E80; --warn-bg:#3A2E0E; --warn-ink:#F6D58C;
  --shadow:rgba(0,0,0,.5); --scrim:rgba(0,0,0,.6);
  --c1:#6E9BFF; --c2:#F0A35A; --c3:#4CCB8E; --c4:#D88AEC; --c5:#FF8080; --c6:#4FC6D9; --c7:#A79CFF; --c8:#C3CE5A;
  color-scheme:dark;
}
*{box-sizing:border-box}
[hidden]{display:none!important}
html,body{height:100%}
body{margin:0;background:var(--paper);color:var(--ink);font-family:var(--f-body);font-size:18px;line-height:1.45}
button,input,select,textarea{font:inherit;color:inherit}
button{cursor:pointer}
:focus-visible{outline:3px solid var(--haldi);outline-offset:2px}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.num{font-variant-numeric:tabular-nums}
h1,h2,h3{text-wrap:balance}

/* ---------- shell ---------- */
.shell{display:grid;grid-template-columns:minmax(0,1fr);min-height:100%}
.side{display:none}
.content{min-width:0;display:flex;flex-direction:column}
.topbar{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:16px 16px 6px}
.topbar .t-left{display:flex;flex-direction:column;min-width:0}
.topbar small{font-size:14px;font-weight:500;color:var(--ink-2)}
.topbar h1{margin:0;font-family:var(--f-display);font-weight:700;font-size:26px;line-height:1.1}
.guide-btn{flex:none;display:inline-flex;align-items:center;gap:8px;border:1.5px solid var(--line);background:var(--surface);border-radius:999px;padding:8px 14px;font-size:15px;font-weight:700;min-height:44px}
.guide-btn svg{width:20px;height:20px}
main{padding:8px 16px calc(120px + env(safe-area-inset-bottom,0px));display:flex;flex-direction:column;gap:24px;width:100%;max-width:1180px}
main h2{font-family:var(--f-display);font-size:22px;line-height:1.1;margin:0;font-weight:700}
.sec{display:flex;flex-direction:column;gap:10px;min-width:0}
.sec-head{display:flex;justify-content:space-between;align-items:baseline;gap:8px}
.link{border:0;background:none;color:var(--accent);font-weight:700;font-size:16px;padding:6px 2px;min-height:40px}

/* bottom tab bar (phones) */
.tabbar{position:fixed;left:0;right:0;bottom:0;z-index:20;display:grid;grid-template-columns:repeat(5,1fr);align-items:end;background:var(--surface);border-top:1px solid var(--line);
  padding:4px calc(6px + env(safe-area-inset-right,0px)) calc(10px + env(safe-area-inset-bottom,0px)) calc(6px + env(safe-area-inset-left,0px))}
.tab{border:0;background:none;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:3px;font-size:13px;font-weight:600;color:var(--ink-2);min-height:60px;border-radius:14px;padding:4px 0}
.tab svg{width:26px;height:26px}
.tab[aria-current="page"]{color:var(--accent)}
.tab[aria-current="page"] .tab-ico{background:var(--accent-soft)}
.tab-ico{display:grid;place-items:center;width:52px;height:32px;border-radius:999px}
.tab-speak{color:var(--ink);font-weight:700}
.tab-speak .orb{width:74px;height:74px;border-radius:50%;background:var(--accent);color:var(--on-accent);display:grid;place-items:center;margin-top:-36px;box-shadow:0 0 0 6px var(--surface)}
.tab-speak .orb svg{width:34px;height:34px}

/* sidebar (desktop) */
.brand{font-family:var(--f-display);font-weight:800;font-size:34px;line-height:1}
.brand span{color:var(--accent)}
.brand small{display:block;font-family:var(--f-body);font-size:14px;font-weight:600;color:var(--ink-2);margin-top:4px}
.side-speak{display:flex;align-items:center;gap:12px;width:100%;text-align:left;border:0;background:var(--accent);color:var(--on-accent);border-radius:18px;padding:14px;min-height:72px}
.side-speak .mic{flex:none;width:46px;height:46px;border-radius:50%;background:var(--on-accent);color:var(--accent);display:grid;place-items:center}
.side-speak .mic svg{width:26px;height:26px}
.side-speak strong{display:block;font-size:19px;line-height:1.2}
.side-speak em{display:block;font-style:normal;font-size:13.5px;opacity:.85;line-height:1.3}
.side-nav{display:flex;flex-direction:column;gap:4px}
.side-nav button{display:flex;align-items:center;gap:12px;border:0;background:none;border-radius:12px;padding:10px 12px;font-size:17px;font-weight:600;color:var(--ink-2);min-height:50px;text-align:left}
.side-nav button svg{width:22px;height:22px}
.side-nav button:hover{background:var(--sunk);color:var(--ink)}
.side-nav button[aria-current="page"]{background:var(--accent-soft);color:var(--accent)}
.side-foot{margin-top:auto;display:flex;flex-direction:column;gap:10px}

@media (min-width:900px){
  .shell{grid-template-columns:268px minmax(0,1fr)}
  .side{display:flex;flex-direction:column;gap:24px;position:sticky;top:0;height:100vh;height:100dvh;overflow-y:auto;padding:28px 18px 22px;border-right:1px solid var(--line);background:var(--surface)}
  .tabbar{display:none}
  .topbar{padding:30px 40px 10px}
  .topbar h1{font-size:34px}
  main{padding:10px 40px 56px}
  .topbar .guide-btn.m-only{display:none}
}

/* segmented control */
.seg{display:flex;background:var(--sunk);border-radius:14px;padding:4px;gap:4px}
.seg button{flex:1;border:0;background:none;border-radius:10px;padding:9px 12px;font-size:16px;font-weight:600;color:var(--ink-2);min-height:44px;white-space:nowrap}
.seg button[aria-pressed="true"]{background:var(--surface);color:var(--ink);box-shadow:0 1px 2px var(--shadow)}
.seg button:disabled{opacity:.45;cursor:not-allowed}

/* home */
.home-grid{display:grid;gap:24px;grid-template-columns:minmax(0,1fr)}
.home-col{display:flex;flex-direction:column;gap:24px;min-width:0}
@media (min-width:1100px){ .home-grid{grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:40px;align-items:start} }
.say-cta{display:flex;align-items:center;gap:14px;width:100%;text-align:left;border:2px solid var(--accent);background:var(--accent-soft);border-radius:20px;padding:14px 16px;min-height:76px}
.say-cta .mic{flex:none;width:52px;height:52px;border-radius:50%;background:var(--accent);color:var(--on-accent);display:grid;place-items:center}
.say-cta .mic svg{width:28px;height:28px}
.say-cta strong{display:block;font-size:19px;line-height:1.2}
.say-cta em{display:block;font-style:normal;color:var(--ink-2);font-size:15px;line-height:1.35;margin-top:2px}
@media (min-width:900px){ .say-cta{display:none} }
.summary{display:flex;flex-direction:column;gap:14px}
.home-grid>.span{grid-column:1/-1}
.home-period .seg{max-width:460px}
.range-line{margin:0;color:var(--ink-2);font-size:15px;font-weight:600}
.filter-bar{display:grid;gap:12px;grid-template-columns:repeat(2,minmax(0,1fr));background:var(--surface);border:1px solid var(--line);border-radius:18px;padding:14px}
.filter-bar .field:first-child{grid-column:1/-1}
.filter-bar .field>label{font-size:14px;color:var(--ink-2)}
.filter-bar .text-in{min-height:48px;padding:9px 12px;font-size:16px}
.filter-bar .select-wrap select{padding-right:40px}
.filter-bar .clear{grid-column:1/-1;justify-self:start}
@media (min-width:700px){ .filter-bar{grid-template-columns:repeat(3,minmax(0,1fr))} .filter-bar .field:first-child{grid-column:auto} }
/* spend share tables */
.tbl-wrap{background:var(--surface);border:1px solid var(--line);border-radius:18px;overflow-x:auto}
.spend{width:100%;border-collapse:collapse;font-size:16px}
.spend th,.spend td{padding:11px 14px;border-top:1px solid var(--rule);text-align:left;vertical-align:middle}
.spend thead th{border-top:0;font-size:12.5px;font-weight:700;color:var(--ink-2);text-transform:uppercase;letter-spacing:.05em;white-space:nowrap}
.spend tbody th{font-weight:600}
.spend .r{text-align:right;white-space:nowrap}
.cell-name{display:flex;align-items:center;gap:8px;min-width:0}
.cell-name .dot{width:10px;height:10px}
.share{display:inline-flex;align-items:center;justify-content:flex-end;gap:8px}
.share b{min-width:38px;text-align:right}
.share-bar{width:64px;height:8px;background:var(--sunk);border-radius:999px;overflow:hidden;flex:none}
.share-bar i{display:block;height:100%;background:var(--dot);border-radius:999px}
.spend tfoot th,.spend tfoot td{font-weight:800;border-top:2px solid var(--line)}
@media (max-width:440px){ .spend th,.spend td{padding:10px 10px} .share-bar{width:34px} }
.sum-main{display:flex;flex-direction:column}
.sum-main .label{font-size:16px;color:var(--ink-2);font-weight:600}
.big{font-family:var(--f-display);font-weight:800;font-size:52px;line-height:1.05;letter-spacing:-.01em}
.sum-row{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.sum-row div,.totals div{background:var(--surface);border:1px solid var(--line);border-radius:16px;padding:12px 14px;display:flex;flex-direction:column;min-width:0}
.sum-row span,.totals span{font-size:15px;color:var(--ink-2);font-weight:600}
.sum-row b{font-family:var(--f-display);font-size:26px;line-height:1.15;font-weight:700}
.pos{color:var(--income)} .neg{color:var(--expense)}
.acc-list,.tx-list{list-style:none;margin:0;padding:0;display:flex;flex-direction:column}
.acc-list{background:var(--surface);border:1px solid var(--line);border-radius:18px;overflow:hidden}
.acc-list li{border-top:1px solid var(--rule)}
.acc-list li:first-child{border-top:0}
.acc-row{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:14px 16px;width:100%;border:0;background:none;text-align:left;min-height:66px}
button.acc-row:hover{background:var(--sunk)}
.acc-name{display:flex;flex-direction:column;line-height:1.25;min-width:0}
.acc-name b{font-size:18px;overflow-wrap:anywhere}
.acc-name small{font-size:14px;color:var(--ink-2)}
.acc-right{display:flex;align-items:center;gap:10px;flex:none}
.acc-right>svg{width:20px;height:20px;color:var(--ink-2)}
.acc-bal{font-family:var(--f-display);font-weight:700;font-size:22px;text-align:right;line-height:1.15}
.acc-bal small{display:block;font-family:var(--f-body);font-size:13px;font-weight:600;color:var(--expense)}
.tag{display:inline-block;padding:1px 8px;border-radius:999px;font-size:12.5px;font-weight:700;background:var(--sunk);color:var(--ink-2);vertical-align:2px;margin-left:6px}
.tag.ok{background:var(--accent-soft);color:var(--accent)}
.tag.bad{background:var(--warn-bg);color:var(--warn-ink)}

/* transaction rows — ledger style with a notebook margin rule */
.tx-list{border-left:2px solid var(--haldi);margin-left:4px}
.tx{display:grid;grid-template-columns:12px minmax(0,1fr) auto;align-items:center;gap:12px;width:100%;border:0;background:none;text-align:left;padding:12px 6px 12px 14px;border-bottom:1px dashed var(--line);min-height:64px}
.tx:hover{background:var(--sunk)}
.dot{width:12px;height:12px;border-radius:50%;background:var(--dot);display:inline-block;flex:none}
.tx-main{display:flex;flex-direction:column;min-width:0;line-height:1.3}
.tx-main b{font-size:18px}
.tx-main small{font-size:14px;color:var(--ink-2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.amt{font-family:var(--f-display);font-weight:700;font-size:21px;white-space:nowrap}
.day-head{display:flex;justify-content:space-between;align-items:baseline;padding:16px 0 4px;font-weight:700;font-size:16px}
.day-head span:last-child{color:var(--ink-2);font-weight:600;font-size:15px}
.entries-wrap{max-width:900px;display:flex;flex-direction:column;gap:16px}
.filters{display:flex;flex-wrap:wrap;gap:10px}
.filters .seg{flex:1 1 300px}
.totals{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
.totals span{font-size:13px}
.totals b{font-family:var(--f-display);font-size:20px;line-height:1.15}
.empty{color:var(--ink-2);font-size:16px;padding:12px 0;margin:0}

/* forms */
.form{display:flex;flex-direction:column;gap:18px;max-width:680px}
.form-grid{display:grid;gap:18px;grid-template-columns:minmax(0,1fr)}
@media (min-width:700px){ .form-grid{grid-template-columns:minmax(0,1fr) minmax(0,1fr)} }
.field{display:flex;flex-direction:column;gap:6px;border:0;margin:0;padding:0;min-width:0}
.field>label{font-weight:700;font-size:16px}
.field small{color:var(--ink-2);font-weight:500;font-size:14.5px}
.amount-in{display:flex;align-items:center;background:var(--surface);border:2px solid var(--line);border-radius:16px;padding:0 14px}
.amount-in:focus-within{border-color:var(--accent)}
.amount-in span{font-family:var(--f-display);font-size:34px;font-weight:700;color:var(--ink-2)}
.amount-in input{border:0;background:none;font-family:var(--f-display);font-size:38px;font-weight:700;width:100%;padding:8px;min-width:0}
.amount-in input:focus{outline:none}
.text-in{background:var(--surface);border:2px solid var(--line);border-radius:14px;padding:12px 14px;font-size:18px;min-height:56px;width:100%}
.text-in:focus{border-color:var(--accent);outline:none}
.select-wrap{position:relative}
.select-wrap select{appearance:none;-webkit-appearance:none;padding-right:48px;cursor:pointer}
.select-wrap::after{content:"";position:absolute;right:20px;top:50%;width:10px;height:10px;border-right:2.5px solid var(--ink-2);border-bottom:2.5px solid var(--ink-2);transform:translateY(-70%) rotate(45deg);pointer-events:none}
.check{display:flex;align-items:center;gap:12px;font-weight:600;font-size:17px;min-height:48px;cursor:pointer}
.check input{width:24px;height:24px;accent-color:var(--accent);flex:none}
.err{color:var(--expense);font-weight:600;font-size:15px;margin:0}
.btn{border:0;border-radius:16px;min-height:60px;padding:12px 20px;font-size:19px;font-weight:700;display:inline-flex;align-items:center;justify-content:center;gap:10px}
.btn svg{width:24px;height:24px}
.btn-primary{background:var(--accent);color:var(--on-accent)}
.btn-ghost{background:var(--surface);border:2px solid var(--line);color:var(--ink)}
.btn-danger{background:var(--surface);border:2px solid var(--expense);color:var(--expense)}
.btn-row{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.callout{background:var(--sunk);border-radius:14px;padding:12px 14px;font-size:15.5px;color:var(--ink-2);line-height:1.45;margin:0}

/* settings */
.set-grid{display:grid;gap:16px;grid-template-columns:minmax(0,1fr);align-items:start}
@media (min-width:1000px){ .set-grid{grid-template-columns:minmax(0,1fr) minmax(0,1fr)} }
.set-card{background:var(--surface);border:1px solid var(--line);border-radius:18px;padding:18px;display:flex;flex-direction:column;gap:12px;min-width:0}
.set-card h3{margin:0;font-size:18px}
.set-card p{margin:0;font-size:15px;color:var(--ink-2);line-height:1.5}
.switch{display:flex;align-items:center;justify-content:space-between;gap:12px;font-weight:600}
.switch input{appearance:none;width:56px;height:32px;border-radius:999px;background:var(--line);position:relative;flex:none;cursor:pointer;transition:background .2s}
.switch input::after{content:"";position:absolute;top:4px;left:4px;width:24px;height:24px;border-radius:50%;background:var(--surface);transition:transform .2s}
.switch input:checked{background:var(--accent)}
.switch input:checked::after{transform:translateX(24px)}
.log-wrap{overflow-x:auto}
.log{width:100%;border-collapse:collapse;font-size:14px}
.log th,.log td{text-align:left;padding:7px 6px;border-bottom:1px solid var(--rule);white-space:nowrap}
.log th{color:var(--ink-2);font-weight:600;font-size:12.5px;text-transform:uppercase;letter-spacing:.05em}
.wide{grid-column:1/-1}

/* toast */
.toast{position:fixed;left:50%;transform:translateX(-50%);bottom:calc(104px + env(safe-area-inset-bottom,0px));width:max-content;max-width:calc(100% - 32px);background:var(--ink);color:var(--paper);border-radius:14px;padding:14px 18px;font-weight:600;font-size:17px;z-index:60;display:flex;align-items:center;gap:10px}
.toast svg{width:22px;height:22px;flex:none}
@media (min-width:900px){ .toast{bottom:32px} }

/* ---------- overlays ---------- */
.scrim{position:fixed;inset:0;background:var(--scrim);z-index:35;opacity:0;visibility:hidden;transition:opacity .25s,visibility 0s .25s}
.scrim.on{opacity:1;visibility:visible;transition:opacity .25s}

/* voice panel: full-screen sheet on phones, right drawer on desktop */
.ai{position:fixed;inset:0;z-index:40;background:var(--paper);display:flex;flex-direction:column;transform:translateY(100%);visibility:hidden;transition:transform .3s ease,visibility 0s .3s}
.ai.open{transform:none;visibility:visible;transition:transform .3s ease}
@media (min-width:900px){
  .ai{left:auto;width:480px;border-left:1px solid var(--line);transform:translateX(100%);box-shadow:-20px 0 50px -30px var(--shadow)}
}
.ai-head{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:calc(14px + env(safe-area-inset-top,0px)) calc(14px + env(safe-area-inset-right,0px)) 10px calc(18px + env(safe-area-inset-left,0px));border-bottom:1px solid var(--line)}
.ai-title{display:flex;flex-direction:column;line-height:1.2;min-width:0}
.ai-title b{font-family:var(--f-display);font-size:22px}
.engine{font-size:13px;color:var(--ink-2);font-weight:600;display:flex;align-items:center;gap:6px}
.engine i{width:8px;height:8px;border-radius:50%;background:var(--haldi);display:inline-block}
.icon-btn{border:2px solid var(--line);background:var(--surface);border-radius:50%;width:52px;height:52px;display:grid;place-items:center;flex:none}
.icon-btn svg{width:24px;height:24px}
.convo{flex:1;overflow-y:auto;padding:16px calc(16px + env(safe-area-inset-right,0px)) 8px calc(16px + env(safe-area-inset-left,0px));display:flex;flex-direction:column;gap:12px;min-height:0}
.msg{max-width:88%;padding:12px 14px;border-radius:18px;font-size:18px;line-height:1.4}
.msg.user{align-self:flex-end;background:var(--accent);color:var(--on-accent);border-bottom-right-radius:6px}
.msg.user small{display:block;font-size:12.5px;opacity:.8;margin-bottom:2px;font-weight:600}
.msg.bot{align-self:flex-start;background:var(--surface);border:1px solid var(--line);border-bottom-left-radius:6px;display:flex;gap:10px;align-items:flex-start}
.msg.bot .txt{flex:1;min-width:0}
.replay{border:0;background:var(--sunk);border-radius:50%;width:36px;height:36px;display:grid;place-items:center;flex:none;color:var(--ink-2)}
.replay svg{width:18px;height:18px}
.opts{display:flex;flex-wrap:wrap;gap:8px;padding-left:4px}
.chip{border:2px solid var(--line);background:var(--surface);border-radius:999px;padding:9px 16px;font-size:17px;font-weight:600;min-height:48px;display:inline-flex;align-items:center;gap:8px}
.chip:disabled{opacity:.5;cursor:default}
.card{background:var(--surface);border:2px solid var(--ink);border-radius:22px;padding:16px;display:flex;flex-direction:column;gap:12px}
.card.done{border-color:var(--line);opacity:.72}
.card-top{display:flex;justify-content:space-between;align-items:center;gap:8px}
.pill{font-size:14px;font-weight:700;padding:4px 12px;border-radius:999px;background:var(--sunk)}
.pill.exp{color:var(--expense)} .pill.inc{color:var(--income)}
.card-state{font-size:14px;font-weight:700;color:var(--ink-2);display:flex;align-items:center;gap:6px}
.card-state svg{width:18px;height:18px}
.card-amt{font-family:var(--f-display);font-size:50px;font-weight:800;line-height:1}
.card-words{font-size:15px;color:var(--ink-2);margin-top:4px}
.card dl{margin:0;display:grid;grid-template-columns:auto minmax(0,1fr);gap:6px 14px;font-size:17px}
.card dt{color:var(--ink-2);font-weight:600}
.card dd{margin:0;font-weight:700;min-width:0}
.warn{background:var(--warn-bg);color:var(--warn-ink);border-radius:12px;padding:10px 12px;font-size:15px;font-weight:600;display:flex;gap:8px;align-items:flex-start;line-height:1.4}
.warn svg{width:20px;height:20px;flex:none;margin-top:1px}
.card-hint{font-size:14px;color:var(--ink-2);margin:0}
.saved-row{align-self:stretch;display:flex;align-items:center;gap:12px;background:var(--accent-soft);border-radius:16px;padding:10px 12px}
.saved-row .ok{width:36px;height:36px;border-radius:50%;background:var(--income);color:var(--surface);display:grid;place-items:center;flex:none}
.saved-row .ok svg{width:20px;height:20px}
.saved-row .txt{flex:1;font-weight:700;font-size:17px;min-width:0}
.saved-row .txt small{display:block;font-weight:500;font-size:14px;color:var(--ink-2)}
.undo-btn{border:2px solid var(--ink);background:var(--surface);border-radius:999px;padding:8px 14px;font-weight:700;font-size:16px;display:inline-flex;align-items:center;gap:6px;min-height:48px}
.undo-btn svg{width:18px;height:18px}
.answer{background:var(--surface);border:1px solid var(--line);border-radius:20px;padding:16px;display:flex;flex-direction:column;gap:10px}
.answer .label{font-size:15px;font-weight:600;color:var(--ink-2)}
.answer .big{font-size:44px}
.bars{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:8px}
.bars li{display:grid;grid-template-columns:96px minmax(0,1fr) auto;align-items:center;gap:10px;font-size:15px}
.bars .name{font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.bars .track{height:12px;background:var(--sunk);border-radius:999px;overflow:hidden}
.bars .fill{display:block;height:100%;border-radius:999px;background:var(--dot)}
.bars .val{font-weight:700}
.ai-foot{border-top:1px solid var(--line);background:var(--surface);padding:12px calc(14px + env(safe-area-inset-right,0px)) calc(14px + env(safe-area-inset-bottom,0px)) calc(14px + env(safe-area-inset-left,0px));display:flex;flex-direction:column;gap:10px}
.state-line{display:flex;align-items:center;justify-content:center;gap:8px;font-weight:700;font-size:16px;color:var(--ink-2);min-height:24px}
.state-line i{width:10px;height:10px;border-radius:50%;background:var(--line)}
.state-line[data-s="listening"] i{background:var(--haldi);animation:blink 1s infinite}
.state-line[data-s="thinking"] i{background:var(--accent);animation:blink .6s infinite}
.state-line[data-s="speaking"] i{background:var(--income);animation:blink .8s infinite}
@keyframes blink{50%{opacity:.25}}
.input-row{display:flex;align-items:flex-end;gap:10px}
.mic-big{position:relative;flex:none;width:72px;height:72px;border-radius:50%;border:0;background:var(--accent);color:var(--on-accent);display:grid;place-items:center}
.mic-big svg{width:34px;height:34px}
.mic-big.on{background:var(--haldi);color:var(--ink)}
.mic-big.on::before{content:"";position:absolute;inset:-8px;border-radius:50%;border:4px solid var(--haldi);animation:ring 1.3s ease-out infinite}
@keyframes ring{from{transform:scale(.9);opacity:1}to{transform:scale(1.25);opacity:0}}
.box{flex:1;display:flex;flex-direction:column;gap:6px;min-width:0}
.box-wrap{position:relative}
.box textarea{resize:none;width:100%;min-height:72px;max-height:120px;border:2px solid var(--line);border-radius:18px;padding:10px 54px 10px 14px;font-size:18px;line-height:1.35;background:var(--paper)}
.box textarea:focus{outline:none;border-color:var(--accent)}
.send{position:absolute;right:8px;bottom:8px;width:44px;height:44px;border-radius:50%;border:0;background:var(--ink);color:var(--paper);display:grid;place-items:center}
.send svg{width:20px;height:20px}
.pause-bar{height:4px;border-radius:999px;background:var(--sunk);overflow:hidden;visibility:hidden}
.pause-bar.on{visibility:visible}
.pause-bar i{display:block;height:100%;width:0;background:var(--accent)}
.pause-bar.on i{animation:fillbar 2s linear forwards}
@keyframes fillbar{to{width:100%}}
.foot-row{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
.foot-row .seg{flex:none;width:210px}
.foot-row .seg button{font-size:15px;min-height:40px;padding:6px}
.pause-label{font-size:13px;color:var(--ink-2);font-weight:600}
.try-label{font-size:12.5px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--ink-2)}
.try{display:flex;gap:8px;overflow-x:auto;padding-bottom:2px;scrollbar-width:none}
.try::-webkit-scrollbar{display:none}
.try button{flex:none;border:1px dashed var(--ink-2);background:none;border-radius:999px;padding:7px 12px;font-size:14.5px;font-weight:600;white-space:nowrap}

/* prototype guide drawer (left) */
.guide{position:fixed;top:0;bottom:0;left:0;z-index:50;width:min(390px,92vw);background:var(--surface);border-right:1px solid var(--line);box-shadow:20px 0 50px -30px var(--shadow);overflow-y:auto;
  padding:calc(20px + env(safe-area-inset-top,0px)) 20px calc(24px + env(safe-area-inset-bottom,0px)) calc(20px + env(safe-area-inset-left,0px));display:flex;flex-direction:column;gap:20px;
  transform:translateX(-100%);visibility:hidden;transition:transform .3s ease,visibility 0s .3s}
.guide.open{transform:none;visibility:visible;transition:transform .3s ease}
.guide-head{display:flex;justify-content:space-between;align-items:flex-start;gap:12px}
.eyebrow{font-size:12px;font-weight:700;letter-spacing:.12em;text-transform:uppercase;color:var(--ink-2)}
.guide-head b{display:block;font-family:var(--f-display);font-size:28px;line-height:1.1;margin-top:4px}
.guide p{margin:0;color:var(--ink-2);font-size:15px;line-height:1.55}
.g-group{display:flex;flex-direction:column;gap:8px}
.g-group h2{font-size:12px;font-weight:700;letter-spacing:.1em;text-transform:uppercase;color:var(--ink-2);margin:0}
.g-list{display:flex;flex-wrap:wrap;gap:6px}
.g-btn{border:1px solid var(--line);background:var(--paper);border-radius:999px;padding:7px 13px;font-size:14px;font-weight:600;line-height:1.2}
.g-btn:hover{border-color:var(--accent)}
.g-btn[aria-pressed="true"]{background:var(--accent);border-color:var(--accent);color:var(--on-accent)}
.g-notes{background:var(--paper);border:1px solid var(--line);border-radius:16px;padding:16px 18px;display:flex;flex-direction:column;gap:8px}
.g-notes h3{margin:0;font-family:var(--f-display);font-size:22px;line-height:1.15}
.g-notes ul{margin:0;padding-left:18px;display:flex;flex-direction:column;gap:6px;font-size:14.5px;line-height:1.5}
.g-foot{font-size:13px!important}
.g-foot code{background:var(--sunk);padding:1px 5px;border-radius:5px;font-size:12.5px}

@media (prefers-reduced-motion: reduce){
  .ai,.ai.open,.guide,.guide.open,.scrim{transition:none}
  .mic-big.on::before,.state-line i,.pause-bar.on i{animation:none}
  .pause-bar.on i{width:100%}
}
</style>

<div class="shell">
  <aside class="side" aria-label="Main">
    <div class="brand">Vox<span>pense</span><small id="side-book"></small></div>
    <button type="button" class="side-speak" data-act="open-ai" id="side-speak"></button>
    <nav class="side-nav" id="side-nav"></nav>
    <div class="side-foot">
      <button type="button" class="guide-btn" data-act="guide"></button>
    </div>
  </aside>

  <div class="content">
    <header class="topbar">
      <div class="t-left"><small id="greet"></small><h1 id="page-title"></h1></div>
      <button type="button" class="guide-btn m-only" data-act="guide"></button>
    </header>
    <main id="main" tabindex="-1"></main>
  </div>
</div>

<nav class="tabbar" id="tabbar" aria-label="Main"></nav>
<div class="toast" id="toast" role="status" hidden></div>
<div class="scrim" id="scrim"></div>

<section class="ai" id="ai" role="dialog" aria-modal="true" aria-labelledby="ai-title">
  <header class="ai-head">
    <div class="ai-title"><b id="ai-title">Voxpense</b><span class="engine"><i></i><span id="engine"></span></span></div>
    <button type="button" class="icon-btn" id="ai-close"></button>
  </header>
  <div class="convo" id="convo"></div>
  <div class="ai-foot">
    <div class="state-line" id="state-line" data-s="ready"><i></i><span id="state-text"></span></div>
    <div class="input-row">
      <button type="button" class="mic-big" id="mic"></button>
      <div class="box">
        <div class="box-wrap">
          <label for="ai-input" class="sr" id="ai-input-label"></label>
          <textarea id="ai-input" rows="2"></textarea>
          <button type="button" class="send" id="send"></button>
        </div>
        <div class="pause-bar" id="pause-bar"><i></i></div>
      </div>
    </div>
    <div class="foot-row">
      <div class="seg" role="group" id="mode-seg"></div>
      <span class="pause-label" id="pause-label"></span>
    </div>
    <span class="try-label" id="try-label"></span>
    <div class="try" id="try"></div>
  </div>
</section>

<aside class="guide" id="guide" aria-label="Prototype guide">
  <div class="guide-head">
    <div><span class="eyebrow">Round 2 prototype · UI &amp; UX</span><b>Prototype guide</b></div>
    <button type="button" class="icon-btn" id="guide-close" aria-label="Close guide"></button>
  </div>
  <p>Tap any screen or moment to play it in the app. Everything also works by hand: the mic, the text box for Wispr Flow, the forms and settings.</p>
  <div class="g-group"><h2>Screens</h2><div class="g-list" id="g-screens"></div></div>
  <div class="g-group"><h2>Voice loop moments</h2><div class="g-list" id="g-voice"></div></div>
  <section class="g-notes" aria-live="polite">
    <span class="eyebrow">What this moment must do</span>
    <h3 id="g-title"></h3>
    <ul id="g-list"></ul>
  </section>
  <p class="g-foot">Runs on the built-in simple parser, the same fallback the app uses when <code>GEMINI_API_KEY</code> is not set. Replies come from fixed templates and every total is counted from the entries, never written by the AI. Sample data only; changes stay in this browser.</p>
</aside>
<div class="sr" aria-live="assertive" id="live"></div>

<script>
(function(){
'use strict';
const $=(s,r=document)=>r.querySelector(s);
const store={
  get(k,d){try{const v=localStorage.getItem(k);return v==null?d:JSON.parse(v);}catch(e){return d;}},
  set(k,v){try{localStorage.setItem(k,JSON.stringify(v));}catch(e){}}
};
const escH=s=>String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');

/* ---------- icons ---------- */
const svg=p=>`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${p}</svg>`;
const I={
  mic:svg('<path d="M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3z"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>'),
  home:svg('<path d="M3 11.5 12 4l9 7.5"/><path d="M5.5 10v10h13V10"/>'),
  list:svg('<path d="M9 6h12M9 12h12M9 18h12M4 6h.01M4 12h.01M4 18h.01"/>'),
  plus:svg('<path d="M12 5v14M5 12h14"/>'),
  wallet:svg('<rect x="3" y="6" width="18" height="13" rx="2"/><path d="M3 10h18M16 15h2"/>'),
  gear:svg('<path d="M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1"/><circle cx="15" cy="6" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="17" cy="18" r="2"/>'),
  book:svg('<path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2z"/><path d="M4 19V5M8 7h7"/>'),
  close:svg('<path d="M6 6l12 12M18 6 6 18"/>'),
  send:svg('<path d="M4 12 20 4l-6 16-3-7z"/>'),
  speaker:svg('<path d="M4 9v6h4l5 4V5L8 9z"/><path d="M16.5 8.5a5 5 0 0 1 0 7"/>'),
  check:svg('<path d="m5 12.5 4.5 4.5L19 7.5"/>'),
  undo:svg('<path d="M9 14 4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/>'),
  alert:svg('<path d="M12 4 2.5 20h19z"/><path d="M12 10v4M12 17h.01"/>'),
  x:svg('<path d="M7 7l10 10M17 7 7 17"/>'),
  chev:svg('<path d="m9 6 6 6-6 6"/>')
};

/* ---------- reference data (one default book) ---------- */
const ACC_TYPES=['CASH','BANK','DEBIT_CARD','UPI','CREDIT_CARD','LOAN','INVESTMENT','OTHER'];
const TYPE_NAMES={CASH:{en:'Cash',ta:'ரொக்கம்'},BANK:{en:'Bank',ta:'வங்கி'},DEBIT_CARD:{en:'Debit card',ta:'டெபிட் கார்டு'},UPI:{en:'UPI',ta:'UPI'},
  CREDIT_CARD:{en:'Credit card',ta:'கிரெடிட் கார்டு'},LOAN:{en:'Loan',ta:'கடன்'},INVESTMENT:{en:'Investment',ta:'முதலீடு'},OTHER:{en:'Other',ta:'மற்றவை'}};
const OWED=['CREDIT_CARD','LOAN']; // balances shown as money owed
function seedAccounts(){return [
  {id:'cash',type:'CASH',en:'Cash',ta:'ரொக்கம்',opening:6200,baseKeys:['cash','in hand','ரொக்கம்','கையில','காசு','கேஷ்','பணமாக']},
  {id:'bank',type:'BANK',en:'Canara Bank',ta:'கனரா வங்கி',opening:22000,baseKeys:['bank','canara','upi','gpay','google pay','phonepe','paytm','வங்கி','கனரா','பேங்க்','ஜிபே']},
  {id:'card',type:'CREDIT_CARD',en:'HDFC Card',ta:'HDFC கார்டு',opening:-6400,billDay:5,dueDay:25,autopay:false,baseKeys:['card','hdfc','credit','கார்டு','கிரெடிட்']}
];}
const CATS=[
  {id:'food',kind:'EXPENSE',en:'Food',ta:'உணவு',color:'--c2',keys:['lunch','dinner','breakfast','food','tea','coffee','snack','snacks','hotel','meal','tiffin','biryani','சாப்பாடு','உணவு','டீ','காபி','டிபன்']},
  {id:'groceries',kind:'EXPENSE',en:'Groceries',ta:'மளிகை',color:'--c3',keys:['grocery','groceries','rice','oil','dal','provisions','மளிகை','அரிசி','எண்ணெய்']},
  {id:'veg',kind:'EXPENSE',en:'Vegetables',ta:'காய்கறி',color:'--c8',keys:['vegetable','vegetables','veggies','tomato','onion','sabzi','காய்கறி','தக்காளி','வெங்காயம்']},
  {id:'milk',kind:'EXPENSE',en:'Milk',ta:'பால்',color:'--c6',keys:['milk','curd','பால்','தயிர்']},
  {id:'travel',kind:'EXPENSE',en:'Travel',ta:'பயணம்',color:'--c1',keys:['bus','auto','train','taxi','cab','uber','ola','metro','ticket','travel','பஸ்','ஆட்டோ','பயணம்','ரயில்','டிக்கெட்']},
  {id:'petrol',kind:'EXPENSE',en:'Petrol',ta:'பெட்ரோல்',color:'--c7',keys:['petrol','diesel','fuel','பெட்ரோல்','டீசல்']},
  {id:'medicine',kind:'EXPENSE',en:'Medicine',ta:'மருந்து',color:'--c5',keys:['medicine','medicines','tablet','tablets','pharmacy','doctor','hospital','clinic','மருந்து','மாத்திரை','டாக்டர்','மருத்துவ']},
  {id:'bills',kind:'EXPENSE',en:'Bills',ta:'கட்டணங்கள்',color:'--c4',keys:['electricity','current bill','eb bill','bill','recharge','gas','cylinder','wifi','மின்','கரண்ட்','கேஸ்','ரீசார்ஜ்','கட்டணம்','பில்']},
  {id:'other',kind:'EXPENSE',en:'Other',ta:'மற்றவை',color:'--ink-2',keys:['misc','மற்றவை']},
  {id:'pension',kind:'INCOME',en:'Pension',ta:'ஓய்வூதியம்',color:'--c3',keys:['pension','ஓய்வூதியம்','பென்ஷன்']},
  {id:'salary',kind:'INCOME',en:'Salary',ta:'சம்பளம்',color:'--c1',keys:['salary','சம்பளம்']},
  {id:'gift',kind:'INCOME',en:'Gift & other',ta:'அன்பளிப்பு',color:'--c4',keys:['gift','அன்பளிப்பு','பரிசு']}
];
const acc=id=>S.accounts.find(a=>a.id===id);
const cat=id=>CATS.find(c=>c.id===id);

/* ---------- dates & money ---------- */
const today0=()=>{const d=new Date();d.setHours(0,0,0,0);return d;};
const iso=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
const addDays=(d,n)=>{const x=new Date(d);x.setDate(x.getDate()+n);return x;};
const fromISO=s=>{const [y,m,d]=s.split('-').map(Number);return new Date(y,m-1,d);};
const inr=n=>'₹'+Math.round(Math.abs(n)).toLocaleString('en-IN');
const ONES=['','one','two','three','four','five','six','seven','eight','nine','ten','eleven','twelve','thirteen','fourteen','fifteen','sixteen','seventeen','eighteen','nineteen'];
const TENS=['','','twenty','thirty','forty','fifty','sixty','seventy','eighty','ninety'];
function two(n){return n<20?ONES[n]:TENS[Math.floor(n/10)]+(n%10?' '+ONES[n%10]:'');}
function three(n){const h=Math.floor(n/100),r=n%100;return (h?ONES[h]+' hundred'+(r?' ':''):'')+(r?two(r):'');}
/* Indian number words: 150000 -> "one lakh fifty thousand" */
function inWords(n){
  n=Math.round(Math.abs(n)); if(n===0) return 'zero';
  const parts=[]; const cr=Math.floor(n/1e7); n%=1e7; const l=Math.floor(n/1e5); n%=1e5; const th=Math.floor(n/1000); n%=1000;
  if(cr) parts.push(inWords(cr)+' crore'); if(l) parts.push(two(l)+' lakh'); if(th) parts.push(two(th)+' thousand'); if(n) parts.push(three(n));
  return parts.join(' ');
}

/* ---------- i18n: fixed reply templates, never AI-written ---------- */
const T={
en:{book:'Family book',morning:'Good morning',afternoon:'Good afternoon',evening:'Good evening',
home:'Home',entries:'Entries',speak:'Speak',add:'Add',addEntry:'Add entry',accounts:'Accounts',settings:'Settings',guide:'Guide',
sayCta:'Tap and speak',sayExample:'“Lunch, 200 rupees, paid in cash”',sideExample:'Say an entry or ask a question',
today:'Today',week:'This week',month:'This month',all:'All',yesterdayW:'Yesterday',
prevWeek:'Previous week',lastMonth:'Previous month',custom:'Custom dates',period:'Period',from:'From',to:'To',allAccounts:'All accounts',allCats:'All categories',
byCat:'Spending by category',byAcc:'Spending by account',share:'Share',totalW:'Total',noSpend:'No spending for these filters.',clear:'Clear filters',filters:'Filters',noMatch:'No entries for these filters.',p_prevWeek:'last week',
spent:'Spent',income:'Income',net:'Left over',recent:'Recent entries',seeAll:'See all',manage:'Manage',due:'due',
byVoice:'by voice',byForm:'by form',byText:'typed to AI',expense:'Expense',incomeT:'Income',
noEntries:'No entries in this period. Tap Speak to add one.',
addTitle:'Add an entry',editTitle:'Edit entry',amount:'Amount',account:'Account',category:'Category',date:'Date',note:'Note',optional:'optional',chooseCat:'Choose a category',
save:'Save',cancel:'Cancel',del:'Delete',delConfirm:'Tap again to delete',saved:'Saved.',deleted:'Deleted.',needAmount:'Enter an amount above zero.',needCat:'Choose a category.',
addAccount:'Add account',editAccount:'Edit account',accName:'Account name',accNamePh:'For example: SBI Savings',accType:'Account type',
balNow:'Balance now',owedNow:'Amount owed now',opening:'Opening balance',openingOwed:'Opening amount owed',currentBal:'Balance today, after all entries: {amount}.',currentOwed:'Owed today, after all entries: {amount}.',
owedHint:'Enter what you owe as a plain number. Voxpense shows it as money due.',
billDay:'Bill date',dueDay:'Payment due date',notSet:'Not set',dayN:'Day {d}',autopay:'Pays automatically from the bank',makeDefault:'Use as the default account for new entries',defaultTag:'Default',
needName:'Enter an account name.',dupName:'An account with this name already exists in this book.',needBal:'Enter a number. Use 0 if it is empty.',
accInUse:'{n} entries use this account. Delete them or move them to another account first.',lastAcc:'Keep at least one account.',
accSaved:'Account saved.',accDeleted:'Account deleted.',accCount:'{n} accounts',accHelp:'Cash, bank, card, UPI and loan accounts for this book.',deleteAcc:'Delete account',
language:'App language',hindiSoon:'हिन्दी · soon',langHelp:'Changes every label and every spoken reply. You can speak in any language.',
voiceCard:'Voice',readAloud:'Read replies aloud',rate:'Speaking speed',slow:'Slow',normal:'Normal',
voiceFound:'Phone voice: {v}.',voiceMissing:'No {l} voice found on this device. Android: Settings › Text-to-speech › install the language.',voiceNone:'This browser cannot speak replies.',
usage:'Voice usage log',usageEmpty:'Nothing yet. Each voice or typed request is logged here with its mode, language and outcome.',
reset:'Reset sample data',resetDone:'Sample data restored.',sample:'This book holds sample data for testing.',
engine:'Simple parser · Gemini key not set',close:'Close voice panel',
speakNow:'Speak now.',ready:'Ready',listening:'Listening…',thinking:'Understanding…',speaking:'Speaking…',
pause:'Sends 2 s after you stop',modeSpeech:'Speak',modeType:'Type',
phSpeech:'Speak with Wispr Flow, or tap the mic',phType:'Type an entry or a question',inputLabel:'What you said',send:'Send',mic:'Start the microphone',micStop:'Stop the microphone',
trySaying:'Try saying',replay:'Play again',
didntHear:'I didn’t hear anything. Please try again.',didntCatch:'Sorry, I didn’t catch that. Please say it again.',
offerForm:'I still couldn’t understand. You can use the form instead.',openForm:'Open the form',
askAmount:'How much was it?',askAccount:'Which account? {opts}?',askCategory:'What was it for? {opts}?',or:' or ',
confirmQ:'{type}, {amount}, {cat}, {dir} {acc}, {date}. Shall I save?',from:'from',into:'into',
unusualQ:'That’s {amount}. Is that right?',unusualNote:'Much higher than usual. {cat} is usually about {usual}.',
yesSave:'Yes, save',no:'No',cardHint:'Say “yes”, “no”, or a change like “make it 250”.',
savedSay:'Saved. Say undo within 10 seconds to remove it.',undo:'Undo',undoLeft:'{s} s left to undo',undone:'Removed. Nothing was saved.',
cancelled:'Cancelled. Nothing was saved.',stillPending:'Say yes to save, no to cancel, or tell me what to change.',
stSaved:'Saved',stCancelled:'Cancelled',stChanged:'Changed',stRemoved:'Removed',
ansSpent:'You spent {amount} {period}.',ansSpentCat:'You spent {amount} on {cat} {period}.',ansIncome:'You received {amount} {period}.',
ansBal:'{acc} has {amount}.',ansOwe:'{acc} has {amount} due.',ansAllBal:'All accounts together: {amount}.',
lblSpent:'Spent {period}',lblIncome:'Received {period}',lblBal:'Balance',
p_today:'today',p_yesterday:'yesterday',p_week:'this week',p_month:'this month',p_lastMonth:'last month',
d_today:'today',d_yesterday:'yesterday',
micNone:'The mic isn’t available here. Use Wispr Flow or type instead.',micDenied:'Mic permission is blocked. Allow it in the browser, or use Wispr Flow.',
closing:'Closing.'},
ta:{book:'குடும்பக் கணக்கு',morning:'காலை வணக்கம்',afternoon:'மதிய வணக்கம்',evening:'மாலை வணக்கம்',
home:'முகப்பு',entries:'பதிவுகள்',speak:'பேசு',add:'சேர்',addEntry:'பதிவு சேர்',accounts:'கணக்குகள்',settings:'அமைப்பு',guide:'வழிகாட்டி',
sayCta:'அழுத்திப் பேசுங்கள்',sayExample:'“மதியச் சாப்பாடு, 200 ரூபாய், ரொக்கம்”',sideExample:'செலவைச் சொல்லுங்கள் அல்லது கேளுங்கள்',
today:'இன்று',week:'இந்த வாரம்',month:'இந்த மாதம்',all:'அனைத்தும்',yesterdayW:'நேற்று',
prevWeek:'போன வாரம்',lastMonth:'போன மாதம்',custom:'தேர்ந்தெடுத்த தேதிகள்',period:'காலம்',from:'முதல்',to:'வரை',allAccounts:'எல்லாக் கணக்குகளும்',allCats:'எல்லா வகைகளும்',
byCat:'வகை வாரியான செலவு',byAcc:'கணக்கு வாரியான செலவு',share:'பங்கு',totalW:'மொத்தம்',noSpend:'இந்த வடிகட்டிகளுக்குச் செலவு இல்லை.',clear:'வடிகட்டிகளை நீக்கு',filters:'வடிகட்டிகள்',noMatch:'இந்த வடிகட்டிகளுக்குப் பதிவுகள் இல்லை.',p_prevWeek:'போன வாரம்',
spent:'செலவு',income:'வரவு',net:'மீதம்',recent:'சமீபத்திய பதிவுகள்',seeAll:'அனைத்தும்',manage:'நிர்வகி',due:'செலுத்த வேண்டியது',
byVoice:'குரல் மூலம்',byForm:'படிவம் மூலம்',byText:'தட்டச்சு மூலம்',expense:'செலவு',incomeT:'வரவு',
noEntries:'இந்தக் காலத்தில் பதிவுகள் இல்லை. சேர்க்க “பேசு” அழுத்தவும்.',
addTitle:'பதிவு சேர்',editTitle:'பதிவைத் திருத்து',amount:'தொகை',account:'கணக்கு',category:'வகை',date:'தேதி',note:'குறிப்பு',optional:'விருப்பம்',chooseCat:'வகையைத் தேர்ந்தெடுக்கவும்',
save:'சேமி',cancel:'ரத்து',del:'நீக்கு',delConfirm:'நீக்க மீண்டும் அழுத்தவும்',saved:'சேமிக்கப்பட்டது.',deleted:'நீக்கப்பட்டது.',needAmount:'பூஜ்ஜியத்தை விட அதிகமான தொகையை உள்ளிடவும்.',needCat:'ஒரு வகையைத் தேர்ந்தெடுக்கவும்.',
addAccount:'கணக்கு சேர்',editAccount:'கணக்கைத் திருத்து',accName:'கணக்கின் பெயர்',accNamePh:'உதாரணம்: SBI சேமிப்பு',accType:'கணக்கு வகை',
balNow:'தற்போதைய இருப்பு',owedNow:'தற்போது செலுத்த வேண்டியது',opening:'தொடக்க இருப்பு',openingOwed:'தொடக்கத்தில் செலுத்த வேண்டியது',currentBal:'எல்லாப் பதிவுகளுக்கும் பிறகு இன்றைய இருப்பு: {amount}.',currentOwed:'எல்லாப் பதிவுகளுக்கும் பிறகு இன்று செலுத்த வேண்டியது: {amount}.',
owedHint:'செலுத்த வேண்டிய தொகையை சாதாரண எண்ணாக உள்ளிடவும்.',
billDay:'பில் தேதி',dueDay:'செலுத்த வேண்டிய கடைசி தேதி',notSet:'அமைக்கவில்லை',dayN:'{d}ஆம் தேதி',autopay:'வங்கியிலிருந்து தானாகச் செலுத்தப்படும்',makeDefault:'புதிய பதிவுகளுக்கு இயல்புக் கணக்காக வை',defaultTag:'இயல்பு',
needName:'கணக்கின் பெயரை உள்ளிடவும்.',dupName:'இந்தப் பெயரில் ஏற்கனவே ஒரு கணக்கு உள்ளது.',needBal:'எண்ணை உள்ளிடவும். காலியாக இருந்தால் 0.',
accInUse:'{n} பதிவுகள் இந்தக் கணக்கைப் பயன்படுத்துகின்றன. முதலில் அவற்றை நீக்கவும் அல்லது வேறு கணக்குக்கு மாற்றவும்.',lastAcc:'குறைந்தது ஒரு கணக்கு வேண்டும்.',
accSaved:'கணக்கு சேமிக்கப்பட்டது.',accDeleted:'கணக்கு நீக்கப்பட்டது.',accCount:'{n} கணக்குகள்',accHelp:'இந்தக் கணக்குப் புத்தகத்தின் ரொக்கம், வங்கி, கார்டு, UPI, கடன் கணக்குகள்.',deleteAcc:'கணக்கை நீக்கு',
language:'செயலி மொழி',hindiSoon:'हिन्दी · விரைவில்',langHelp:'எல்லா லேபிள்களும் பேசும் பதில்களும் மாறும். நீங்கள் எந்த மொழியிலும் பேசலாம்.',
voiceCard:'குரல்',readAloud:'பதில்களை வாசித்துக் காட்டு',rate:'பேச்சு வேகம்',slow:'மெதுவாக',normal:'இயல்பு',
voiceFound:'தொலைபேசிக் குரல்: {v}.',voiceMissing:'இந்தச் சாதனத்தில் {l} குரல் இல்லை. Android: Settings › Text-to-speech-இல் மொழியை நிறுவவும்.',voiceNone:'இந்த உலாவியால் பதில்களைப் பேச முடியாது.',
usage:'குரல் பயன்பாட்டுப் பதிவு',usageEmpty:'இன்னும் எதுவும் இல்லை. ஒவ்வொரு கோரிக்கையும் இங்கே பதிவாகும்.',
reset:'மாதிரித் தரவை மீட்டமை',resetDone:'மாதிரித் தரவு மீட்டமைக்கப்பட்டது.',sample:'இந்தப் புத்தகத்தில் சோதனைக்கான மாதிரித் தரவு உள்ளது.',
engine:'எளிய பகுப்பான் · Gemini key இல்லை',close:'குரல் பகுதியை மூடு',
speakNow:'இப்போது பேசுங்கள்.',ready:'தயார்',listening:'கேட்கிறேன்…',thinking:'புரிந்துகொள்கிறேன்…',speaking:'பேசுகிறேன்…',
pause:'நிறுத்திய 2 வினாடியில் அனுப்பும்',modeSpeech:'பேச்சு',modeType:'தட்டச்சு',
phSpeech:'Wispr Flow மூலம் பேசுங்கள், அல்லது மைக்கை அழுத்துங்கள்',phType:'செலவையோ கேள்வியையோ தட்டச்சு செய்யுங்கள்',inputLabel:'நீங்கள் சொன்னது',send:'அனுப்பு',mic:'மைக்கைத் தொடங்கு',micStop:'மைக்கை நிறுத்து',
trySaying:'இப்படிச் சொல்லிப் பாருங்கள்',replay:'மீண்டும் கேள்',
didntHear:'எதுவும் கேட்கவில்லை. மீண்டும் முயற்சிக்கவும்.',didntCatch:'மன்னிக்கவும், புரியவில்லை. மீண்டும் சொல்லுங்கள்.',
offerForm:'இன்னும் புரியவில்லை. படிவத்தைப் பயன்படுத்தலாம்.',openForm:'படிவத்தைத் திற',
askAmount:'எவ்வளவு தொகை?',askAccount:'எந்தக் கணக்கு? {opts}?',askCategory:'எதற்காக? {opts}?',or:' அல்லது ',
confirmQ:'{type}, {amount}, {cat}, {acc}, {date}. சேமிக்கவா?',from:'',into:'',
unusualQ:'அது {amount}. சரியா?',unusualNote:'வழக்கத்தை விட மிக அதிகம். {cat} பொதுவாக சுமார் {usual}.',
yesSave:'ஆம், சேமி',no:'வேண்டாம்',cardHint:'“சரி”, “வேண்டாம்”, அல்லது “250 ஆக மாற்று” என்று சொல்லுங்கள்.',
savedSay:'சேமிக்கப்பட்டது. 10 வினாடிக்குள் “அழி” என்று சொன்னால் நீக்கிவிடுவேன்.',undo:'அழி',undoLeft:'அழிக்க {s} வினாடி',undone:'நீக்கப்பட்டது. எதுவும் சேமிக்கப்படவில்லை.',
cancelled:'ரத்து செய்யப்பட்டது. எதுவும் சேமிக்கப்படவில்லை.',stillPending:'சேமிக்க “சரி”, ரத்து செய்ய “வேண்டாம்”, அல்லது என்ன மாற்ற வேண்டும் என்று சொல்லுங்கள்.',
stSaved:'சேமிக்கப்பட்டது',stCancelled:'ரத்து',stChanged:'மாற்றப்பட்டது',stRemoved:'நீக்கப்பட்டது',
ansSpent:'{period} நீங்கள் {amount} செலவு செய்தீர்கள்.',ansSpentCat:'{period} {cat} செலவு {amount}.',ansIncome:'{period} வரவு {amount}.',
ansBal:'{acc} கணக்கில் {amount} உள்ளது.',ansOwe:'{acc} கணக்கில் {amount} செலுத்த வேண்டும்.',ansAllBal:'எல்லாக் கணக்குகளும் சேர்த்து {amount}.',
lblSpent:'{period} செலவு',lblIncome:'{period} வரவு',lblBal:'இருப்பு',
p_today:'இன்று',p_yesterday:'நேற்று',p_week:'இந்த வாரம்',p_month:'இந்த மாதம்',p_lastMonth:'போன மாதம்',
d_today:'இன்று',d_yesterday:'நேற்று',
micNone:'இங்கே மைக் கிடைக்கவில்லை. Wispr Flow அல்லது தட்டச்சு பயன்படுத்தவும்.',micDenied:'மைக் அனுமதி தடுக்கப்பட்டுள்ளது. உலாவியில் அனுமதிக்கவும், அல்லது Wispr Flow பயன்படுத்தவும்.',
closing:'மூடுகிறேன்.'}
};
const t=(k,v={})=>(T[S.lang][k]??T.en[k]??k).replace(/\{(\w+)\}/g,(m,x)=>v[x]??'');
const nm=o=>o?(o[S.lang]||o.en):'';
const sayAmt=n=>S.lang==='ta'?`${Math.round(n)} ரூபாய்`:(Math.round(n)===1?'one rupee':`${inWords(n)} rupees`);
const SAMPLES={
  en:['Lunch 200 rupees, paid in cash','Petrol 500 on the card','How much did we spend this month?','What is my cash balance?','Got pension 25000 in Canara bank','Yesterday I gave two fifty for the bus from cash'],
  ta:['காய்கறி 150 ரூபாய், கையில கொடுத்தேன்','மருந்து இருநூற்று ஐம்பது ரூபாய் கார்டு','இந்த மாதம் எவ்வளவு செலவு?','ரொக்கம் இருப்பு எவ்வளவு?']
};

/* ---------- state ---------- */
function seedTxns(){
  const d=today0();
  const rows=[
    [0,'milk',30,'cash','Morning milk','AI_SPEECH'],[0,'food',20,'cash','Tea','AI_SPEECH'],
    [1,'food',180,'card','Dinner at hotel','AI_SPEECH'],[1,'milk',30,'cash','','FORM'],[1,'travel',40,'cash','Auto to temple','AI_SPEECH'],
    [2,'groceries',1240,'bank','Monthly provisions','FORM'],[2,'milk',30,'cash','','FORM'],
    [3,'medicine',380,'cash','BP tablets','AI_SPEECH'],[3,'milk',30,'cash','','FORM'],
    [4,'petrol',500,'card','','AI_SPEECH'],[4,'milk',30,'cash','','FORM'],[4,'veg',210,'cash','Market','AI_SPEECH'],
    [5,'bills',1860,'bank','Electricity bill','FORM'],[5,'milk',30,'cash','','FORM'],
    [6,'food',240,'cash','Lunch','AI_SPEECH'],[6,'milk',30,'cash','','FORM'],[6,'travel',60,'cash','Bus','AI_TEXT'],
    [7,'groceries',860,'bank','','FORM'],[7,'milk',30,'cash','','FORM'],
    [8,'veg',175,'cash','','AI_SPEECH'],[8,'milk',30,'cash','','FORM'],
    [9,'food',320,'card','Family dinner','AI_SPEECH'],[9,'milk',30,'cash','','FORM'],
    [10,'medicine',120,'cash','','AI_SPEECH'],[10,'milk',30,'cash','','FORM'],[10,'travel',30,'cash','','AI_SPEECH'],
    [11,'petrol',600,'card','','FORM'],[11,'milk',30,'cash','','FORM'],
    [12,'veg',140,'cash','','AI_SPEECH'],[12,'milk',30,'cash','','FORM'],[12,'food',90,'cash','Snacks','AI_TEXT'],
    [13,'groceries',2100,'bank','Rice and oil','FORM'],[13,'milk',30,'cash','','FORM']
  ];
  let id=1;
  const tx=rows.map(r=>({id:id++,type:'EXPENSE',category:r[1],amount:r[2],account:r[3],note:r[4],source:r[5],date:iso(addDays(d,-r[0]))}));
  tx.push({id:id++,type:'INCOME',category:'pension',amount:25000,account:'bank',note:'Monthly pension',source:'FORM',date:iso(new Date(d.getFullYear(),d.getMonth(),1))});
  return tx;
}
const KEY='voxpense.proto.v2';
const saved=store.get(KEY,null);
const S={
  lang:saved?.lang||'en', txns:saved?.txns||seedTxns(), accounts:saved?.accounts||seedAccounts(), defaultAccount:saved?.defaultAccount||'cash', log:saved?.log||[],
  readAloud:saved?.readAloud??true, rate:saved?.rate||1,
  view:'home', period:'month', eAcc:'', eCat:'', cFrom:'', cTo:'', eType:'all', ePeriod:'month',
  form:null, aform:null, delArm:false,
  panel:false, guideOpen:false, mode:'speech', convo:[], stage:'idle', pending:null, req:null, fails:0,
  lastSaved:null, busy:false, listening:false, guide:'home'
};
const persist=()=>store.set(KEY,{lang:S.lang,txns:S.txns,accounts:S.accounts,defaultAccount:S.defaultAccount,log:S.log,readAloud:S.readAloud,rate:S.rate});
const nextId=()=>S.txns.reduce((m,x)=>Math.max(m,x.id),0)+1;
const defAcc=()=>acc(S.defaultAccount)?S.defaultAccount:S.accounts[0].id;

/* ---------- ledger maths (the code calculates, not the AI) ---------- */
function range(p){
  const d=today0(); let a,b=d;
  if(p==='today') a=d;
  else if(p==='yesterday'){a=addDays(d,-1);b=a;}
  else if(p==='week'){a=addDays(d,-((d.getDay()+6)%7));}
  else if(p==='month'){a=new Date(d.getFullYear(),d.getMonth(),1);}
  else if(p==='lastMonth'){a=new Date(d.getFullYear(),d.getMonth()-1,1);b=new Date(d.getFullYear(),d.getMonth(),0);}
  else if(p==='prevWeek'){const mon=addDays(d,-((d.getDay()+6)%7));a=addDays(mon,-7);b=addDays(mon,-1);}
  else if(p==='custom'){const x=S.cFrom||iso(new Date(d.getFullYear(),d.getMonth(),1)), y=S.cTo||iso(d);return x<=y?[x,y]:[y,x];}
  else return ['0000-00-00','9999-99-99'];
  return [iso(a),iso(b)];
}
const inRange=(x,[a,b])=>x.date>=a&&x.date<=b;
function total(type,p,f={}){
  const r=range(p);
  return S.txns.filter(x=>x.type===type&&inRange(x,r)&&(!f.account||x.account===f.account)&&(!f.category||x.category===f.category)).reduce((s,x)=>s+x.amount,0);
}
function balance(id){const a=acc(id);return S.txns.filter(x=>x.account===id).reduce((s,x)=>s+(x.type==='INCOME'?x.amount:-x.amount),a?a.opening:0);}
function usual(catId){const v=S.txns.filter(x=>x.category===catId).map(x=>x.amount).sort((a,b)=>a-b);return v.length?v[Math.floor(v.length/2)]:500;}
function catUsage(kind){const c={};S.txns.forEach(x=>{c[x.category]=(c[x.category]||0)+1;});return CATS.filter(k=>k.kind===kind&&k.id!=='other').sort((a,b)=>(c[b.id]||0)-(c[a.id]||0));}

/* ---------- rule-based understanding (stand-in for Gemini function calling) ---------- */
const norm=s=>' '+s.toLowerCase().replace(/₹/g,' ').replace(/(\d),(?=\d)/g,'$1').replace(/[.,!;:"“”]+/g,' ').replace(/\s+/g,' ').trim()+' ';
const esc=s=>s.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
function hasKey(s,k){
  if(/^[\x00-\x7f]+$/.test(k)) return new RegExp('(^|[^a-z0-9])'+esc(k.toLowerCase())+'([^a-z0-9]|$)').test(s);
  return s.includes(k);
}
const nameWords=n=>{const l=String(n||'').toLowerCase().trim();return l?[l,...l.split(/\s+/).filter(w=>w.length>=3)]:[];};
const accKeys=a=>[...(a.baseKeys||[]),...nameWords(a.en),...(a.ta!==a.en?nameWords(a.ta):[])];
const catKeys=c=>[...c.keys,c.en.toLowerCase(),c.ta];
function matchBest(s,list,keysOf){
  let best=null,key='',len=0;
  for(const it of list){ for(const k of keysOf(it)){ if(k&&hasKey(s,k)&&k.length>len){best=it;key=k;len=k.length;} } }
  return best?{item:best,key}:null;
}
const W={zero:0,one:1,two:2,three:3,four:4,five:5,six:6,seven:7,eight:8,nine:9,ten:10,eleven:11,twelve:12,thirteen:13,fourteen:14,fifteen:15,sixteen:16,seventeen:17,eighteen:18,nineteen:19,twenty:20,thirty:30,forty:40,fifty:50,sixty:60,seventy:70,eighty:80,ninety:90};
const SC={hundred:100,thousand:1000,lakh:1e5,lakhs:1e5,lac:1e5,lacs:1e5,crore:1e7,crores:1e7};
function enWords(s){
  const tk=s.replace(/-/g,' ').split(/[^a-z]+/).filter(Boolean);
  let i=tk.findIndex((w,j)=>w in W||(w==='a'&&tk[j+1] in SC));
  if(i<0) return null;
  let tot=0,cur=0,seen=false,lastUnit=false;
  for(;i<tk.length;i++){
    const w=tk[i];
    if(w in W){const v=W[w];
      if(lastUnit&&cur>0&&cur<10&&v>=10){cur=cur*100+v;lastUnit=false;continue;} // "two fifty" = 250
      cur+=v;lastUnit=v<10;seen=true;continue;}
    if(w==='a'&&tk[i+1] in SC){cur=1;seen=true;continue;}
    if(w==='and'){ if(tk[i+1]==='a'&&tk[i+2]==='half'){cur+=0.5;i+=2;} continue; }
    if(w in SC){const m=SC[w]; if(cur===0) cur=1; if(m===100) cur*=100; else {tot+=cur*m;cur=0;} lastUnit=false;seen=true;continue;}
    break;
  }
  return seen&&(tot+cur)>0?Math.round(tot+cur):null;
}
const TAW={'ஒன்று':1,'ஒரு':1,'இரண்டு':2,'ரெண்டு':2,'மூன்று':3,'நான்கு':4,'ஐந்து':5,'பத்து':10,'இருபது':20,'முப்பது':30,'நாற்பது':40,'ஐம்பது':50,'அறுபது':60,'எழுபது':70,'எண்பது':80,'தொண்ணூறு':90,
  'நூறு':100,'நூற்று':100,'இருநூறு':200,'இருநூற்று':200,'முன்னூறு':300,'முன்னூற்று':300,'நானூறு':400,'நானூற்று':400,'ஐநூறு':500,'ஐநூற்று':500,'அறுநூறு':600,'அறுநூற்று':600,'எழுநூறு':700,'எழுநூற்று':700,'எண்ணூறு':800,'எண்ணூற்று':800,'தொள்ளாயிரம்':900,
  'ஆயிரம்':1000,'ஆயிரத்து':1000,'இரண்டாயிரம்':2000,'ரெண்டாயிரம்':2000,'மூவாயிரம்':3000,'நாலாயிரம்':4000,'ஐயாயிரம்':5000,'பத்தாயிரம்':10000};
function taWords(s){
  let run=0,seen=false;
  for(const w of s.split(/[\s,.]+/)){
    if(w in TAW){const v=TAW[w]; if(v===1000&&run>0&&run<10) run*=1000; else run+=v; seen=true;}
    else if(w==='லட்சம்'&&seen){run=(run||1)*1e5;}
    else if(seen) break;
  }
  return seen&&run>0?run:null;
}
function parseAmount(text){
  const s=norm(text);
  const m=s.match(/(\d+(?:\.\d+)?)\s*(crores?|lakhs?|lacs?|k(?![a-z])|thousand|ஆயிரம்|லட்சம்)?/);
  if(m){let v=parseFloat(m[1]);const sc=m[2]||'';
    if(/crore/.test(sc)) v*=1e7; else if(/lakh|lac|லட்சம்/.test(sc)) v*=1e5; else if(sc) v*=1000;
    return Math.round(v);}
  return enWords(s)??taWords(s);
}
function findDate(s){
  if(hasKey(s,'day before yesterday')||s.includes('நேற்று முன்தினம்')) return iso(addDays(today0(),-2));
  if(hasKey(s,'yesterday')||s.includes('நேற்று')||s.includes('நேத்து')) return iso(addDays(today0(),-1));
  if(hasKey(s,'today')||s.includes('இன்று')||s.includes('இன்னைக்கு')) return iso(today0());
  return null;
}
function findPeriod(s){
  if(hasKey(s,'last month')||hasKey(s,'previous month')||s.includes('போன மாதம்')||s.includes('கடந்த மாதம்')) return 'lastMonth';
  if(hasKey(s,'last week')||hasKey(s,'previous week')||s.includes('போன வாரம்')||s.includes('கடந்த வாரம்')) return 'prevWeek';
  if(hasKey(s,'week')||s.includes('வாரம்')) return 'week';
  if(hasKey(s,'yesterday')||s.includes('நேற்று')) return 'yesterday';
  if(hasKey(s,'today')||s.includes('இன்று')||s.includes('இன்னைக்கு')) return 'today';
  return 'month';
}
const INCOME_WORDS=['received','got','credited','income','வந்தது','கிடைத்தது','வரவு'];
function extractFields(text){
  const s=norm(text);
  const a=matchBest(s,S.accounts,accKeys), c=matchBest(s,CATS,catKeys);
  let type=null;
  if(c) type=c.item.kind; if(INCOME_WORDS.some(k=>hasKey(s,k))) type='INCOME';
  const note=c&&c.key!==c.item.en.toLowerCase()&&c.key!==c.item.ta?c.key.charAt(0).toUpperCase()+c.key.slice(1):'';
  return {amount:parseAmount(text),account:a?a.item.id:null,category:c?c.item.id:null,date:findDate(s),type,note};
}
const isQuestion=s=>/how much|how many|what is|what's|whats|balance|total|left in|do i have|எவ்வளவு|இருப்பு|மொத்தம்|\?/.test(s);
/* Returns the same shape the backend gets from Gemini tool calls. */
function understand(text){
  const s=norm(text);
  if(isQuestion(s)){
    const metric=/balance|left in|do i have|இருப்பு/.test(s)?'balance':(/income|received|earn|pension|salary|வரவு|சம்பளம்|பென்ஷன்|ஓய்வூதியம்/.test(s)?'total_income':'total_expense');
    const a=matchBest(s,S.accounts,accKeys), c=matchBest(s,CATS,catKeys);
    return {tool:'fetch_report',args:{metric,period:findPeriod(s),account_id:a?a.item.id:null,category_id:metric==='total_expense'&&c&&c.item.kind==='EXPENSE'?c.item.id:null}};
  }
  const f=extractFields(text);
  if(f.amount==null&&!f.category&&!f.account) return null;
  return {tool:'create_transaction',args:{type:f.type||'EXPENSE',amount:f.amount,account_id:f.account,category_id:f.category,date:f.date||iso(today0()),note:f.note}};
}
const YES=['yes','yeah','yep','ok','okay','save','save it','sure','correct','right','haan','sari','சரி','ஆம்','ஆமா','ஆமாம்','சேமி','சேமிக்கவும்'];
const NO=['no','nope','cancel','dont','don\'t','nahi','வேண்டாம்','இல்லை','ரத்து'];
const UNDO=['undo','remove it','delete it','அழி','நீக்கு'];
const CLOSE=['close','stop','மூடு'];
const any=(s,list)=>list.some(k=>hasKey(s,k));

/* ---------- speech out ---------- */
let voices=[];
function loadVoices(){ try{ voices=window.speechSynthesis?speechSynthesis.getVoices():[]; }catch(e){ voices=[]; } }
loadVoices(); try{ if(window.speechSynthesis) speechSynthesis.onvoiceschanged=()=>{loadVoices(); if(S.view==='settings') renderView();}; }catch(e){}
const pickVoice=()=>{const want=S.lang==='ta'?'ta':'en-IN';return voices.find(v=>v.lang.replace('_','-').startsWith(want))||(S.lang==='en'?voices.find(v=>v.lang.startsWith('en')):null);};
let stateNow='ready';
function speak(text){
  $('#live').textContent=text;
  if(!S.readAloud||!window.speechSynthesis) return;
  try{
    speechSynthesis.cancel();
    const u=new SpeechSynthesisUtterance(text); u.lang=S.lang==='ta'?'ta-IN':'en-IN'; u.rate=S.rate;
    const v=pickVoice(); if(v) u.voice=v;
    u.onstart=()=>setState('speaking'); u.onend=u.onerror=()=>{ if(stateNow==='speaking') setState('ready'); };
    speechSynthesis.speak(u);
  }catch(e){}
}

/* ---------- views ---------- */
const main=$('#main');
function greet(){const h=new Date().getHours();return t(h<12?'morning':h<17?'afternoon':'evening');}
function pageTitle(){
  return {home:t('book'),entries:t('entries'),add:t(S.form&&S.form.mode==='edit'?'editTitle':'addTitle'),accounts:t('accounts'),account:t(S.aform&&S.aform.mode==='edit'?'editAccount':'addAccount'),settings:t('settings')}[S.view];
}
function navCurrent(){return S.view==='account'?'accounts':S.view;}
function renderChrome(){
  document.documentElement.lang=S.lang==='ta'?'ta':'en';
  $('#greet').textContent=greet(); $('#page-title').textContent=pageTitle(); $('#side-book').textContent=t('book');
  const cur=navCurrent();
  const tabs=[['home',I.home,'home'],['entries',I.list,'entries'],['speak',I.mic,'speak'],['add',I.plus,'add'],['settings',I.gear,'settings']];
  $('#tabbar').innerHTML=tabs.map(([id,ic,k])=>id==='speak'
    ?`<button type="button" class="tab tab-speak" data-act="open-ai"><span class="orb">${ic}</span>${t('speak')}</button>`
    :`<button type="button" class="tab" data-go="${id}" ${cur===id||(id==='settings'&&cur==='accounts')?'aria-current="page"':''}><span class="tab-ico">${ic}</span>${t(k)}</button>`).join('');
  $('#side-speak').innerHTML=`<span class="mic">${I.mic}</span><span><strong>${t('speak')}</strong><em>${t('sideExample')}</em></span>`;
  const nav=[['home',I.home,'home'],['entries',I.list,'entries'],['add',I.plus,'addEntry'],['accounts',I.wallet,'accounts'],['settings',I.gear,'settings']];
  $('#side-nav').innerHTML=nav.map(([id,ic,k])=>`<button type="button" data-go="${id}" ${cur===id?'aria-current="page"':''}>${ic}${t(k)}</button>`).join('');
  document.querySelectorAll('[data-act="guide"]').forEach(b=>{b.innerHTML=`${I.book}<span>${t('guide')}</span>`;b.setAttribute('aria-expanded',String(S.guideOpen));});
  $('#engine').textContent=t('engine');
  $('#ai-close').setAttribute('aria-label',t('close')); $('#ai-close').innerHTML=I.close;
  $('#guide-close').innerHTML=I.close;
  $('#send').setAttribute('aria-label',t('send')); $('#send').innerHTML=I.send;
  $('#ai-input-label').textContent=t('inputLabel');
  $('#mode-seg').innerHTML=`<button type="button" data-mode="speech" aria-pressed="${S.mode==='speech'}">${t('modeSpeech')}</button><button type="button" data-mode="type" aria-pressed="${S.mode==='type'}">${t('modeType')}</button>`;
  $('#ai-input').placeholder=t(S.mode==='speech'?'phSpeech':'phType');
  $('#pause-label').textContent=S.mode==='speech'?t('pause'):'';
  $('#try-label').textContent=t('trySaying');
  const list=[...SAMPLES[S.lang],...SAMPLES[S.lang==='ta'?'en':'ta']];
  $('#try').innerHTML=list.map(x=>`<button type="button" data-try="${escH(x)}">${escH(x)}</button>`).join('');
  renderMic(); setState(stateNow);
}
function srcLabel(s){return s==='FORM'?t('byForm'):s==='AI_TEXT'?t('byText'):t('byVoice');}
const loc=()=>S.lang==='ta'?'ta-IN':'en-IN';
function dayLabel(d){
  const td=iso(today0()), yd=iso(addDays(today0(),-1));
  const f=new Intl.DateTimeFormat(loc(),{day:'numeric',month:'short'}).format(fromISO(d));
  return d===td?`${t('today')} · ${f}`:d===yd?`${t('yesterdayW')} · ${f}`:new Intl.DateTimeFormat(loc(),{weekday:'short',day:'numeric',month:'short'}).format(fromISO(d));
}
const spokenAmt=n=>S.lang==='ta'?Math.round(n)+' ரூபாய்':inWords(n)+' rupees';
function txRow(x){
  const c=cat(x.category), a=acc(x.account), sign=x.type==='INCOME'?'+':'−';
  const meta=[x.note,nm(a),srcLabel(x.source)].filter(Boolean).map(escH).join(' · ');
  const spoken=`${nm(c)}, ${x.type==='INCOME'?t('incomeT'):t('expense')} ${spokenAmt(x.amount)}, ${meta}`;
  return `<li><button type="button" class="tx" data-edit="${x.id}" aria-label="${spoken}"><span class="dot" style="--dot:var(${c?c.color:'--ink-2'})"></span><span class="tx-main"><b>${nm(c)}</b><small>${meta}</small></span><span class="amt num ${x.type==='INCOME'?'pos':'neg'}">${sign}${inr(x.amount)}</span></button></li>`;
}
function periodSeg(cur,key,opts){return `<div class="seg" role="group">${opts.map(p=>`<button type="button" data-${key}="${p}" aria-pressed="${cur===p}">${t(p)}</button>`).join('')}</div>`;}
function accBalHTML(a){const b=balance(a.id);return `<span class="acc-bal num">${b<0?'−':''}${inr(b)}${b<0?`<small>${t('due')}</small>`:''}</span>`;}
function accSub(a){
  const bits=[nm(TYPE_NAMES[a.type])];
  if(a.type==='CREDIT_CARD'&&a.dueDay) bits.push(`${t('dueDay')}: ${t('dayN',{d:a.dueDay})}`);
  return bits.join(' · ');
}
const E_PERIODS=['week','prevWeek','month','lastMonth','all','custom'];
const ACC_COLORS=['--c1','--c2','--c3','--c4','--c5','--c6','--c7','--c8'];
function periodLabel(p){
  if(p!=='custom') return t(p);
  const [a,b]=range('custom'), f=d=>new Intl.DateTimeFormat(loc(),{day:'numeric',month:'short'}).format(fromISO(d));
  return a===b?f(a):`${f(a)} – ${f(b)}`;
}
const pctFmt=p=>p>0&&p<1?'<1%':Math.round(p)+'%';
/* share table: amount and % of total spend, totals counted by code */
function spendTable(id,title,first,rows){
  const live=rows.filter(r=>r.v>0).sort((x,y)=>y.v-x.v), sum=live.reduce((s,r)=>s+r.v,0);
  if(!sum) return `<section class="sec" aria-labelledby="${id}"><h2 id="${id}">${title}</h2><p class="empty">${t('noSpend')}</p></section>`;
  return `<section class="sec" aria-labelledby="${id}"><h2 id="${id}">${title}</h2><div class="tbl-wrap"><table class="spend">
    <thead><tr><th scope="col">${first}</th><th scope="col" class="r">${t('amount')}</th><th scope="col" class="r">${t('share')}</th></tr></thead>
    <tbody>${live.map(r=>{const p=r.v/sum*100;return `<tr><th scope="row"><span class="cell-name"><span class="dot" style="--dot:var(${r.color})"></span>${escH(r.name)}</span></th><td class="r num">${inr(r.v)}</td><td class="r"><span class="share"><b class="num">${pctFmt(p)}</b><span class="share-bar" aria-hidden="true"><i style="width:${p.toFixed(1)}%;--dot:var(${r.color})"></i></span></span></td></tr>`;}).join('')}</tbody>
    <tfoot><tr><th scope="row">${t('totalW')}</th><td class="r num">${inr(sum)}</td><td class="r num">100%</td></tr></tfoot>
  </table></div></section>`;
}
/* Entries filter bar: period (incl. previous week/month, custom dates), account, category */
function filterBar(){
  const opt=(v,l,sel)=>`<option value="${v}"${sel?' selected':''}>${l}</option>`;
  const td=iso(today0()), [cf,ct]=range('custom');
  const catOpts=k=>CATS.filter(c=>c.kind===k).map(c=>opt(c.id,nm(c),S.eCat===c.id)).join('');
  return `<section class="filter-bar" aria-label="${t('filters')}">
    <div class="field"><label for="e-period">${t('period')}</label><div class="select-wrap"><select id="e-period" class="text-in">${E_PERIODS.map(p=>opt(p,t(p),S.ePeriod===p)).join('')}</select></div></div>
    <div class="field"><label for="e-acc">${t('account')}</label><div class="select-wrap"><select id="e-acc" class="text-in">${opt('',t('allAccounts'),!S.eAcc)}${S.accounts.map(a=>opt(a.id,escH(nm(a)),S.eAcc===a.id)).join('')}</select></div></div>
    <div class="field"><label for="e-cat">${t('category')}</label><div class="select-wrap"><select id="e-cat" class="text-in">${opt('',t('allCats'),!S.eCat)}<optgroup label="${t('expense')}">${catOpts('EXPENSE')}</optgroup><optgroup label="${t('incomeT')}">${catOpts('INCOME')}</optgroup></select></div></div>
    ${S.ePeriod==='custom'?`<div class="field"><label for="e-from">${t('from')}</label><input type="date" id="e-from" class="text-in" value="${cf}" max="${td}"></div><div class="field"><label for="e-to">${t('to')}</label><input type="date" id="e-to" class="text-in" value="${ct}" max="${td}"></div>`:''}
    ${S.eAcc||S.eCat?`<button type="button" class="link clear" data-act="clear-filters">${t('clear')}</button>`:''}
  </section>`;
}
function renderHome(){
  if(!['today','week','month'].includes(S.period)) S.period='month';
  const p=S.period, r=range(p);
  const sp=total('EXPENSE',p), inc=total('INCOME',p), pl=periodLabel(p);
  const exp=S.txns.filter(x=>x.type==='EXPENSE'&&inRange(x,r));
  const byCat=CATS.filter(c=>c.kind==='EXPENSE').map(c=>({name:nm(c),color:c.color,v:exp.filter(x=>x.category===c.id).reduce((s,x)=>s+x.amount,0)}));
  const byAcc=S.accounts.map((a,i)=>({name:nm(a),color:ACC_COLORS[i%ACC_COLORS.length],v:exp.filter(x=>x.account===a.id).reduce((s,x)=>s+x.amount,0)}));
  const recent=[...S.txns].sort((a,b)=>b.date.localeCompare(a.date)||b.id-a.id).slice(0,8);
  main.innerHTML=`
  <div class="home-grid">
    <button type="button" class="say-cta span" data-act="open-ai"><span class="mic">${I.mic}</span><span><strong>${t('sayCta')}</strong><em>${t('sayExample')}</em></span></button>
    <div class="span home-period">${periodSeg(p,'period',['today','week','month'])}</div>
    <div class="home-col">
      <section class="summary" aria-label="${t('spent')}">
        <div class="sum-main"><span class="label">${t('spent')} · ${pl}</span><span class="big num" aria-label="${t('spent')} ${pl}: ${spokenAmt(sp)}">${inr(sp)}</span></div>
        <div class="sum-row"><div><span>${t('income')}</span><b class="num pos">${inr(inc)}</b></div><div><span>${t('net')}</span><b class="num">${inc-sp<0?'−':''}${inr(inc-sp)}</b></div></div>
      </section>
      ${spendTable('t-cat',t('byCat'),t('category'),byCat)}
    </div>
    <div class="home-col">
      ${spendTable('t-acc',t('byAcc'),t('account'),byAcc)}
      <section class="sec">
        <div class="sec-head"><h2>${t('accounts')}</h2><button type="button" class="link" data-go="accounts">${t('manage')}</button></div>
        <ul class="acc-list">${S.accounts.map(a=>`<li><div class="acc-row"><span class="acc-name"><b>${escH(nm(a))}</b><small>${accSub(a)}</small></span>${accBalHTML(a)}</div></li>`).join('')}</ul>
      </section>
      <section class="sec" style="gap:6px">
        <div class="sec-head"><h2>${t('recent')}</h2><button type="button" class="link" data-go="entries">${t('seeAll')}</button></div>
        ${recent.length?`<ul class="tx-list">${recent.map(txRow).join('')}</ul>`:`<p class="empty">${t('noMatch')}</p>`}
      </section>
    </div>
  </div>`;
}
function renderEntries(){
  if(S.eAcc&&!acc(S.eAcc)) S.eAcc='';
  if(!E_PERIODS.includes(S.ePeriod)) S.ePeriod='month';
  const r=range(S.ePeriod), filtered=S.eAcc||S.eCat||S.ePeriod==='custom';
  const rows=S.txns.filter(x=>inRange(x,r)&&(S.eType==='all'||x.type===S.eType)&&(!S.eAcc||x.account===S.eAcc)&&(!S.eCat||x.category===S.eCat)).sort((a,b)=>b.date.localeCompare(a.date)||b.id-a.id);
  const sp=rows.filter(x=>x.type==='EXPENSE').reduce((s,x)=>s+x.amount,0), inc=rows.filter(x=>x.type==='INCOME').reduce((s,x)=>s+x.amount,0);
  const groups={}; rows.forEach(x=>{(groups[x.date]=groups[x.date]||[]).push(x);});
  const f=d=>new Intl.DateTimeFormat(loc(),{day:'numeric',month:'short',year:'numeric'}).format(fromISO(d));
  const rangeLine=S.ePeriod==='all'?t('all'):`${t(S.ePeriod)} · ${r[0]===r[1]?f(r[0]):f(r[0])+' – '+f(r[1])}`;
  main.innerHTML=`
  <div class="entries-wrap">
    ${filterBar()}
    <div class="filters">
      <div class="seg" role="group">${[['all','all'],['EXPENSE','expense'],['INCOME','incomeT']].map(([v,k])=>`<button type="button" data-etype="${v}" aria-pressed="${S.eType===v}">${t(k)}</button>`).join('')}</div>
    </div>
    <p class="range-line">${rangeLine}</p>
    <div class="totals"><div><span>${t('income')}</span><b class="num pos">${inr(inc)}</b></div><div><span>${t('spent')}</span><b class="num neg">${inr(sp)}</b></div><div><span>${t('net')}</span><b class="num">${inc-sp<0?'−':''}${inr(inc-sp)}</b></div></div>
    <div>${rows.length?Object.keys(groups).map(d=>{const daySp=groups[d].filter(x=>x.type==='EXPENSE').reduce((s,x)=>s+x.amount,0);
      return `<div class="day-head"><span>${dayLabel(d)}</span><span class="num">${daySp?'−'+inr(daySp):''}</span></div><ul class="tx-list">${groups[d].map(txRow).join('')}</ul>`;}).join(''):`<p class="empty">${t(filtered?'noMatch':'noEntries')}</p>`}</div>
  </div>`;
}

/* entry form: account and category are dropdowns */
function blankForm(){return {mode:'add',id:null,type:'EXPENSE',amount:'',account:defAcc(),category:'',date:iso(today0()),note:'',err:''};}
function renderForm(){
  const f=S.form||(S.form=blankForm());
  const cats=CATS.filter(c=>c.kind===f.type);
  main.innerHTML=`
  <form class="form" id="entry-form" novalidate>
    <div class="seg" role="group"><button type="button" data-ftype="EXPENSE" aria-pressed="${f.type==='EXPENSE'}">${t('expense')}</button><button type="button" data-ftype="INCOME" aria-pressed="${f.type==='INCOME'}">${t('incomeT')}</button></div>
    <div class="field"><label for="f-amount">${t('amount')}</label><div class="amount-in"><span aria-hidden="true">₹</span><input id="f-amount" inputmode="decimal" autocomplete="off" value="${escH(f.amount)}" placeholder="0"></div></div>
    <div class="form-grid">
      <div class="field"><label for="f-acc">${t('account')}</label><div class="select-wrap"><select id="f-acc" class="text-in">${S.accounts.map(a=>`<option value="${a.id}" ${f.account===a.id?'selected':''}>${escH(nm(a))}${nm(a)===nm(TYPE_NAMES[a.type])?'':' · '+nm(TYPE_NAMES[a.type])}</option>`).join('')}</select></div></div>
      <div class="field"><label for="f-cat">${t('category')}</label><div class="select-wrap"><select id="f-cat" class="text-in"><option value="" ${!f.category?'selected':''} disabled>${t('chooseCat')}</option>${cats.map(c=>`<option value="${c.id}" ${f.category===c.id?'selected':''}>${nm(c)}</option>`).join('')}</select></div></div>
      <div class="field"><label for="f-date">${t('date')}</label><input class="text-in" type="date" id="f-date" value="${f.date}" max="${iso(today0())}"></div>
      <div class="field"><label for="f-note">${t('note')} <small>(${t('optional')})</small></label><input class="text-in" id="f-note" value="${escH(f.note)}"></div>
    </div>
    ${f.err?`<p class="err" role="alert">${f.err}</p>`:''}
    <button type="submit" class="btn btn-primary">${I.check}${t('save')}</button>
    ${f.mode==='edit'?`<div class="btn-row"><button type="button" class="btn btn-ghost" data-act="form-cancel">${t('cancel')}</button><button type="button" class="btn btn-danger" data-act="form-delete">${S.delArm?t('delConfirm'):t('del')}</button></div>`:''}
  </form>`;
}
function readForm(){const f=S.form;if(!f) return;const g=id=>document.getElementById(id);
  if(g('f-amount'))f.amount=g('f-amount').value; if(g('f-acc'))f.account=g('f-acc').value; if(g('f-cat'))f.category=g('f-cat').value;
  if(g('f-date'))f.date=g('f-date').value; if(g('f-note'))f.note=g('f-note').value;}

/* accounts */
function renderAccounts(){
  main.innerHTML=`
  <div class="entries-wrap" style="max-width:760px">
    <p class="callout">${t('accHelp')}</p>
    <ul class="acc-list">${S.accounts.map(a=>`<li><button type="button" class="acc-row" data-editacc="${a.id}"><span class="acc-name"><b>${escH(nm(a))}${a.id===defAcc()?`<span class="tag ok">${t('defaultTag')}</span>`:''}</b><small>${accSub(a)}</small></span><span class="acc-right">${accBalHTML(a)}${I.chev}</span></button></li>`).join('')}</ul>
    <button type="button" class="btn btn-primary" data-act="new-acc" style="align-self:flex-start">${I.plus}${t('addAccount')}</button>
  </div>`;
}
function blankAcc(){return {mode:'add',id:null,name:'',type:'BANK',amount:'0',billDay:'',dueDay:'',autopay:false,isDefault:false,err:''};}
function renderAccForm(){
  const f=S.aform||(S.aform=blankAcc());
  const owed=OWED.includes(f.type);
  const days=['',...Array.from({length:28},(_,i)=>String(i+1))];
  const daySel=(id,val)=>`<div class="select-wrap"><select id="${id}" class="text-in">${days.map(d=>`<option value="${d}" ${String(val||'')===d?'selected':''}>${d?t('dayN',{d}):t('notSet')}</option>`).join('')}</select></div>`;
  let cur='';
  if(f.mode==='edit'){const b=balance(f.id);cur=`<p class="callout">${owed?t('currentOwed',{amount:inr(Math.max(0,-b))}):t('currentBal',{amount:(b<0?'−':'')+inr(b)})}</p>`;}
  main.innerHTML=`
  <form class="form" id="acc-form" novalidate>
    <div class="form-grid">
      <div class="field"><label for="a-name">${t('accName')}</label><input class="text-in" id="a-name" value="${escH(f.name)}" placeholder="${t('accNamePh')}" autocomplete="off"></div>
      <div class="field"><label for="a-type">${t('accType')}</label><div class="select-wrap"><select id="a-type" class="text-in">${ACC_TYPES.map(k=>`<option value="${k}" ${f.type===k?'selected':''}>${nm(TYPE_NAMES[k])}</option>`).join('')}</select></div></div>
    </div>
    <div class="field"><label for="a-amount">${f.mode==='edit'?t(owed?'openingOwed':'opening'):t(owed?'owedNow':'balNow')}</label><div class="amount-in"><span aria-hidden="true">₹</span><input id="a-amount" inputmode="decimal" autocomplete="off" value="${escH(f.amount)}"></div>${owed?`<small>${t('owedHint')}</small>`:''}</div>
    ${cur}
    ${f.type==='CREDIT_CARD'?`<div class="form-grid">
      <div class="field"><label for="a-bill">${t('billDay')}</label>${daySel('a-bill',f.billDay)}</div>
      <div class="field"><label for="a-due">${t('dueDay')}</label>${daySel('a-due',f.dueDay)}</div>
    </div>
    <label class="check" for="a-auto"><input type="checkbox" id="a-auto" ${f.autopay?'checked':''}>${t('autopay')}</label>`:''}
    <label class="check" for="a-def"><input type="checkbox" id="a-def" ${f.isDefault?'checked':''}>${t('makeDefault')}</label>
    ${f.err?`<p class="err" role="alert">${f.err}</p>`:''}
    <button type="submit" class="btn btn-primary">${I.check}${t('save')}</button>
    <div class="btn-row"><button type="button" class="btn btn-ghost" data-act="acc-cancel">${t('cancel')}</button>${f.mode==='edit'?`<button type="button" class="btn btn-danger" data-act="acc-delete">${S.delArm?t('delConfirm'):t('deleteAcc')}</button>`:''}</div>
  </form>`;
}
function readAccForm(){const f=S.aform;if(!f) return;const g=id=>document.getElementById(id);
  if(g('a-name'))f.name=g('a-name').value; if(g('a-type'))f.type=g('a-type').value; if(g('a-amount'))f.amount=g('a-amount').value;
  if(g('a-bill'))f.billDay=g('a-bill').value; if(g('a-due'))f.dueDay=g('a-due').value; if(g('a-auto'))f.autopay=g('a-auto').checked; if(g('a-def'))f.isDefault=g('a-def').checked;}
function editAccForm(a){
  const owed=OWED.includes(a.type);
  return {mode:'edit',id:a.id,name:nm(a),type:a.type,amount:String(owed?Math.abs(a.opening):a.opening),billDay:a.billDay?String(a.billDay):'',dueDay:a.dueDay?String(a.dueDay):'',autopay:!!a.autopay,isDefault:a.id===defAcc(),err:''};
}

function renderSettings(){
  const v=pickVoice();
  const voiceMsg=!window.speechSynthesis?t('voiceNone'):v?t('voiceFound',{v:v.name}):t('voiceMissing',{l:S.lang==='ta'?'Tamil':'Indian English'});
  main.innerHTML=`
  <div class="set-grid">
    <div class="set-card"><h3>${t('language')}</h3>
      <div class="seg" role="group"><button type="button" data-lang="ta" aria-pressed="${S.lang==='ta'}" lang="ta">தமிழ்</button><button type="button" data-lang="en" aria-pressed="${S.lang==='en'}">English</button><button type="button" disabled>${t('hindiSoon')}</button></div>
      <p>${t('langHelp')}</p>
    </div>
    <div class="set-card"><h3>${t('voiceCard')}</h3>
      <label class="switch" for="s-read">${t('readAloud')}<input type="checkbox" id="s-read" ${S.readAloud?'checked':''}></label>
      <span style="font-weight:600">${t('rate')}</span>
      <div class="seg" role="group"><button type="button" data-rate="0.8" aria-pressed="${S.rate<1}">${t('slow')}</button><button type="button" data-rate="1" aria-pressed="${S.rate>=1}">${t('normal')}</button></div>
      <p>${voiceMsg}</p>
    </div>
    <div class="set-card"><h3>${t('accounts')}</h3><p>${t('accCount',{n:S.accounts.length})} · ${S.accounts.map(a=>escH(nm(a))).join(', ')}</p>
      <button type="button" class="btn btn-ghost" data-go="accounts">${I.wallet}${t('manage')}</button></div>
    <div class="set-card"><h3>${t('reset')}</h3><p>${t('sample')}</p><button type="button" class="btn btn-ghost" data-act="reset">${t('reset')}</button></div>
    <div class="set-card wide"><h3>${t('usage')}</h3>
      ${S.log.length?`<div class="log-wrap"><table class="log"><thead><tr><th>Time</th><th>Mode</th><th>Lang</th><th>Action</th><th>Outcome</th><th>Follow-ups</th></tr></thead><tbody>${S.log.slice(0,15).map(l=>`<tr><td class="num">${new Date(l.at).toLocaleTimeString('en-IN',{hour:'2-digit',minute:'2-digit'})}</td><td>${l.mode}</td><td>${l.lang}</td><td>${l.action||'—'}</td><td><span class="tag ${/CONFIRMED|ANSWERED/.test(l.outcome)?'ok':/FAILED/.test(l.outcome)?'bad':''}" style="margin:0">${l.outcome}</span></td><td class="num">${l.followups}</td></tr>`).join('')}</tbody></table></div>`:`<p>${t('usageEmpty')}</p>`}
    </div>
  </div>`;
}
function renderView(){
  ({home:renderHome,entries:renderEntries,add:renderForm,accounts:renderAccounts,account:renderAccForm,settings:renderSettings})[S.view]();
  $('#page-title').textContent=pageTitle();
}
function go(v,opts={}){
  if(v==='add') S.form=opts.form||blankForm(); else S.form=null;
  if(v==='account') S.aform=opts.aform||blankAcc(); else S.aform=null;
  S.delArm=false; S.view=v; renderChrome(); renderView(); window.scrollTo(0,0);
  if(!opts.silentGuide) setGuide(v,true);
}
let toastT;
function toast(msg){const el=$('#toast');el.innerHTML=I.check+`<span>${msg}</span>`;el.hidden=false;clearTimeout(toastT);toastT=setTimeout(()=>{el.hidden=true;},2600);}

/* ---------- overlays ---------- */
function updateScrim(){$('#scrim').classList.toggle('on',S.panel||S.guideOpen);}
function openGuide(){S.guideOpen=true;$('#guide').classList.add('open');updateScrim();renderChrome();setTimeout(()=>$('#guide-close').focus(),60);}
function closeGuide(){S.guideOpen=false;$('#guide').classList.remove('open');updateScrim();renderChrome();}
$('#scrim').addEventListener('click',()=>{ if(S.panel) closePanel(); else if(S.guideOpen) closeGuide(); });

/* ---------- AI panel ---------- */
function setState(s){stateNow=s;const el=$('#state-line');el.dataset.s=s;$('#state-text').textContent=t(s);}
function renderMic(){const m=$('#mic');m.classList.toggle('on',S.listening);m.innerHTML=I.mic;m.setAttribute('aria-label',t(S.listening?'micStop':'mic'));m.setAttribute('aria-pressed',String(S.listening));}
let uid=0;
function push(item){item.id=++uid;S.convo.push(item);renderConvo();return item;}
function dateWord(d,display){
  const td=iso(today0()), yd=iso(addDays(today0(),-1));
  const f=new Intl.DateTimeFormat(loc(),{day:'numeric',month:'long'}).format(fromISO(d));
  if(display) return d===td?`${t('today')}, ${f}`:d===yd?`${t('yesterdayW')}, ${f}`:f;
  return d===td?t('d_today'):d===yd?t('d_yesterday'):(S.lang==='ta'?f:'on '+f);
}
function cardHTML(it){
  const c=it.card, ca=cat(c.category_id), a=acc(c.account_id);
  const st={saved:[I.check,'stSaved'],cancelled:[I.x,'stCancelled'],changed:['','stChanged'],removed:[I.undo,'stRemoved']}[it.status];
  const live=it.status==='pending';
  return `<div class="card ${live?'':'done'}" aria-label="${escH(it.say)}">
    <div class="card-top"><span class="pill ${c.type==='INCOME'?'inc':'exp'}">${c.type==='INCOME'?t('incomeT'):t('expense')}</span>${st?`<span class="card-state">${st[0]}${t(st[1])}</span>`:''}</div>
    <div><div class="card-amt num">${inr(c.amount)}</div><div class="card-words">${S.lang==='ta'?Math.round(c.amount).toLocaleString('en-IN')+' ரூபாய்':inWords(c.amount)+' rupees'}</div></div>
    ${it.unusual&&live?`<div class="warn">${I.alert}<span>${t('unusualNote',{cat:nm(ca),usual:inr(usual(c.category_id))})}</span></div>`:''}
    <dl><dt>${t('category')}</dt><dd>${nm(ca)}</dd><dt>${t('account')}</dt><dd>${escH(nm(a))}</dd><dt>${t('date')}</dt><dd>${dateWord(c.date,true)}</dd>${c.note?`<dt>${t('note')}</dt><dd>${escH(c.note)}</dd>`:''}</dl>
    ${live?`<div class="btn-row"><button type="button" class="btn btn-primary" data-act="card-yes">${I.check}${t('yesSave')}</button><button type="button" class="btn btn-ghost" data-act="card-no">${t('no')}</button></div><p class="card-hint">${t('cardHint')}</p>`:''}
  </div>`;
}
function renderConvo(){
  const el=$('#convo');
  el.innerHTML=S.convo.map(it=>{
    if(it.kind==='user') return `<div class="msg user"><small>${it.mode==='speech'?t('byVoice'):t('byText')}</small>${escH(it.text)}</div>`;
    if(it.kind==='bot') return `<div class="msg bot"><span class="txt">${escH(it.text)}</span><button type="button" class="replay" data-replay="${it.id}" aria-label="${t('replay')}">${I.speaker}</button></div>${it.options?`<div class="opts">${it.options.map(o=>`<button type="button" class="chip" data-opt="${escH(o)}" ${it.done?'disabled':''}>${escH(o)}</button>`).join('')}</div>`:''}${it.formBtn?`<div class="opts"><button type="button" class="chip" data-act="to-form" ${it.done?'disabled':''}>${t('openForm')}</button></div>`:''}`;
    if(it.kind==='confirm') return cardHTML(it);
    if(it.kind==='saved'){const left=S.lastSaved&&S.lastSaved.item===it.id?Math.max(0,Math.ceil((S.lastSaved.until-Date.now())/1000)):0;
      return `<div class="saved-row"><span class="ok">${it.removed?I.undo:I.check}</span><span class="txt">${it.removed?t('undone'):t('saved')}${left?`<small id="undo-left">${t('undoLeft',{s:left})}</small>`:''}</span>${left?`<button type="button" class="undo-btn" data-act="undo">${I.undo}${t('undo')}</button>`:''}</div>`;}
    if(it.kind==='answer') return `<div class="answer"><span class="label">${escH(it.label)}</span><span class="big num">${it.neg?'−':''}${inr(it.amount)}</span>${it.rows&&it.rows.length?`<ul class="bars">${it.rows.map(r=>`<li><span class="name">${escH(r.name)}</span><span class="track"><span class="fill" style="width:${r.pct}%;--dot:var(${r.color})"></span></span><span class="val num">${r.neg?'−':''}${inr(r.value)}</span></li>`).join('')}</ul>`:''}</div>`;
    return '';
  }).join('');
  el.scrollTop=el.scrollHeight;
}
function bot(text,extra={}){push({kind:'bot',text,...extra});speak(extra.say||text);}
let silenceT=null, pauseT=null;
function openPanel(opts={}){
  if(!S.panel){S.panel=true;$('#ai').classList.add('open');updateScrim();}
  if(S.guideOpen&&!wideScreen()) closeGuide();
  setGuide('listen',true);
  setTimeout(()=>$('#ai-input').focus(),80);
  if(!opts.quiet){ if(!S.convo.length) bot(t('speakNow')); else speak(t('speakNow')); }
  armSilence();
}
function closePanel(){
  S.panel=false;$('#ai').classList.remove('open');updateScrim();stopMic();clearTimeout(silenceT);clearPause();
  try{speechSynthesis.cancel();}catch(e){}
  setState('ready'); renderView(); setGuide(S.view,true);
}
function armSilence(){
  clearTimeout(silenceT);
  if(S.mode!=='speech') return;
  silenceT=setTimeout(()=>{ if(S.panel&&!S.busy&&!S.listening&&!$('#ai-input').value.trim()) bot(t('didntHear')); },10000);
}
function clearPause(){clearTimeout(pauseT);$('#pause-bar').classList.remove('on');}
/* Wispr Flow types into the focused box; send once the text stops changing for 2 s. */
function startPause(){
  clearPause(); void $('#pause-bar').offsetWidth; $('#pause-bar').classList.add('on');
  return new Promise(res=>{pauseT=setTimeout(()=>{$('#pause-bar').classList.remove('on');res(sendInput('speech'));},2000);});
}
async function sendInput(mode){
  clearPause(); clearTimeout(silenceT);
  const box=$('#ai-input'); const text=box.value.trim(); if(!text||S.busy) return;
  box.value=''; await handle(text,mode);
}
function detectLang(s){const ta=/[஀-௿]/.test(s),en=/[a-z]/i.test(s);return ta&&en?'mixed':ta?'ta':'en';}
function logReq(outcome){
  if(!S.req) return; S.log.unshift({...S.req,outcome}); S.req=null; persist();
  if(S.view==='settings') renderView();
}
function closeOpts(){S.convo.forEach(c=>{if(c.kind==='bot')c.done=true;});}
async function handle(text,mode){
  S.busy=true; push({kind:'user',text,mode}); setState('thinking');
  await new Promise(r=>setTimeout(r,450)); // stands in for the round trip to POST /api/ai
  S.busy=false; setState('ready');
  const s=norm(text); closeOpts();
  if(any(s,CLOSE)&&s.trim().split(' ').length<=2){ speak(t('closing')); closePanel(); return; }
  if(S.lastSaved&&Date.now()<S.lastSaved.until&&any(s,UNDO)){ doUndo(); return; }
  if(!S.req) S.req={at:Date.now(),mode:mode==='speech'?'SPEECH':'TEXT',lang:detectLang(text),action:null,followups:0,edited:false};

  if(S.stage==='confirm'){
    const f=extractFields(text);
    const hasFix=f.amount!=null||f.account||f.category||f.date;
    if(!hasFix&&any(s,YES)) return doSave();
    if(!hasFix&&any(s,NO)) return doCancel();
    if(hasFix){ applyFields(S.pending,f,true); S.req.edited=true;
      S.convo.forEach(c=>{if(c.kind==='confirm'&&c.status==='pending')c.status='changed';}); return showConfirm(); }
    return bot(t('stillPending'));
  }
  if(S.stage==='ask'){
    const f=extractFields(text);
    if(any(s,NO)&&f.amount==null) return doCancel();
    const p=S.pending, before=JSON.stringify(p);
    applyFields(p,f,false);
    if(JSON.stringify(p)===before) return fail();
    S.fails=0; return nextStep();
  }
  const intent=understand(text);
  if(!intent) return fail();
  S.fails=0;
  if(intent.tool==='fetch_report'){ S.req.action='fetch'; return answer(intent.args); }
  S.req.action='create';
  const a=intent.args;
  S.pending={type:a.type,amount:a.amount,account_id:a.account_id,category_id:a.category_id,date:a.date,note:a.note};
  if(S.pending.category_id&&cat(S.pending.category_id).kind!==S.pending.type) S.pending.category_id=null;
  nextStep();
}
function applyFields(p,f,overwrite){
  if(f.amount!=null&&(overwrite||!(p.amount>0))) p.amount=f.amount;
  if(f.account&&(overwrite||!p.account_id)) p.account_id=f.account;
  if(f.category&&cat(f.category).kind===p.type&&(overwrite||!p.category_id)) p.category_id=f.category;
  if(f.date&&overwrite) p.date=f.date;
}
function fail(){
  S.fails++;
  if(S.fails>=2){ S.fails=0; S.stage='idle'; S.pending=null; if(S.req) S.req.action=S.req.action||'unknown'; logReq('FAILED'); bot(t('offerForm'),{formBtn:true}); setGuide('unclear',true); }
  else bot(t('didntCatch'));
}
function joinOr(list){return list.length<2?list.join(''):list.slice(0,-1).join(', ')+t('or')+list[list.length-1];}
function nextStep(){
  const p=S.pending, miss=[];
  if(!(p.amount>0)) miss.push('amount'); if(!p.account_id) miss.push('account'); if(!p.category_id) miss.push('category');
  if(!miss.length){ S.stage='confirm'; return showConfirm(); }
  S.stage='ask'; S.req.followups++;
  setGuide('followup',true);
  const m=miss[0];
  if(m==='amount') return bot(t('askAmount'));
  if(m==='account'){ const o=S.accounts.map(nm); return bot(t('askAccount',{opts:joinOr(o)}),{options:o}); }
  const o=catUsage(p.type).slice(0,4).map(nm); if(p.type==='EXPENSE') o.push(nm(cat('other')));
  return bot(t('askCategory',{opts:joinOr(o)}),{options:o});
}
function showConfirm(){
  const p=S.pending, c=cat(p.category_id), a=acc(p.account_id);
  const unusual=p.type==='EXPENSE'&&p.amount>10*usual(p.category_id);
  const q=t('confirmQ',{type:p.type==='INCOME'?t('incomeT'):t('expense'),amount:sayAmt(p.amount),cat:nm(c),dir:p.type==='INCOME'?t('into'):t('from'),acc:nm(a),date:dateWord(p.date)}).replace(/ {2,}/g,' ');
  push({kind:'confirm',card:{...p},status:'pending',unusual,say:q});
  speak(unusual?t('unusualQ',{amount:sayAmt(p.amount)}):q);
  setGuide(unusual?'unusual':'confirm',true);
}
function doSave(){
  const p=S.pending, id=nextId();
  S.txns.push({id,type:p.type,amount:p.amount,account:p.account_id,category:p.category_id,date:p.date,note:p.note||'',source:(S.req&&S.req.mode==='TEXT')?'AI_TEXT':'AI_SPEECH'});
  persist();
  S.convo.forEach(c=>{if(c.kind==='confirm'&&c.status==='pending')c.status='saved';});
  logReq(S.req&&S.req.edited?'EDITED':'CONFIRMED');
  S.stage='idle'; S.pending=null;
  const it=push({kind:'saved'});
  S.lastSaved={item:it.id,txn:id,until:Date.now()+10000};
  speak(t('savedSay')); tickUndo(); renderView(); setGuide('saved',true);
}
let undoT;
function tickUndo(){
  clearInterval(undoT);
  undoT=setInterval(()=>{
    if(!S.lastSaved){clearInterval(undoT);return;}
    if(Date.now()>=S.lastSaved.until){S.lastSaved=null;clearInterval(undoT);renderConvo();return;}
    const el=$('#undo-left'); if(el) el.textContent=t('undoLeft',{s:Math.ceil((S.lastSaved.until-Date.now())/1000)});
  },250);
}
function doUndo(){
  const ls=S.lastSaved; if(!ls) return;
  S.txns=S.txns.filter(x=>x.id!==ls.txn);
  const it=S.convo.find(c=>c.id===ls.item); if(it) it.removed=true;
  const card=[...S.convo].reverse().find(c=>c.kind==='confirm'&&c.status==='saved'); if(card) card.status='removed';
  if(S.log[0]) S.log[0].outcome='UNDONE'; persist();
  S.lastSaved=null; clearInterval(undoT); renderConvo(); speak(t('undone')); renderView();
}
function doCancel(){
  S.convo.forEach(c=>{if(c.kind==='confirm'&&c.status==='pending')c.status='cancelled';});
  S.stage='idle'; S.pending=null; logReq('CANCELLED'); bot(t('cancelled'));
}
function answer(a){
  const per=t('p_'+a.period);
  if(a.metric==='balance'){
    if(a.account_id){ const b=balance(a.account_id), ac=acc(a.account_id);
      const say=b<0?t('ansOwe',{acc:nm(ac),amount:sayAmt(-b)}):t('ansBal',{acc:nm(ac),amount:sayAmt(b)});
      push({kind:'bot',text:say}); push({kind:'answer',label:`${nm(ac)} · ${t('lblBal')}`,amount:b,neg:b<0,rows:[]}); speak(say);
    } else {
      const bs=S.accounts.map(x=>({x,b:balance(x.id)})), sum=bs.reduce((s,y)=>s+y.b,0), max=Math.max(1,...bs.map(y=>Math.abs(y.b)));
      const say=t('ansAllBal',{amount:sayAmt(sum)});
      push({kind:'bot',text:say}); push({kind:'answer',label:t('lblBal'),amount:sum,neg:sum<0,rows:bs.map(y=>({name:nm(y.x),value:y.b,neg:y.b<0,pct:Math.round(Math.abs(y.b)/max*100),color:y.b<0?'--expense':'--accent'}))}); speak(say);
    }
    setGuide('balance',true);
  } else if(a.metric==='total_income'){
    const v=total('INCOME',a.period,{account:a.account_id}); const say=t('ansIncome',{amount:sayAmt(v),period:per});
    push({kind:'bot',text:say}); push({kind:'answer',label:t('lblIncome',{period:per}),amount:v,rows:[]}); speak(say); setGuide('answer',true);
  } else {
    const v=total('EXPENSE',a.period,{account:a.account_id,category:a.category_id});
    const say=a.category_id?t('ansSpentCat',{amount:sayAmt(v),cat:nm(cat(a.category_id)),period:per}):t('ansSpent',{amount:sayAmt(v),period:per});
    const by=CATS.filter(c=>c.kind==='EXPENSE').map(c=>({c,v:total('EXPENSE',a.period,{account:a.account_id,category:c.id})})).filter(y=>y.v>0).sort((x,y)=>y.v-x.v).slice(0,5);
    const max=by.length?by[0].v:1;
    push({kind:'bot',text:say});
    push({kind:'answer',label:a.category_id?`${nm(cat(a.category_id))} · ${per}`:t('lblSpent',{period:per}),amount:v,rows:a.category_id?[]:by.map(y=>({name:nm(y.c),value:y.v,pct:Math.round(y.v/max*100),color:y.c.color}))});
    speak(say); setGuide('answer',true);
  }
  S.stage='idle'; logReq('ANSWERED');
}

/* ---------- mic: browser Web Speech API ---------- */
const SR=window.SpeechRecognition||window.webkitSpeechRecognition;
let rec=null;
function startMic(){
  clearTimeout(silenceT); clearPause();
  if(!SR){ bot(t('micNone')); return; }
  try{ speechSynthesis.cancel(); }catch(e){}
  try{
    rec=new SR(); rec.lang=S.lang==='ta'?'ta-IN':'en-IN'; rec.interimResults=true; rec.continuous=false;
    rec.onresult=e=>{let heard='';for(let i=0;i<e.results.length;i++) heard+=e.results[i][0].transcript; $('#ai-input').value=heard;};
    rec.onerror=e=>{ S.listening=false; renderMic(); setState('ready'); if(e.error==='not-allowed'||e.error==='service-not-allowed') bot(t('micDenied')); else if(e.error==='no-speech') bot(t('didntHear')); };
    rec.onend=()=>{ const was=S.listening; S.listening=false; renderMic(); if(stateNow==='listening') setState('ready'); if(was&&$('#ai-input').value.trim()) sendInput('speech'); };
    rec.start(); S.listening=true; renderMic(); setState('listening');
  }catch(e){ S.listening=false; renderMic(); bot(t('micNone')); }
}
function stopMic(){ if(rec&&S.listening){ try{rec.stop();}catch(e){} } }

/* ---------- events ---------- */
document.addEventListener('click',e=>{
  const b=e.target.closest('button'); if(!b) return;
  const d=b.dataset;
  if(d.g!==undefined) return; // guide buttons handled below
  if(d.lang){ if(S.view==='add') readForm(); if(S.view==='account') readAccForm(); S.lang=d.lang; persist(); renderChrome(); renderView(); renderConvo(); return; }
  if(d.go){ if(S.panel) closePanel(); go(d.go); return; }
  if(d.period){ S.period=d.period; renderView(); return; }
  if(d.eperiod){ S.ePeriod=d.eperiod; renderView(); return; }
  if(d.etype){ S.eType=d.etype; renderView(); return; }
  if(d.edit){ const x=S.txns.find(y=>y.id===+d.edit); if(x) go('add',{form:{mode:'edit',id:x.id,type:x.type,amount:String(x.amount),account:x.account,category:x.category,date:x.date,note:x.note||'',err:''}}); return; }
  if(d.editacc){ const a=acc(d.editacc); if(a) go('account',{aform:editAccForm(a)}); return; }
  if(d.ftype){ readForm(); if(S.form.type!==d.ftype){ S.form.type=d.ftype; S.form.category=''; } renderForm(); return; }
  if(d.rate){ S.rate=+d.rate; persist(); renderView(); return; }
  if(d.mode){ S.mode=d.mode; renderChrome(); armSilence(); $('#ai-input').focus(); return; }
  if(d.try){ guideRun++; simulate([d.try]); return; }
  if(d.opt){ if(S.busy) return; $('#ai-input').value=d.opt; sendInput(S.mode==='speech'?'speech':'text'); return; }
  if(d.replay){ const it=S.convo.find(c=>c.id===+d.replay); if(it) speak(it.say||it.text); return; }
  switch(d.act){
    case 'open-ai': openPanel(); break;
    case 'guide': S.guideOpen?closeGuide():openGuide(); break;
    case 'card-yes': if(S.stage==='confirm') doSave(); break;
    case 'card-no': if(S.stage==='confirm') doCancel(); break;
    case 'undo': doUndo(); break;
    case 'to-form': closePanel(); go('add'); break;
    case 'clear-filters': S.eAcc=''; S.eCat=''; renderView(); $('#e-period').focus(); break;
    case 'reset': S.txns=seedTxns(); S.accounts=seedAccounts(); S.defaultAccount='cash'; S.log=[]; S.eAcc=''; S.eCat=''; persist(); renderView(); toast(t('resetDone')); break;
    case 'form-cancel': go('entries'); break;
    case 'form-delete':
      if(!S.delArm){ readForm(); S.delArm=true; renderForm(); break; }
      S.txns=S.txns.filter(x=>x.id!==S.form.id); persist(); toast(t('deleted')); speak(t('deleted')); go('entries'); break;
    case 'new-acc': go('account'); break;
    case 'acc-cancel': go('accounts'); break;
    case 'acc-delete': {
      readAccForm(); const f=S.aform, used=S.txns.filter(x=>x.account===f.id).length;
      if(S.accounts.length<=1){ f.err=t('lastAcc'); S.delArm=false; renderAccForm(); break; }
      if(used){ f.err=t('accInUse',{n:used}); S.delArm=false; renderAccForm(); break; }
      if(!S.delArm){ S.delArm=true; f.err=''; renderAccForm(); break; }
      S.accounts=S.accounts.filter(a=>a.id!==f.id); if(S.defaultAccount===f.id) S.defaultAccount=S.accounts[0].id;
      persist(); toast(t('accDeleted')); speak(t('accDeleted')); go('accounts'); break; }
  }
});
document.addEventListener('change',e=>{
  if(e.target.id==='s-read'){ S.readAloud=e.target.checked; persist(); if(!S.readAloud) try{speechSynthesis.cancel();}catch(x){} }
  if(e.target.id==='a-type'){ readAccForm(); renderAccForm(); }
  const hf={'e-period':v=>{S.ePeriod=v;},'e-acc':v=>{S.eAcc=v;},'e-cat':v=>{S.eCat=v;},'e-from':v=>{S.cFrom=v;},'e-to':v=>{S.cTo=v;}};
  const id=e.target.id;
  if(hf[id]){ hf[id](e.target.value); renderView(); const el=document.getElementById(id); if(el) el.focus(); }
});
document.addEventListener('submit',e=>{
  e.preventDefault();
  if(e.target.id==='entry-form'){
    readForm();
    const f=S.form, amt=parseFloat(String(f.amount).replace(/,/g,''));
    if(!(amt>0)){ f.err=t('needAmount'); renderForm(); $('#f-amount').focus(); return; }
    if(!f.category){ f.err=t('needCat'); renderForm(); $('#f-cat').focus(); return; }
    const rec={type:f.type,amount:amt,account:f.account,category:f.category,date:f.date||iso(today0()),note:f.note};
    if(f.mode==='edit') Object.assign(S.txns.find(y=>y.id===f.id),rec); else S.txns.push({id:nextId(),...rec,source:'FORM'});
    persist(); toast(t('saved')); speak(t('saved')); go(f.mode==='edit'?'entries':'home');
  }
  if(e.target.id==='acc-form'){
    readAccForm();
    const f=S.aform, name=f.name.trim(), raw=String(f.amount).replace(/,/g,'').trim(), n=raw===''?0:parseFloat(raw);
    if(!name){ f.err=t('needName'); renderAccForm(); $('#a-name').focus(); return; }
    if(S.accounts.some(a=>a.id!==f.id&&[a.en,a.ta].some(x=>x.toLowerCase()===name.toLowerCase()))){ f.err=t('dupName'); renderAccForm(); $('#a-name').focus(); return; }
    if(isNaN(n)){ f.err=t('needBal'); renderAccForm(); $('#a-amount').focus(); return; }
    const owed=OWED.includes(f.type);
    const fields={type:f.type,opening:owed?-Math.abs(n):n,billDay:f.type==='CREDIT_CARD'&&f.billDay?+f.billDay:null,dueDay:f.type==='CREDIT_CARD'&&f.dueDay?+f.dueDay:null,autopay:f.type==='CREDIT_CARD'&&f.autopay};
    let id=f.id;
    if(f.mode==='edit'){ const a=acc(id); Object.assign(a,fields); if(name!==nm(a)){ a.en=name; a.ta=name; } }
    else { id='a'+Date.now(); S.accounts.push({id,en:name,ta:name,...fields}); }
    if(f.isDefault) S.defaultAccount=id; else if(S.defaultAccount===id) S.defaultAccount=S.accounts.find(a=>a.id!==id)?.id||id;
    persist(); toast(t('accSaved')); speak(t('accSaved')); go('accounts');
  }
});
const box=$('#ai-input');
box.addEventListener('input',()=>{ clearTimeout(silenceT); if(S.mode==='speech'&&!S.listening){ if(box.value.trim()) startPause(); else clearPause(); } });
box.addEventListener('keydown',e=>{ if(e.key==='Enter'&&!e.shiftKey){ e.preventDefault(); sendInput(S.mode==='speech'?'speech':'text'); } });
$('#send').addEventListener('click',()=>sendInput(S.mode==='speech'?'speech':'text'));
$('#mic').addEventListener('click',()=>{ if(S.listening) stopMic(); else startMic(); });
$('#ai-close').addEventListener('click',closePanel);
$('#guide-close').addEventListener('click',closeGuide);
document.addEventListener('keydown',e=>{ if(e.key==='Escape'){ if(S.panel) closePanel(); else if(S.guideOpen) closeGuide(); } });

/* ---------- prototype guide ---------- */
const NOTES={
  home:['Home','Phone: “Tap and speak” is the biggest control; the centre Speak button does the same from every tab. Desktop: the Speak button sits at the top of the sidebar.','Today / This week / This month switch at the top; the totals and both tables follow it.','Spent, income and left over; then spending by category and by account, each with amount, share of total and a bar; then balances and recent entries.','Every amount carries a spoken label for TalkBack, such as “Spent this month, nine thousand rupees”.','Credit cards and loans show as money due.'],
  entries:['Entries list','Grouped by day with a daily spend total; income, spent and left over for the chosen range.','Filters: period (this week, previous week, this month, previous month, all, or custom dates with From and To), account, category, and expense or income. The date range in use is shown above the totals.','Each row says how it was added (voice, typed, form). Tap a row to edit or delete it.'],
  add:['Add entry form','For family members who prefer tapping, and the fallback when voice fails twice.','Account and category are dropdowns. Account starts on the default account, date on today, so only amount and category need input.','Fields pair up in two columns on wider screens. The error message names the missing field.'],
  accounts:['Accounts','Lists every account in the book with its type, balance and the default tag.','Tap an account to edit or delete it; “Add account” creates a new one.','New account names are matched by voice straight away, so “Paid 300 from SBI” works once an “SBI Savings” account exists.'],
  account:['Add or edit account','Name (unique in the book), type from a fixed list (Cash, Bank, Debit card, UPI, Credit card, Loan, Investment, Other) and a starting amount.','Credit cards and loans ask for the amount owed as a plain number and store it as money due. Credit cards also take a bill date, due date and auto-pay flag.','Delete is blocked while entries still use the account, and the last account cannot be deleted. Delete needs a second tap to confirm.'],
  settings:['Settings','App language switches every label and spoken reply (Tamil and English now, Hindi next).','Read aloud and speaking speed for elderly users, plus which phone voice is used and how to install a Tamil one.','Accounts link, sample-data reset, and the usage log: mode, language, action, outcome and follow-ups for each AI request, which the pilot metrics need.'],
  listen:['Voice panel opens','Full-screen sheet on phones, a drawer on the right on desktop.','Opens in speech mode, focuses the text box so Wispr Flow can type into it, and says “Speak now.”','Sends when the text stops changing for 2 seconds, or on Send. No text in 10 seconds: “I didn’t hear anything.” Say “close” to shut it.','The small “Gemini key not set” label tells judges running the code without a key why only short sentences work.'],
  followup:['Follow-up question','Asks for one missing detail at a time: amount, then account, then category.','Options are read aloud and shown as big buttons; tapping or saying one answers it.','The answer is combined with the earlier turn, so the user never repeats the whole sentence.'],
  confirm:['Confirm card','Nothing is saved until confirmed. The card is read aloud with the amount in words.','“Yes”, “okay”, “save”, “சரி” saves; “no”, “cancel”, “வேண்டாம்” cancels.','Anything else, like “make it 250”, updates the card and reads it again; the old card is marked Changed.'],
  correct:['Correction on the card','The user changes the amount by voice without starting over.','The request is logged as EDITED rather than CONFIRMED, which feeds the “confirmed without edits” target.'],
  unusual:['Unusual amount','Over 10 times the usual amount for that category triggers an extra check.','Spoken: “That’s twenty thousand rupees. Is that right?” and a warning on the card with the usual amount.'],
  saved:['Saved, with undo','Says “Saved” and offers undo for 10 seconds, by voice (“undo”, “அழி”) or button.','Home totals and balances update straight away.'],
  answer:['Spoken answer','Totals come from the entries, counted by code; the AI only picks the metric, period and filter.','The answer is spoken in Indian units and shown with a small category chart.'],
  balance:['Balance question','“What is my cash balance?” answers for one account; without an account it answers for all.','A credit card answers as money due.'],
  tamil:['Tamil and mixed input','Tamil script, English and number words in either language are accepted (“இருநூற்று ஐம்பது”, “two fifty”).','Replies come in the app language, whatever language was spoken.'],
  unclear:['Didn’t catch that','First failure: “Sorry, I didn’t catch that. Please say it again.”','Second failure: offers the form, and the request is logged as FAILED.'],
  silence:['Nothing heard','After 10 seconds with no text in speech mode, the panel says “I didn’t hear anything. Please try again.”','This moment skips the 10-second wait.']
};
const SCREENS=[['home','Home'],['entries','Entries'],['add','Add entry'],['accounts','Accounts'],['account','Add account'],['settings','Settings']];
const VOICE=[
  ['listen','Panel opens',null],['followup','Follow-up question',['Lunch 200 rupees']],['confirm','Confirm card',['Lunch 200 rupees, paid in cash']],
  ['correct','Correction',['Lunch 200 rupees, paid in cash','make it 250']],['saved','Saved + undo',['Petrol 500 on the card','yes']],
  ['unusual','Unusual amount',['Lunch 20000 cash']],['tamil','Tamil sentence',['காய்கறி 150 ரூபாய், கையில கொடுத்தேன்']],
  ['answer','Spoken answer',['How much did we spend this month?']],['balance','Balance question',['What is my cash balance?']],
  ['unclear','Didn’t catch that',['umm that thing from before','hmm I forgot']],['silence','Nothing heard',null]
];
function renderGuide(){
  $('#g-screens').innerHTML=SCREENS.map(([id,l])=>`<button type="button" class="g-btn" data-g="${id}" aria-pressed="${S.guide===id}">${l}</button>`).join('');
  $('#g-voice').innerHTML=VOICE.map(([id,l])=>`<button type="button" class="g-btn" data-g="${id}" aria-pressed="${S.guide===id}">${l}</button>`).join('');
  const n=NOTES[S.guide]||NOTES.home; $('#g-title').textContent=n[0]; $('#g-list').innerHTML=n.slice(1).map(x=>`<li>${x}</li>`).join('');
}
let guideRun=0, guideBusy=false;
function setGuide(id,fromApp){ if(fromApp&&guideBusy) return; S.guide=id; renderGuide(); }
const wideScreen=()=>window.matchMedia('(min-width:1280px)').matches;
const wait=ms=>new Promise(r=>setTimeout(r,ms));
function freshPanel(){
  S.convo=[]; S.stage='idle'; S.pending=null; S.req=null; S.fails=0; S.lastSaved=null; clearInterval(undoT); clearPause();
  $('#ai-input').value=''; renderConvo();
}
async function simulate(lines,run=guideRun){
  if(!S.panel) openPanel({quiet:true});
  S.mode='speech'; renderChrome();
  for(const line of lines){
    if(run!==guideRun) return;
    clearTimeout(silenceT);
    const bx=$('#ai-input'); bx.value='';
    setState('listening');
    for(const ch of line){ if(run!==guideRun) return; bx.value+=ch; await wait(22); }
    setState('ready');
    await startPause();
    await wait(1400);
  }
}
$('#guide').addEventListener('click',async e=>{
  const b=e.target.closest('[data-g]'); if(!b) return;
  const id=b.dataset.g, run=++guideRun;
  if(SCREENS.some(s=>s[0]===id)){ guideBusy=false; if(S.panel) closePanel(); go(id); if(!wideScreen()) closeGuide(); return; }
  guideBusy=true; S.guide=id; renderGuide();
  if(!wideScreen()) closeGuide();
  if(S.view!=='home') go('home',{silentGuide:true});
  freshPanel();
  if(id==='listen'){ openPanel(); guideBusy=false; return; }
  if(id==='silence'){ openPanel({quiet:true}); clearTimeout(silenceT); await wait(500); bot(t('didntHear')); guideBusy=false; return; }
  await simulate(VOICE.find(x=>x[0]===id)[2],run);
  if(run===guideRun){ guideBusy=false; S.guide=id; renderGuide(); }
});

/* ---------- boot ---------- */
renderChrome(); renderView(); renderGuide(); renderConvo();
})();
</script>

````
