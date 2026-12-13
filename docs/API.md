# Voxpense API reference

Base URL: `http://localhost:3000` in Docker, `http://localhost:8000` when running uvicorn directly.
In Vite dev (`npm run dev`), call `/api/...` and the proxy forwards it to the backend.

Live, always-current docs with a "Try it out" button: **`/api/docs`** (Swagger, generated from the code).

**Postman:** import `docs/Voxpense.postman_collection.json` (File › Import). Set the `baseUrl` collection variable if the server is not on `http://localhost:8000`, run folder `0 · Setup` once to capture today's date and the seeded ids, then run any folder. Folder `4 · Voice loop` must run top to bottom: each request stores `request_id` and the card for the next one. Postman can also import the OpenAPI file straight from `{{baseUrl}}/api/openapi.json`, but that version has no example bodies.

Status: every route the prototype needs is in. Gemini understanding (Muthu) plugs in behind `POST /api/ai` without changing any shape here.

---

## Signing in, books and sharing

Every endpoint except `GET /api/health` and `/api/auth/request-otp|verify` needs a signed-in person, and every data endpoint (meta, accounts, transactions, summary, ai, ai-requests, stt, settings, admin/reset) works on **one book**.

- **Session**: `POST /api/auth/verify` sets an httpOnly cookie (`vox_session`, 90 days, sliding). The browser sends it by itself; there is no token to store. Without it: `401 {"code": "auth_required"}`.
- **Book**: send `X-Book-Id: <id>`. Without the header the person's first book is used. A book they are not in: `403 {"code": "not_member"}`.
- **Roles** in a book: `OWNER` (everything), `MEMBER` (adds transactions; edits and deletes only the ones they added, else `403 not_your_entry`; no account changes), `VIEWER` (reads only; changes answer `403 forbidden`).

| Endpoint | What it does |
|---|---|
| `GET /api/auth/methods` | Public. Which ways in this server offers: `{phone: "sms" \| "screen" \| "off", email: "email" \| "screen" \| "off", default: "phone" \| "email"}`. `"screen"`: nothing is set up to send codes, so they are shown on the login screen; `"off"`: that way's keys are missing while the other's are set. |
| `POST /api/auth/request-otp {phone \| email}` | Exactly one of `phone` (an Indian mobile in any usual form: "98765 43210", "+91 98765 43210") or `email`; anything else is `422` on that field. Texts a 6-digit code through Message Central, emails one through SMTP, or makes one (10 minutes, 5 tries) to show on screen. `{delivery: "sms" \| "email" \| "screen", is_new, code?, resend_in}`. `code` only with `"screen"`. `429 otp_wait` (`resend_in` seconds between codes for one login: 60 by SMS, 30 otherwise), `429 otp_limit` (ten codes an hour; `minutes` says when to try again), `503 sms_failed` / `email_failed` (could not send), `503 method_unavailable` (that way in is not set up). |
| `POST /api/auth/verify {phone \| email, code, name?, settings?}` | Signs in. The first time, `name` is required (`422 name_required`) and the person's first book is created. `400 otp_invalid` (with `tries_left`), `400 otp_expired`, `429 otp_too_many`. Returns the `me` body. |
| `GET /api/auth/me` | `{user: {id, phone, email, name}, books: [{id, name, role, member_count, settings}], invites: [...], max_books: 3}`. One of `phone` (`+91` and ten digits) / `email` is set: what the person signs in with. |
| `PATCH /api/auth/me {name?, lang?}` · `POST /api/auth/logout` | Change your name or app language (`en` / `ta`, the same in every book) · sign out (204). |
| `POST /api/books {name, settings?}` | New book with Cash + the categories. `409 book_limit` when already in 3 books (created or joined). Returns `me`. |
| `PATCH /api/books/{id} {name}` · `DELETE /api/books/{id}` | Owner only. Deleting removes its data for everyone; `409 last_book` for your only book. Returns `me`. |
| `GET /api/books/{id}/members` | `[{user_id, name, phone, email, role, is_you}]` |
| `PATCH /api/books/{id}/members/{user_id} {role}` | Owner only. `409 last_owner` if it would leave no owner. |
| `DELETE /api/books/{id}/members/{user_id}` | An owner removes someone; your own id leaves the book. Returns `me`. |
| `GET` / `POST /api/books/{id}/invites {role, phone? \| email?}` | Owner only. With `phone` or `email`: for that person, who signs in with it and accepts in the app (an email invitation is emailed when SMTP is set up; nothing is texted for a number, the owner tells them). With neither: a **family code** (8 letters, 7 days) several people can use. |
| `DELETE /api/books/{id}/invites/{invite_id}` | Cancel an invitation (204). |
| `GET /api/invites/{code}` | `{book_name, role, invited_by, already_member}` |
| `POST /api/invites/accept {code, settings?}` | Join with a code. `404 invite_invalid`, `410 invite_expired`, `409 book_limit`, `409 already_member`. |
| `POST /api/invites/{id}/accept` · `/decline` | Answer an invitation addressed to your mobile number or email. |
| `GET` / `PATCH /api/settings {auto_listen?, read_aloud?}` | Your own settings in the current book (any role). |

Changes to existing shapes: `GET /api/meta` adds `book {id, name, role, member_count}`, `user {id, name}` and `settings`; a transaction adds `created_by: {id, name} | null`; `POST /api/admin/reset` now empties and fills **only the current book** and is owner only; `/api/ai` can answer `error_code` `read_only`, `owner_only` or `not_your_entry`.

Category and account ids are no longer the same for everyone (each book has its own rows): always take ids from `GET /api/meta`.

## Conventions

- Everything is JSON. Send `Content-Type: application/json` on POST and PUT.
- **Money is in rupees** as a plain number: `250`, `199.5`, `-8000`. The server stores paise internally; you never see paise.
- **Dates** are ISO strings: `"2026-11-28"`.
- **Credit card and loan accounts** hold money owed. Their `opening` and `balance` are **negative**, and `is_owed` is `true`. Show `-8000` as "₹8,000 due".
- Account and category names are one field, `name`, stored exactly as sent. Type it in Tamil, English or mixed; the server never translates it.
- `keywords` are for the voice parser. The UI can ignore them.

### Error shape (every non-2xx response)

```json
{
  "detail": "An account named 'cash' already exists.",
  "code": "duplicate_name",
  "field": "name"
}
```

| Field | Meaning |
| --- | --- |
| `detail` | A sentence you may show to the user. |
| `code` | Stable identifier to switch on. Never changes wording. |
| `field` | Present when one input caused it; highlight that field in the form. |
| extra keys | Some codes add more, e.g. `entry_count`. Listed per endpoint below. |

Validation failures (status **422**) use the same shape with `code: "validation_error"`, `field` set to the first bad input, and an `errors` array with every problem.

| Status | When |
| --- | --- |
| 200 | OK |
| 201 | Created (POST) |
| 204 | Deleted, empty body |
| 404 | `code: "not_found"` — the id does not exist |
| 409 | A business rule blocked the change (codes listed per endpoint) |
| 422 | Bad input |

---

## Health

### `GET /api/health`

No body. Use it to show the "Gemini key not set" label in the voice panel header.

```json
{
  "status": "ok",
  "db": "ok",
  "ai_engine": "parser",
  "gemini_key_set": false,
  "version": "0.2.0"
}
```

`ai_engine` is `"gemini"` when a key is set, otherwise `"parser"`. `stt_available` is `true` with a key (`POST /api/stt`, recording → words). `status` becomes `"degraded"` if the database is unreachable.

---

## Meta (call once on app load)

### `GET /api/meta`

No parameters. One call that returns everything the UI needs to boot.

```json
{
  "today": "2026-11-28",
  "default_account_id": 1,
  "ai_engine": "parser",
  "gemini_key_set": false,
  "stt_available": false,
  "accounts": [
    {
      "id": 1, "name": "Cash", "type": "CASH",
      "opening": 6200, "balance": 4275, "is_owed": false, "is_default": true,
      "bill_day": null, "due_day": null,
      "keywords": ["cash", "in hand", "ரொக்கம்", "கையில", "காசு", "கேஷ்", "பணமாக"]
    },
    {
      "id": 2, "name": "Canara Bank", "type": "BANK",
      "opening": 22000, "balance": 40940, "is_owed": false, "is_default": false,
      "bill_day": null, "due_day": null,
      "keywords": ["bank", "canara", "upi", "gpay", "google pay", "phonepe", "paytm", "வங்கி", "கனரா", "பேங்க்", "ஜிபே"]
    },
    {
      "id": 3, "name": "HDFC Card", "type": "CREDIT_CARD",
      "opening": -6400, "balance": -8000, "is_owed": true, "is_default": false,
      "bill_day": 5, "due_day": 25,
      "keywords": ["card", "hdfc", "credit", "கார்டு", "கிரெடிட்"]
    }
  ],
  "categories": [
    { "id": 1, "kind": "EXPENSE", "name": "Food & dining", "key": "food_dining", "color": "--c2", "sort_order": 0,
      "keywords": ["lunch", "dinner", "breakfast", "food", "tea", "coffee", "snack", "hotel", "meal", "tiffin", "biryani", "சாப்பாடு", "உணவு", "டீ", "காபி", "டிபன்"] },
    { "id": 2, "kind": "EXPENSE", "name": "Groceries", "color": "--c3", "sort_order": 1, "keywords": ["..."] },
    { "id": 3, "kind": "EXPENSE", "name": "Vegetables & fruits", "color": "--c8", "sort_order": 2, "keywords": ["..."] },
    { "id": 4, "kind": "EXPENSE", "name": "Milk & dairy", "color": "--c6", "sort_order": 3, "keywords": ["..."] },
    { "id": 5, "kind": "EXPENSE", "name": "House rent", "color": "--c1", "sort_order": 4, "keywords": ["..."] },
    { "id": 6, "kind": "EXPENSE", "name": "Bills & utilities", "color": "--c4", "sort_order": 5, "keywords": ["..."] },
    { "id": 7, "kind": "EXPENSE", "name": "Travel", "color": "--c1", "sort_order": 6, "keywords": ["..."] },
    { "id": 8, "kind": "EXPENSE", "name": "Fuel", "color": "--c7", "sort_order": 7, "keywords": ["..."] },
    { "id": 9, "kind": "EXPENSE", "name": "Medical", "color": "--c5", "sort_order": 8, "keywords": ["..."] },
    { "id": 10, "kind": "EXPENSE", "name": "Education", "color": "--c2", "sort_order": 9, "keywords": ["..."] },
    { "id": 11, "kind": "EXPENSE", "name": "Shopping", "color": "--c3", "sort_order": 10, "keywords": ["..."] },
    { "id": 12, "kind": "EXPENSE", "name": "Clothes", "color": "--c8", "sort_order": 11, "keywords": ["..."] },
    { "id": 13, "kind": "EXPENSE", "name": "Household items", "color": "--c6", "sort_order": 12, "keywords": ["..."] },
    { "id": 14, "kind": "EXPENSE", "name": "Personal care", "color": "--c4", "sort_order": 13, "keywords": ["..."] },
    { "id": 15, "kind": "EXPENSE", "name": "Gift & donation", "color": "--c7", "sort_order": 14, "keywords": ["..."] },
    { "id": 16, "kind": "EXPENSE", "name": "EMI & loan payments", "color": "--c5", "sort_order": 15, "keywords": ["..."] },
    { "id": 17, "kind": "EXPENSE", "name": "Insurance", "color": "--c1", "sort_order": 16, "keywords": ["..."] },
    { "id": 18, "kind": "EXPENSE", "name": "Taxes", "color": "--c2", "sort_order": 17, "keywords": ["..."] },
    { "id": 19, "kind": "EXPENSE", "name": "Entertainment", "color": "--c3", "sort_order": 18, "keywords": ["..."] },
    { "id": 20, "kind": "EXPENSE", "name": "Repairs & maintenance", "color": "--c8", "sort_order": 19, "keywords": ["..."] },
    { "id": 21, "kind": "EXPENSE", "name": "Bank charges", "color": "--c6", "sort_order": 20, "keywords": ["..."] },
    { "id": 22, "kind": "EXPENSE", "name": "Other expenses", "color": "--ink-2", "sort_order": 21, "keywords": ["..."] },
    { "id": 23, "kind": "INCOME", "name": "Salary", "color": "--c1", "sort_order": 22, "keywords": ["..."] },
    { "id": 24, "kind": "INCOME", "name": "Pension", "color": "--c3", "sort_order": 23, "keywords": ["..."] },
    { "id": 25, "kind": "INCOME", "name": "Interest", "color": "--c2", "sort_order": 24, "keywords": ["..."] },
    { "id": 26, "kind": "INCOME", "name": "Government benefit", "color": "--c5", "sort_order": 25, "keywords": ["..."] },
    { "id": 27, "kind": "INCOME", "name": "Gift received", "color": "--c4", "sort_order": 26, "keywords": ["..."] },
    { "id": 28, "kind": "INCOME", "name": "Refund & cashback", "color": "--c6", "sort_order": 27, "keywords": ["..."] },
    { "id": 29, "kind": "INCOME", "name": "Sold items", "color": "--c7", "sort_order": 28, "keywords": ["..."] },
    { "id": 30, "kind": "INCOME", "name": "Other income", "color": "--c8", "sort_order": 29, "keywords": ["..."] }
  ]
}
```

Notes
- `color` is the CSS variable name from the prototype (`--c2`), use it as `var(--c2)`.
- 30 categories are seeded: ids 1–22 are `EXPENSE`, 23–30 are `INCOME`, in this order. Each has a stable `key` (`"food_dining"`): show it in the app language from the i18n files (`categoryNames.<key>`), falling back to `name`. A category a user creates has `key: null` and is shown as its `name`, as typed. They are already sorted. Filter by `kind` for the Add-entry dropdown (expense categories for an expense, income for income).
- Ids are integers assigned by the database. **Do not hard-code them.** The prototype used slugs like `cash` and `food`; the API uses `1`, `2`, `3`.

---

## Accounts

The account object (same in every accounts response):

| Field | Type | Notes |
| --- | --- | --- |
| `id` | int | |
| `name` | string | unique in the book, ignoring case; any language, stored as sent |
| `type` | enum | `CASH`, `BANK`, `DEBIT_CARD`, `UPI`, `CREDIT_CARD`, `LOAN`, `INVESTMENT`, `OTHER` |
| `opening` | number | rupees; negative for card/loan |
| `balance` | number | rupees today = opening + income − expense, plus transfers in − out and loan money (see Transfers, Loans) |
| `is_owed` | bool | true for `CREDIT_CARD` and `LOAN`; show balance as "due" |
| `is_default` | bool | exactly one account is true |
| `bill_day`, `due_day` | int or null | 1–31, credit cards only |
| `due_date` | date or null | credit card with a `due_day`: the next due date, or the one that passed when `overdue` |
| `overdue` | bool | the due day has passed (until the next bill day), money is still owed. A card with a bill day and a due day goes by its bill: overdue when that bill is not fully paid |
| `card_rate` | number | credit cards: % a month charged on a bill not paid in full (0 = none) |
| `late_fee` | number | credit cards: rupees added when less than the minimum due is paid by the due date (0 = none) |
| `charges_from` | date or null | the first bill the charges count for (the last bill day when they were turned on) |
| `bill` | object or null | credit card with a bill day and a due day: the current bill `{date, due_date, next_bill, amount, min_due, paid, unpaid}` (rupees). `min_due` is 5% of the bill, at least ₹100 |
| `keywords` | string[] | voice matching; ignore in UI |

There is no auto-pay: it used to be a flag that hid a card's dues without paying them. A card's bill is paid by entering the payment (a transfer into the card).

### `GET /api/accounts`

No parameters. Returns the same array as `meta.accounts`, with current balances. Use it to refresh the Accounts screen after a change.

```json
[
  { "id": 1, "name": "Cash", "type": "CASH", "opening": 6200, "balance": 4275, "is_owed": false, "is_default": true, "...": "..." },
  { "id": 2, "name": "Canara Bank", "type": "BANK", "opening": 22000, "balance": 40940, "is_owed": false, "is_default": false, "...": "..." },
  { "id": 3, "name": "HDFC Card", "type": "CREDIT_CARD", "opening": -6400, "balance": -8000, "is_owed": true, "is_default": false, "...": "..." }
]
```

### `POST /api/accounts` — add account

Request body (the same body is used for PUT):

| Field | Required | Notes |
| --- | --- | --- |
| `name` | yes | 1–60 chars, trimmed |
| `type` | no, default `CASH` | one of the enum values above. Leave it out for a cash account; on PUT, leaving it out keeps the current type. |
| `opening` | no, default 0 | **Always send a positive number.** For `CREDIT_CARD`/`LOAN` it means "amount owed" and the server stores it negative. |
| `is_default` | no, default false | `true` makes this the default and clears the old one |
| `bill_day`, `due_day` | no | kept only when `type` is `CREDIT_CARD`; ignored otherwise |
| `card_rate`, `late_fee` | no, default 0 | credit cards only: % a month (0–10) and rupees. Need `bill_day` and `due_day` (422 `need_bill_days`) |

**Credit card charges** (app/cards.py). Each bill day, the bill is what is owed on the card
that day. Money coming in after it (payments, refunds) pays it. Not paid in full by the due
date: interest on the unpaid part, day by day (`card_rate` x 12 / 365 a day) from the bill
day to the next one, added on the next bill day. Less than the minimum due paid by the due
date: `late_fee`, the day after. Both are expense entries on the card (`auto: "INTEREST"` /
`"LATE_FEE"`, categories "Interest paid" / "Bank charges"), worked out again whenever the
card's entries or transfers change and by the daily job; they can't be edited (409
`auto_entry`). Simpler than a bank: spending after a bill earns no
interest, and no GST.
| `keywords` | no | leave it out; the server derives them from the name |

Example: a second cash account (only the name is needed)

```json
POST /api/accounts
{ "name": "Kitchen box" }

→ 201
{ "id": 4, "name": "Kitchen box", "type": "CASH", "opening": 0, "balance": 0,
  "is_owed": false, "is_default": false, "bill_day": null, "due_day": null, "keywords": ["kitchen", "box"] }
```

Example: a bank account

```json
POST /api/accounts
{ "name": "SBI Savings", "type": "BANK", "opening": 15000 }
```

```json
201 Created
{
  "id": 4, "name": "SBI Savings", "type": "BANK",
  "opening": 15000, "balance": 15000, "is_owed": false, "is_default": false,
  "bill_day": null, "due_day": null, "keywords": ["sbi", "savings"]
}
```

Example: a credit card, user typed "3000 owed"

```json
POST /api/accounts
{ "name": "ICICI Card", "type": "CREDIT_CARD", "opening": 3000, "bill_day": 10, "due_day": 28 }
```

```json
201 Created
{ "id": 5, "name": "ICICI Card", "type": "CREDIT_CARD", "opening": -3000, "balance": -3000, "is_owed": true,
  "is_default": false, "bill_day": 10, "due_day": 28, "keywords": ["icici", "card"] }
```

Errors

| Status | `code` | When | Extra |
| --- | --- | --- | --- |
| 409 | `duplicate_name` | name already used (case-insensitive) | `field: "name"` |
| 422 | `validation_error` | empty name, unknown type, negative opening, day outside 1–31 | `field` |

### `PUT /api/accounts/{id}` — edit account

Same body as POST. Send the **full** object, not just the changed field. For a card or loan, `opening` is again the positive amount owed.

```json
PUT /api/accounts/2
{ "name": "Canara Savings", "type": "BANK", "opening": 22000, "is_default": false }
```

```json
200 OK
{ "id": 2, "name": "Canara Savings", "type": "BANK",
  "opening": 22000, "balance": 40940, "is_owed": false, "is_default": false,
  "bill_day": null, "due_day": null, "keywords": ["canara", "savings", "கனரா"] }
```

`balance` in the response is "balance today, after all entries", which the edit form shows.

Errors

| Status | `code` | When | Extra |
| --- | --- | --- | --- |
| 404 | `not_found` | no such id | |
| 409 | `duplicate_name` | renamed to another account's name | `field: "name"` |
| 409 | `default_required` | tried to set `is_default: false` on the current default. To move the default, set `is_default: true` on another account instead. | `field: "is_default"` |
| 422 | `validation_error` | bad input | `field` |

### `DELETE /api/accounts/{id}` — delete account

No body.

```
DELETE /api/accounts/4
→ 204 No Content
```

If the deleted account was the default, the oldest remaining account becomes default. Re-fetch `/api/accounts` after a delete.

Errors

| Status | `code` | When | Extra |
| --- | --- | --- | --- |
| 404 | `not_found` | no such id | |
| 409 | `account_in_use` | entries still use the account | `entry_count` — show it: "HDFC Card still has 4 entries" |
| 409 | `last_account` | it is the only account left | |

```json
409 Conflict
{ "detail": "'HDFC Card' still has 4 entries. Move or delete them first.", "code": "account_in_use", "entry_count": 4 }
```

---

## Transactions (entries)

The entry object (same in every transactions response):

| Field | Type | Notes |
| --- | --- | --- |
| `id` | int | |
| `type` | enum | `EXPENSE` or `INCOME` |
| `amount` | number | rupees, always positive |
| `account_id` | int | id from `meta.accounts` |
| `category_id` | int | id from `meta.categories`; its `kind` always equals `type` |
| `date` | string | `"2026-11-28"` |
| `note` | string | may be `""` |
| `source` | enum | `AI_SPEECH` (spoken), `AI_TEXT` (typed in the voice panel), `FORM` (add form). Drives the small "how it was added" tag on each row. |
| `ai_request_id` | int or null | set when saved from a voice card |
| `created_at` | string | server timestamp |

Look up the account and category names from the `/api/meta` lists by id; the entry carries only ids.

### `GET /api/transactions` — Entries list with filters and totals

Query parameters, all optional:

| Param | Values | Default | Notes |
| --- | --- | --- | --- |
| `period` | `today`, `yesterday`, `week`, `prevWeek`, `month`, `lastMonth`, `all`, `custom` | `month` | Same names as the prototype. Weeks start Monday. |
| `from`, `to` | `YYYY-MM-DD` | | Giving either one switches to `custom`. If swapped, the server fixes the order. Missing `from` = 1st of this month, missing `to` = today. |
| `account_id` | int | | one account |
| `category_id` | int | | one category |
| `type` | `EXPENSE`, `INCOME` | | the All / Expense / Income switch |
| `limit` | 1–1000 | 500 | page size |
| `offset` | ≥ 0 | 0 | |

Example: this week, Cash only

```
GET /api/transactions?period=week&account_id=1
```

```json
200 OK
{
  "range": { "from": "2026-11-23", "to": "2026-11-28" },
  "totals": { "income": 0, "expense": 830, "net": -830 },
  "count": 10,
  "items": [
    { "id": 2, "type": "EXPENSE", "amount": 20, "account_id": 1, "category_id": 1, "date": "2026-11-28",
      "note": "Tea", "source": "AI_SPEECH", "ai_request_id": null, "created_at": "2026-11-28T10:26:01" },
    { "id": 1, "type": "EXPENSE", "amount": 30, "account_id": 1, "category_id": 4, "date": "2026-11-28",
      "note": "Morning milk", "source": "AI_SPEECH", "ai_request_id": null, "created_at": "2026-11-28T10:26:01" }
  ]
}
```

Notes
- `range` is the date range actually used. Show it above the totals ("23 Nov – 28 Nov"). For `period=all` both values are `null`.
- `totals` and `count` cover **everything that matches the filters**, not just the current page. `net` = income − expense ("left over").
- Items come newest first (date desc, then id desc). Group them by `date` on the client for the day headers; the daily spend total is the sum of `EXPENSE` items in that group.

Errors

| Status | `code` | When |
| --- | --- | --- |
| 422 | `validation_error` | unknown `period` (`field: "period"`), bad date format, bad `type` |

### `POST /api/transactions` — add entry (form or confirmed voice card)

| Field | Required | Notes |
| --- | --- | --- |
| `type` | yes | `EXPENSE` or `INCOME` |
| `amount` | yes | rupees, > 0 and ≤ 1,00,00,000 |
| `account_id` | yes | must exist |
| `category_id` | yes | must exist and its `kind` must equal `type` |
| `date` | yes | `YYYY-MM-DD` |
| `note` | no, default `""` | ≤ 200 chars, trimmed |
| `source` | no, default `FORM` | send `AI_SPEECH` or `AI_TEXT` when saving a voice card |
| `ai_request_id` | no | the `request_id` returned by `POST /api/ai`; marks that request CONFIRMED (or EDITED if the user corrected the card) and links the two |

```json
POST /api/transactions
{ "type": "EXPENSE", "amount": 200, "account_id": 1, "category_id": 1, "date": "2026-11-28", "note": "Lunch", "source": "AI_SPEECH" }
```

```json
201 Created
{ "id": 35, "type": "EXPENSE", "amount": 200, "account_id": 1, "category_id": 1, "date": "2026-11-28",
  "note": "Lunch", "source": "AI_SPEECH", "ai_request_id": null, "created_at": "2026-11-28T11:27:26" }
```

Account balances change immediately; re-fetch `/api/accounts` or `/api/summary` if they are on screen.

Errors

| Status | `code` | When | `field` |
| --- | --- | --- | --- |
| 422 | `validation_error` | missing field, amount ≤ 0 or too large, bad date | the field |
| 422 | `unknown_account` | `account_id` does not exist | `account_id` |
| 422 | `unknown_category` | `category_id` does not exist | `category_id` |
| 422 | `category_kind_mismatch` | e.g. `INCOME` entry with the Food category | `category_id` |
| 422 | `unknown_request` | `ai_request_id` does not exist | `ai_request_id` |

```json
422
{ "detail": "'Food & dining' is an expense category and cannot be used for an income entry.", "code": "category_kind_mismatch", "field": "category_id" }
```

### `PUT /api/transactions/{id}` — edit entry

Same body and same validation as POST. Send the full object. `ai_request_id` is ignored on edit.

```json
PUT /api/transactions/35
{ "type": "EXPENSE", "amount": 250, "account_id": 2, "category_id": 1, "date": "2026-11-28", "note": "Lunch", "source": "AI_SPEECH" }
```

```json
200 OK
{ "id": 35, "type": "EXPENSE", "amount": 250, "account_id": 2, "category_id": 1, "date": "2026-11-28",
  "note": "Lunch", "source": "AI_SPEECH", "ai_request_id": null, "created_at": "2026-11-28T11:27:26" }
```

404 `not_found` when the id does not exist, plus the same 422 codes as POST.

### `DELETE /api/transactions/{id}` — delete or undo

```
DELETE /api/transactions/35               (delete from the Entries list)
DELETE /api/transactions/35?reason=undo   (the voice panel's "undo" within 10 seconds)
→ 204 No Content
```

`reason=undo` also marks the linked voice request as UNDONE in the usage log. Otherwise the two calls behave the same. 404 `not_found` if already deleted.

---

## Transfers (money moved between accounts)

A transfer changes both balances and is neither spending nor income, so it is never in
the totals of `/api/transactions` or `/api/summary`. The usual balance rules apply to both
sides: the account the money leaves may not go below zero (`not_enough_balance`), and a
credit card may not be paid more than is due (`more_than_due`). Roles as for entries.

| Call | Notes |
|---|---|
| `GET /api/transfers?period=&from=&to=&account_id=` | `{range, count, items}`; `account_id` matches either side |
| `GET /api/transfers/{id}` | one transfer |
| `POST /api/transfers` | body `{amount, from_account_id, to_account_id, date, note?}`; 422 `same_account`, `unknown_account` |
| `PUT /api/transfers/{id}` | same full body |
| `DELETE /api/transfers/{id}` | 204 |

Item: `{id, amount, from_account_id, to_account_id, date, note, created_at, created_by}`.

---

## Loans (each loan is an account)

Every loan with a person or a bank is an account of type `LOAN` with a direction:
**lent** (money to come back: a positive balance) or **borrowed** (money to give back: a
negative balance). Money given, payments and top-ups are **transfers** between the loan and
a cash / bank account, so they are never spending or income. Interest is added by the
server as entries on the loan account: **income "Interest"** when lent, **expense "Interest
paid"** when borrowed (`auto: "INTEREST"`); a write-off is "Other expenses" (lent) or "Other
income" (borrowed). A book made before "Interest paid" existed gets it at server start, and
loan entries filed under another category are moved then. These entries can't be edited or
deleted (409 `auto_entry`); change the loan instead.

- **Interest:** `rate` % per `rate_period` (`MONTH` / `YEAR`), `interest_kind` `SIMPLE`
  (on the loan amount still owed) or `COMPOUND` (unpaid interest earns interest too). It
  is added on `interest_day` of each month (default: the day the loan started) and on the
  day of every payment. A daily job (00:05) adds what is due; `VOXPENSE_JOBS=0` turns it off.
- **Payments clear interest first**, then the loan amount. Paying more than is owed is
  refused (422 `more_than_owed`, with `owed` and `date`). A loan that reaches zero is
  **settled** (closed); lending more on it reopens it.
- **Any change** (a back-dated payment, a new rate, a deleted transfer) works the loan out
  again from its first day, so the interest entries always match.
- **Close** = write off what is still owed on a date (an expense when lent, income when
  borrowed); **reopen** removes the write-off.
- `/api/accounts` lists loan accounts too (`loan_direction`, `closed`, `closed_on`); net
  worth is the sum of all balances. `PUT /api/accounts/{id}` on a loan answers 409
  `use_loans`; entries can't use a loan account (422 `loan_account`); a transfer between
  two loans is refused (422 `two_loans`).

| Call | Notes |
|---|---|
| `GET /api/loans` | `{totals, items}`; each item is a `LoanOut` (below) |
| `GET /api/loans/match?direction=&name=&rate=...` | the open loan a new one would join (same direction, same name ignoring a trailing number, same terms), or `null` |
| `GET /api/loans/{id}` | one `LoanOut` |
| `POST /api/loans` | `{direction, name, amount, date, account_id?, rate?, rate_period?, interest_kind?, interest_day?, due_date?, note?, loan_account_id?, new_loan?}`. With `loan_account_id`: money added to that loan; a written-off loan is opened again (422 `direction_mismatch`, `need_account`). Without it, when an open loan matches: **409 `same_loan`** with `loan_account_id`, `name`, `owed`, so the app can ask "add to it or make a new loan?"; send `new_loan: true` for a new one (named "Ravi 2"). No `account_id`: an existing loan, entered as its opening amount (no money moves). Returns the `LoanOut` (201). |
| `PUT /api/loans/{id}` | the terms (`name, rate, rate_period, interest_kind, interest_day, due_date, note`); `opening` and `start_date` only for a loan entered without moving money. Interest is worked out again. |
| `DELETE /api/loans/{id}` | the loan account with its transfers and interest entries (204) |
| `GET /api/loans/{id}/split?amount=&date=&replacing=` | preview of a payment: `{amount, interest, principal, owed_before, left_after}` |
| `POST /api/loans/{id}/payments` | `{amount, account_id, date, kind: "PAYMENT"|"TOPUP", note?}`: money back (or given more); a transfer with its split |
| `POST /api/loans/{id}/close` | `{date}`: write off what is owed then; 409 `loan_closed` |
| `POST /api/loans/{id}/reopen` | removes the write-off; 409 `not_written_off` |

`LoanOut`: `id, name, direction, balance, owed, principal, interest_unpaid, interest_pending
(added at the next interest day), total_due, interest_total, given_total, repaid_total, rate,
rate_period, interest_kind, interest_day, start_date, due_date, note, opening, overdue,
days_overdue, closed, close_kind (SETTLED | WRITTEN_OFF), closed_on, payment_count, created_by`.

Transfers that touch a loan carry `loan_interest` and `loan_principal` (the split).

### `GET /api/accounts/{id}/statement?period=&from=&to=` — one account's statement

For any account, loans included. `period` as elsewhere (default `all`). Returns
`{account, range, opening_balance, closing_balance, money_in, money_out, rows, loan}`:
rows newest first, each `{kind: OPENING|INCOME|EXPENSE|TRANSFER_IN|TRANSFER_OUT, id, date,
amount (+ in, − out), balance (running), note, category_id, other_account_id, auto,
loan_interest, loan_principal, created_by}`. `loan` is the `LoanOut` for a loan account.

---

## Summary (Home screen)

### `GET /api/summary` — one call for the whole Home screen

Query parameters: `period`, `from`, `to`, exactly as in `GET /api/transactions` (default `month`).

```
GET /api/summary?period=month
```

```json
200 OK
{
  "range": { "from": "2026-11-01", "to": "2026-11-28" },
  "income": 25000,
  "expense": 9585,
  "left": 15415,
  "by_category": [
    { "id": 2, "amount": 4200, "share": 43.8 },
    { "id": 8, "amount": 1860, "share": 19.4 },
    { "id": 6, "amount": 1100, "share": 11.5 },
    { "id": 1, "amount": 850, "share": 8.9 }
  ],
  "by_account": [
    { "id": 2, "amount": 6060, "share": 63.2 },
    { "id": 1, "amount": 1925, "share": 20.1 },
    { "id": 3, "amount": 1600, "share": 16.7 }
  ],
  "balances": [
    { "account_id": 1, "balance": 4275, "is_owed": false },
    { "account_id": 2, "balance": 40940, "is_owed": false },
    { "account_id": 3, "balance": -8000, "is_owed": true }
  ],
  "recent": [
    { "id": 2, "type": "EXPENSE", "amount": 20, "account_id": 1, "category_id": 1, "date": "2026-11-28", "note": "Tea", "source": "AI_SPEECH", "ai_request_id": null, "created_at": "..." },
    { "id": 1, "type": "EXPENSE", "amount": 30, "account_id": 1, "category_id": 4, "date": "2026-11-28", "note": "Morning milk", "source": "AI_SPEECH", "ai_request_id": null, "created_at": "..." }
  ]
}
```

| Field | What to show |
| --- | --- |
| `range` | the dates in use, above the totals |
| `expense` | the big "spent" number |
| `income`, `left` | the two smaller numbers; `left` = income − expense and can be negative |
| `by_category` | the **Spending by category** table: `id` is a `category_id`, `amount` in rupees, `share` is percent of `expense` (draw the small bar from it). Only categories with spending, biggest first. The total row is `expense`. |
| `by_account` | the **Spending by account** table, same shape with `account_id`s. |
| `balances` | every account's balance **today**, not limited to the period. `is_owed` true → show as "₹8,000 due". Cards also carry `due_date` and `overdue`. |
| `loans` | loans with people, today: `{lent, borrowed, overdue_count, open_count}` (amounts still owed, with interest). |
| `recent` | the 8 newest entries across all time, same shape as `/api/transactions` items. |

Notes
- Look up names and colours by id in the lists from `/api/meta` (`categories[].color` is the CSS variable for the table bar).
- Shares are rounded to one decimal and may sum to 99.9 or 100.1.
- When the period has no entries, `expense`, `income` and `left` are `0` and both tables are empty arrays.

Errors: 422 `validation_error` with `field: "period"` for an unknown period name.

---

## Voice (the AI panel)

The loop, from the frontend's point of view:

1. User speaks or types. Send the text to `POST /api/ai`.
2. The reply is one of four `action`s. Speak `speak_text` and render:
   - `ask`: show the question and the `options` as big buttons; send the user's answer back with the same `request_id` and the returned `card` as `pending`.
   - `confirm`: show the card. "Yes" → `POST /api/transactions` with the card plus `source` and `ai_request_id`. "No" → `PATCH /api/ai-requests/{id}` with `CANCELLED`. Anything else ("make it 250") → send it to `POST /api/ai` again with the same `request_id` and the card as `pending`; you get a new `confirm`.
   - `answer`: speak it, show `answer.amount` and the `breakdown` as a small chart.
   - `error`: speak it. On the second `not_understood` in a row, offer the form and `PATCH` the request to `FAILED`.
3. After a save, keep the entry id for 10 seconds. "Undo" → `DELETE /api/transactions/{id}?reason=undo`.

Yes / no / undo / close words are recognised on the frontend (as in the prototype), not by the server.

**Loans, transfers, statements, books and sharing (10 Dec, changed 13 Dec).** These are
understood like everything else: Gemini first (its `loan`, `transfer`, `account_report` and
`book` tools; it is given the book's loans and the person's books), then Gemma, then the
rule-based parser, whose rules for them are in `app/ai/money_talk.py` (English, Tamil and
Tanglish: "lent 5000 to Ravi at 2% a month", "ரவி 2000 திருப்பி கொடுத்தான்", "how much
interest did I pay this year", "switch to amma book", "how do I share my book"). With no key
the parser is the only step. The replies use these shapes:

- `action: "confirm", op: "call"` with `call: {method, path, body, done_text, open}`: a loan,
  payment, top-up, transfer, rate change, close, reopen or delete. "Yes" → the app calls
  `method /api{path}` with `body`, then says `done_text` and offers `open` (`{id}` = the id
  the call returned) as a button. Nothing is saved before that.
- `action: "info"` with `links: [{label, to?, book_id?}]`: an answer (what Ravi owes, loan
  interest paid / received, overdue loans, net worth, a statement's totals, the open book,
  members, my role). A link opens a screen (`to`) or switches book (`book_id`).
- `action: "ask"` with `money: {kind, args}` and `missing` one of `loan_name`, `amount`, `loan`,
  `to_account`, `from_account`, `account`, `loan_change`: a loan, payment or transfer with a
  detail that can't be guessed ("lent money to Ravi": how much?; "transfer 500": to which
  account?). Speak the question, show `options` (loans or accounts) as buttons, and send the
  answer to `POST /api/ai` with the same `request_id` and `money` unchanged (a tapped button:
  also `pick: {field: <missing>, id}`). A `confirm` with `op: "call"` carries `money` too:
  anything said that isn't yes / no ("make it 3000", "from bank", "no, I borrowed it") goes
  back the same way and a new `confirm` comes. `money` is checked on the server (only known
  kinds and fields, ids of this book).
- What was not said but has a default is filled in and read out in the confirm: the account
  ("Cash (your default account)"), the date (today), interest ("with no interest"), and lent
  rather than borrowed when the words don't tell. An account that doesn't have the money is
  not offered: the reply says so and asks for another.
- `action: "control"`, `intent: "open"`, `target` a path (`/settings/books`, `/settings/family`,
  `/accounts/new`, `/accounts`): something only a screen can do (a new book, an invite link).
  `intent: "switch_book"`, `target_id`: the book to open.

A viewer gets `action: "error"`, `error_code: "read_only"` for anything that would change the book; questions
are answered. Normal entries ("home loan EMI 18500", "rent 15000 by bank transfer", "FD
interest 500") are not taken by these rules and go on as before.

### `POST /api/ai`

| Field | Required | Notes |
| --- | --- | --- |
| `text` | yes | what was spoken or typed, 1–500 chars |
| `mode` | no, default `speech` | `speech` or `text`; only used for the usage log |
| `lang` | no, default `en` | app language for the reply: `en` or `ta`. Replies always come in this language, whatever language was spoken. |
| `request_id` | follow-ups only | the id from the previous reply, so one spoken sentence with its follow-ups is one row in the log |
| `pending` | follow-ups only | the `card` from the previous reply, unchanged |
| `history` | no | earlier turns `[{"role": "user"|"assistant", "text": "..."}]`; used by Gemini, ignored by the parser |
| `money` | loan / transfer follow-ups only | the `money` from the previous reply, unchanged |

Response fields (always present: `action`, `request_id`, `engine`, `speak_text`):

| Field | When | Meaning |
| --- | --- | --- |
| `engine` | always | `parser` (no key), `gemini`, `gemini-backup` (the second model answered), or `tap` (an option button) |
| `card` | ask, confirm | the entry so far: `type`, `amount`, `account_id`, `category_id`, `date`, `note`; unknown fields are `null` |
| `missing` | ask | `amount`, `account` or `category`, asked in that order, one at a time |
| `options` | ask | `[{id, label}]` for account/category questions, labels in the app language; empty for `amount` |
| `unusual`, `usual_amount` | confirm | `true` when amount > 10× the category's usual (median) amount; show a warning on the card. `speak_text` already starts with the extra check. |
| `answer` | answer | `metric` (`total_expense`, `total_income`, `balance`), `period`, `range`, `amount`, `account_id`, `category_id`, `breakdown` (top 5 categories `[{id, amount, share}]`, for total_expense only) |
| `wording` | answer | `ai` when Gemini wrote `speak_text` from the computed facts, `template` when the fixed sentence was used (no key, `AI_WORDING=false`, no reply within 4 s, or the sentence failed the number check). Show `answer` the same way either way. |
| `error_code` | error | `not_understood` or `ai_busy` |

The server never saves anything from this call. The card's ids are already validated: they exist and the category's kind matches the type.

**How `speak_text` is written.** Cards, questions back, errors and small talk use fixed sentences (`app/ai/templates.py`), so they are short and predictable. Answers to questions are different: the numbers are computed by the server, then Gemini puts them into one or two natural sentences in the app language, and may add the one comparison the server also computed (the same figure for the previous period: "1310 rupees more than last month") or the top category. Every number in the sentence must appear in the computed facts, else the template sentence is used; the same happens when Gemini takes more than 4 seconds or fails. Digits are turned into words before the sentence is sent, as the templates do, because the Tamil voice reads digits badly. The `answer` object is the same in both cases and is the one to render.

#### Example: a complete sentence

```json
POST /api/ai
{ "text": "Lunch 200 rupees, paid in cash", "mode": "speech", "lang": "en" }
```

```json
200 OK
{
  "action": "confirm", "request_id": 7, "engine": "parser",
  "speak_text": "two hundred rupees, Food, from Cash, today. Shall I save it?",
  "card": { "type": "EXPENSE", "amount": 200, "account_id": 1, "category_id": 1, "date": "2026-11-28", "note": "Lunch" },
  "missing": null, "options": [], "unusual": false, "usual_amount": 180, "answer": null, "error_code": null
}
```

User says yes:

```json
POST /api/transactions
{ "type": "EXPENSE", "amount": 200, "account_id": 1, "category_id": 1, "date": "2026-11-28", "note": "Lunch", "source": "AI_SPEECH", "ai_request_id": 7 }
```

#### Example: a follow-up

```json
POST /api/ai
{ "text": "Lunch 200", "mode": "speech", "lang": "en" }
```

```json
{
  "action": "ask", "request_id": 8, "engine": "parser", "missing": "account",
  "speak_text": "Which account? Cash, Canara Bank or HDFC Card",
  "card": { "type": "EXPENSE", "amount": 200, "account_id": null, "category_id": 1, "date": "2026-11-28", "note": "Lunch" },
  "options": [ { "id": 1, "label": "Cash" }, { "id": 2, "label": "Canara Bank" }, { "id": 3, "label": "HDFC Card" } ]
}
```

User says "cash" (or taps the button; send the label or the word, the server matches it):

```json
POST /api/ai
{ "text": "cash", "mode": "speech", "lang": "en", "request_id": 8,
  "pending": { "type": "EXPENSE", "amount": 200, "account_id": null, "category_id": 1, "date": "2026-11-28", "note": "Lunch" } }
```

```json
{ "action": "confirm", "request_id": 8, "engine": "parser",
  "speak_text": "two hundred rupees, Food, from Cash, today. Shall I save it?",
  "card": { "type": "EXPENSE", "amount": 200, "account_id": 1, "category_id": 1, "date": "2026-11-28", "note": "Lunch" },
  "unusual": false, "usual_amount": 180 }
```

#### Example: a correction after the confirm card

Send the confirm card back as `pending` with the correction. The reply is a new `confirm`; the old card should be marked "Changed" in the conversation.

```json
{ "text": "make it 250", "mode": "speech", "lang": "en", "request_id": 8, "pending": { "...the confirm card..." } }
→ { "action": "confirm", "card": { "amount": 250, "account_id": 1, "category_id": 1, "..." : "..." }, "speak_text": "two hundred fifty rupees, Food, from Cash, today. Shall I save it?" }
```

#### Example: unusual amount

```json
{ "text": "milk 3000 cash", "lang": "en" }
→ { "action": "confirm", "unusual": true, "usual_amount": 30,
    "speak_text": "That's three thousand rupees. Is that right? three thousand rupees, Milk, from Cash, today. Shall I save it?" }
```

#### Example: a question, Tamil app language

```json
{ "text": "இந்த மாதம் எவ்வளவு செலவு?", "mode": "speech", "lang": "ta" }
```

```json
{
  "action": "answer", "request_id": 9, "engine": "parser",
  "speak_text": "இந்த மாதம் 9785 ரூபாய் செலவு.",
  "answer": { "metric": "total_expense", "period": "month", "range": { "from": "2026-11-01", "to": "2026-11-28" },
              "amount": 9785, "account_id": null, "category_id": null,
              "breakdown": [ { "id": 2, "amount": 4200, "share": 42.9 }, { "id": 8, "amount": 1860, "share": 19.0 } ] }
}
```

Balance questions ("What is my cash balance?") return `metric: "balance"` with `account_id` and `amount`; for a card the amount is negative and `speak_text` says "You owe …".

#### Example: not understood

```json
{ "text": "hello there", "lang": "en" }
→ { "action": "error", "error_code": "not_understood", "request_id": 10, "speak_text": "Sorry, I didn't catch that. Please say it again." }
```

Errors: 422 `validation_error` for empty text, `lang` outside `en`/`ta`, or `mode` outside `speech`/`text`.

---

## Usage log (Settings)

### `GET /api/ai-requests?limit=50`

Newest first. One row per spoken sentence including its follow-ups.

```json
[
  { "id": 9, "at": "2026-11-28T12:40:11", "mode": "SPEECH", "lang": "ta", "action": "fetch", "outcome": "ANSWERED",
    "followups": 0, "edited": false, "engine": "parser", "latency_ms": 4, "transaction_id": null },
  { "id": 8, "at": "2026-11-28T12:39:50", "mode": "SPEECH", "lang": "en", "action": "create", "outcome": "CONFIRMED",
    "followups": 1, "edited": false, "engine": "parser", "latency_ms": 3, "transaction_id": 36 }
]
```

| Field | Values |
| --- | --- |
| `mode` | `SPEECH`, `TEXT` |
| `lang` | script of what was spoken: `en`, `ta`, `mixed` (not the app language) |
| `action` | `create`, `fetch`, `unknown`, or `null` |
| `outcome` | `PENDING` → `CONFIRMED`, `EDITED`, `CANCELLED`, `FAILED`, `ANSWERED`, `UNDONE` |
| `followups` | how many extra turns the sentence needed |

Outcomes are set by the server for ANSWERED, CONFIRMED, EDITED and UNDONE. The frontend reports the other two:

### `PATCH /api/ai-requests/{id}`

```json
{ "outcome": "CANCELLED" }          // user said no
{ "outcome": "UNDONE" }             // a voice edit or delete was taken back (a new entry undone uses DELETE ?reason=undo)
{ "outcome": "FAILED", "followups": 1 }   // not understood twice, form offered
```

Returns the updated row. 404 `not_found`; 422 for any other outcome value.

---

## Admin

### `POST /api/admin/reset` — Settings › Load sample data

No body. Deletes every entry, account, category and log row, then loads the sample book dated from today. **This is the only way sample entries get into the book**: a fresh server has just the Cash account and the 30 categories, so call this once before a demo or before running the rest of this collection.

```json
200 OK
{ "status": "reset", "accounts": 3, "categories": 30, "transactions": 34, "ai_requests": 0 }
```

Re-fetch `/api/meta` afterwards: ids are reassigned. Returns 403 `reset_disabled` on a production server that has not set `ALLOW_RESET=true`.
