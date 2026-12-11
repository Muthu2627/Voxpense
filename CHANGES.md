# Changes on `main`

Newest first. Each entry is one push to `main`: what changed for the person using the app, what changed for us, and what to know before pulling.

---

## 11 Dec 2026: loans as accounts, voice for loans and books, card interest and late fees

Commit `01c8827` (on top of `8856d3a`, the merge of PR #5). 60 files, all backend tests passing (249).

**Before you pull**
- This **replaces the loan module from PR #5**. A loan is now an account. The loan screens and `/api/loans` work differently; see "API changes" below.
- When the server starts, it updates the database by itself. Nothing to run by hand:
  - old loans (`loans`, `loan_repayments` tables) become loan accounts, and those tables are dropped
  - each book gets the new "Interest paid" category
  - loan interest that was filed under Food is moved to "Interest paid"
  - auto-pay is turned off on every card
- Your local `backend/data/voxpense.db` is converted the same way the first time you start the server.

### Loans: each loan is an account
- A loan with a person or a bank is an account: **lent** (money to get back) or **borrowed** (money to give back).
- Money given, top-ups and repayments are **transfers** between the loan and a cash or bank account. Only interest counts as income or expense.
- Interest: % per month or per year, simple or compound, added on an interest day each month. A payment clears interest first, then the loan amount. The app refuses a payment larger than what's owed.
- A due date marks the loan **Overdue** once it passes.
- Paid back to zero: the loan closes by itself. **Close** writes off what's left; **Reopen** undoes that.
- **Adding to an existing loan:** the loan form lets you pick any loan; picking one switches lent/borrowed to match it. If you don't pick one and an open loan with the same person and terms exists, the form asks "add to it, or make a new loan?". Adding money to a written-off loan reopens it.
- **Accounts tab:** loan accounts are listed under "Loan accounts".
- **Add account → Loan:** the loan fields (lent/borrowed, amount, account, dates, interest, note) appear on the same page. Saving returns to Accounts.
- **Statements:** every account, loans included, has a statement page with opening and closing balance, money in and out, and each row's running balance.
- Members can add loans and payments but change only their own loans. The Owner can change anything. Viewers can only read.

### Interest goes to the right category
- Interest you pay on a borrowed loan goes to the new expense category **Interest paid** (செலுத்திய வட்டி). It was going to Food & dining by mistake.
- Interest you receive on money you lent stays under the income category **Interest**.
- Writing off money you lent goes to **Other expenses**; a lender waiving what you owe goes to **Other income**.

### Credit cards: bills, interest and late fees
- For a card with a bill date and a due date, the app tracks each **bill**:
  - **amount:** what's owed on the card on the bill date
  - **minimum due:** 5% of the bill, at least ₹100
  - **paid:** payments and refunds since the bill date
- Accounts and Home show the current bill, for example "Bill ₹7,320 · Minimum ₹366", and how much is left after a part payment.
- **Overdue** now goes by the bill, not the card's whole balance, so spending after the bill date doesn't make the card overdue.
- New optional card settings: **interest a month** (banks charge about 3–3.75%) and **late fee**.
  - **Not paid in full by the due date:** interest on the unpaid part, day by day from the bill date to the next bill date, added on the next bill date.
  - **Less than the minimum paid by the due date:** the late fee, added the day after the due date.
  - Both are automatic expense entries on the card, under "Interest paid" and "Bank charges". They can't be edited by hand, and they're worked out again whenever the card's entries or payments change.
  - They count from the card's last bill date when you turn them on.
  - Simpler than a bank: spending after a bill earns no interest, and no GST is added.
- **Auto-pay is removed.** It was only a checkbox and never paid anything, so a card "on auto-pay" with an empty bank account looked paid. Pay a bill by entering a transfer into the card.

### Voice: loans, transfers, statements, books and sharing
- New rule-based understanding in English, Tamil and Tanglish. It runs before Gemini.
- **Loans:**
  - create, add more, repay (with the interest/principal split), close, reopen, delete, change the interest rate
  - examples: "lent 5000 to Suresh at 2% a month", "ரவி 2000 திருப்பி கொடுத்தான்"
- **Questions:**
  - what someone owes, interest so far, due date, overdue loans, totals
  - interest paid or received this month, last month or this year
- **Also:** transfers ("withdrew 500 from ATM"), statements ("canara bank statement"), net worth, card bill due.
- **Books and sharing:** which book, list books, switch book, members, my role, what the roles mean. New, rename, leave, invite and change role open the right screen.
- Every change shows a confirm card first; only "yes" saves it. Viewers can ask questions but can't change anything.
- If a detail is missing (for example, no amount), the right form opens with what was said filled in.
- Question bank in the tests:
  - 1,527 loan and transfer sentences
  - 560 book, sharing and other screen sentences
  - 19 everyday sentences that must stay normal entries

### Phone
- The bottom bar has a **More** tab with Accounts and Loans. Move money is on the Accounts screen and the Add screen.

### API changes
- `/api/loans`:
  - new loan, top-up (`loan_account_id`), `409 same_loan`, `new_loan: true`
  - `/{id}/payments`, `/close`, `/reopen`, `/split` (payment preview)
  - `LoanOut` with owed, interest and overdue
- `GET /api/accounts/{id}/statement`: a statement for any account.
- Accounts:
  - credit cards take `card_rate` (% a month) and `late_fee` (rupees); 422 `need_bill_days` without a bill day and due day
  - `AccountOut` adds `card_rate`, `late_fee`, `charges_from` and `bill`
  - `autopay` is gone; an old client sending it is ignored, not refused
- Entries the app writes itself have `auto`: `INTEREST`, `WRITE_OFF` or `LATE_FEE`. Changing them returns 409 `auto_entry`.
- Voice (`POST /api/ai`):
  - `action: "info"` with `links`
  - control `open` with a path and `prefill`
  - `intent: "switch_book"`
  - confirm `op: "call"` with a `call` the app runs on "yes"
- Full details: [docs/API.md](docs/API.md).

### New files
- `backend/app/cards.py`: card bills, interest and late fees
- `backend/app/ai/money_talk.py`, `backend/app/routers/ai_money.py`: voice for loans, transfers, statements and books
- `backend/app/routers/statement.py`: account statements
- `backend/app/scheduler.py`: the nightly job that adds loan interest and card charges that fell due
- `frontend/src/components/MoreSheet.jsx`, `Statement.jsx`, `frontend/src/pages/AccountStatement.jsx`
- Tests: `test_cards.py`, `test_voice_money.py`, `test_voice_money_corpus.py`

### How to check after pulling
- Backend tests, from `backend/` (not from the repo root): `.venv/Scripts/python.exe -m pytest -q`
- Frontend: `npx vite build` in `frontend/`
- Try:
  - Add account → Loan
  - a borrowed loan with interest; the interest appears under "Interest paid"
  - a card with a bill date, due date, rate and late fee
  - "how much does Ravi owe me" in Talk to Vox

### Not done yet
- Cloud voice (text to speech) is in a local stash, not on `main`.
- Voice was checked with typed sentences; real microphone input on phones hasn't been tested.
- Gemini doesn't know the new voice intents; the rules answer first.
- There's no undo after a voice loan payment or top-up; change it on the loan page.
- One login test (`test_too_many_codes_in_an_hour_says_when_to_try_again`) can fail now and then near the hour because of minute rounding. It passes on a rerun.
