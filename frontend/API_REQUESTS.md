# API requests from the frontend

Gaps and questions found while connecting the React app to the "Voxpense API reference"
(`docs/API.md` on the `patch_expense_entries` branch). Everything below was checked against that branch running locally (last at commit 712df7c).
The frontend already works around each one; the workaround is noted so it can be removed once the server changes.

Status key: **Needed** — the app is limited until it changes. **Asked** — a question; the app works either way.

---

## 1. `GET /api/transactions/{id}` — Needed

**Why:** the Edit transaction screen (`/entries/:id/edit`) loads one transaction. Opened from a list it receives the row, but after a page reload, or from a shared link, it has nothing to load it from.

**Workaround now:** fetch `GET /api/transactions?period=all&limit=1000` and find the id (`src/api/index.js`, `getTransaction`). This breaks after 1,000 transactions and downloads far more than needed.

**Request:** `GET /api/transactions/{id}` returning the transaction object, `404 not_found` if missing.

---

## 2. A fresh server has no categories — Done (712df7c)

A new book now starts with a default Cash account and the 30 categories, so **Start empty** can save a transaction straight away. Category add / edit / delete (`POST/PUT/DELETE /api/categories`) is still needed later for Settings › Categories.

---

## 3. A way to load sample data that isn't blocked in production — Needed

**Why:** the "Start with sample data?" prompt calls `POST /api/admin/reset`. On a production server without `ALLOW_RESET=true` it returns `403 reset_disabled`, so a first-time user on the live link can't get sample data. It also wipes everything, which is more than a first-run prompt needs.

**Request:** an endpoint that loads the sample book **only when the book is empty** (for example `POST /api/sample-data`, `409` if data already exists), allowed in production.

**Workaround now:** the prompt shows "This server doesn't allow loading sample data." on `reset_disabled`.

---

## 4. The server fills itself with sample data on start — Done (712df7c)

`SEED_ON_START` is gone; sample transactions are only loaded by `POST /api/admin/reset`. The prompt now appears on a fresh server (it warns that loading replaces accounts only when the user added more than the default Cash).

---

## 5. An "is the book empty?" flag in `/api/meta` — Asked

**Why:** the app shows the sample-data prompt while the book has no transactions, which takes an extra `GET /api/transactions?period=all&limit=1` on every load just to read `count`.

**Request:** `meta.transaction_count` (or `meta.is_empty`) so `/api/meta` alone answers it.

---

## 6. Categories: a stable key — Done (branch feature/ai-chat-flow)

The server now seeds the agreed 30 categories (712df7c), and every one gets its icon. Still missing: a stable key.

**Workaround now:** the icon is picked from a slug of `name` ("Food & dining" → `food_dining.svg`, `src/utils/categories.js`, `categoryKey`). Once categories can be renamed, a renamed one would lose its icon.

**Request:** add a stable `key` (e.g. `"food_dining"`) to each category that never changes when the name changes. The frontend will switch from the slug to `key`.

**Done:** `meta.categories[].key` is set for the 30 system categories and `null` for ones a user creates. `categoryKey` uses it for icons, and `categoryName` shows system categories in the app language from `categoryNames` in the i18n files; user categories show as typed.

---

## 6a. Category names in Tamil — Asked

712df7c replaced `name_en` / `name_ta` with one `name`, stored as typed. That's right for accounts (the user names them), but the 30 built-in categories now only have English names, so a Tamil user sees "Food & dining" in an otherwise Tamil app.

**Question:** keep a Tamil name for the built-in categories (e.g. `name_ta`, or translate by `key` in the frontend once #6 lands)? With `key`, the frontend can carry the Tamil names itself and no server change is needed.

---

## 7. Category `color` — Asked

**Why:** `color` is a CSS variable name from the prototype (`--c2`). The app has its own colour per category icon (picked so the icon stays readable on its tinted circle) and doesn't define `--c1`…`--c8`.

**Question:** can `color` be dropped, or should it become a hex value the app uses instead of its own?

---

## 8. 404 for an unknown address has no `code` — Asked

`GET /api/transactions/1` (a route that doesn't exist) answers `{"detail": "Not found"}` with no `code`, unlike the documented error shape. Harmless for the app today; worth making every error follow the same shape.

---

## 9. Paging on `GET /api/transactions` — Asked

The History screen asks for `limit=500` and, when `count` is larger, says "Showing the newest 500 of N transactions. The totals include all of them." That's fine for now. If books grow past that, the app will add a "Show more" button using `offset`; no server change needed.

---

## Handled in the frontend (no change needed)

- **Period names:** the app's "Previous month" is sent as `period=lastMonth`.
- **Money owed:** the account form always sends `opening` as a positive number and shows `is_owed` balances as "₹8,000 due".
- **One default account:** the account form disables the "Use as default account" box on the current default (the server answers `409 default_required` otherwise) and explains that another account has to be made the default.
- **Credit card fields:** `bill_day`, `due_day`, `card_rate` and `late_fee` are edited in the account form (auto-pay was removed: it never paid anything). The server returns `due_date` and `overdue` for a card (also in the summary's `balances`), shown as "Due on …" and an Overdue badge.
- **Names:** accounts and categories are shown by `name` exactly as stored; the account form sends `name` (the server's `duplicate_name` now names `field: "name"`).
- **Errors:** `duplicate_name`, `default_required`, `account_in_use` (with `entry_count`), `last_account`, `not_found`, `reset_disabled` and field errors (`field`) have their own messages in English and Tamil; anything else shows a general "Couldn't save…" message.

---

## Login, books and sharing (added with the frontend, on `feature/accounts-books-sharing`)

Built together with the server on this branch, so nothing is outstanding. The contract is in `docs/API.md` under "Signing in, books and sharing". What the frontend relies on:

- the session cookie (no token in the page), and `401 auth_required` to show the login screen;
- `X-Book-Id` on every data call, sent from `src/api/index.js`;
- `created_by` on transactions for "added by", and `book.role` in `/api/meta` and `/api/auth/me` for hiding what a role cannot do (the server enforces the same rules);
- `GET/PATCH /api/settings` for auto-listen and read-aloud per person per book.
- `PATCH /api/auth/me {lang}` for the app language, per person (the same in every book).
