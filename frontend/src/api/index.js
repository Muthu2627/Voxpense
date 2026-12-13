// The server API (see the "Voxpense API reference" shared by the server team).
// Screens import from this file only. Every call goes to /api/...; in
// development Vite forwards it to the backend (vite.config.js).
//
// Signing in: the server sets a cookie the page cannot read; the browser sends
// it with every call by itself. A call that comes back 401 (not signed in, or
// the session ended) is reported to the session through `onUnauthorized`, which
// shows the login screen.
//
// Books: every data call is about one book. Its id is sent as the X-Book-Id
// header (the book the session has open, kept in utils/prefs.js).
//
// Money is in rupees, dates are "YYYY-MM-DD". Card and loan accounts hold
// money owed: their opening and balance come back negative with is_owed true.
// Gaps found while wiring this up are listed in frontend/API_REQUESTS.md.

import { getBookId } from "../utils/prefs.js";

/**
 * A failed call, with the server's error shape:
 *   status  HTTP status (404, 409, 422, ...)
 *   code    stable identifier to switch on ("duplicate_name", "account_in_use", ...)
 *   field   the input that caused it, when there is one
 *   data    the whole error body (extra keys such as entry_count)
 * `message` is the server's `detail` sentence. status 0 means the server could not be reached.
 */
export class ApiError extends Error {
  constructor(status, body = {}) {
    super(body.detail || `Request failed (${status})`);
    this.status = status;
    this.code = body.code ?? null;
    this.field = body.field ?? null;
    this.data = body;
  }
}

let unauthorizedHandler = null;

/** The session registers what to do when the server says "sign in first". */
export function onUnauthorized(handler) {
  unauthorizedHandler = handler;
}

// Headers every data call carries: the book it is about.
function bookHeaders(extra = {}) {
  const id = getBookId();
  return id ? { ...extra, "X-Book-Id": String(id) } : extra;
}

async function request(method, path, { query, body } = {}) {
  const params = new URLSearchParams();
  Object.entries(query ?? {}).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "") params.set(key, value);
  });
  const url = `/api${path}${params.size ? `?${params}` : ""}`;

  let response;
  try {
    response = await fetch(url, {
      method,
      headers: bookHeaders(body ? { "Content-Type": "application/json" } : {}),
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError(0, { detail: "The server could not be reached.", code: "network_error" });
  }

  if (response.status === 204) return null;
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (response.status === 401 && !path.startsWith("/auth/")) unauthorizedHandler?.();
    throw new ApiError(response.status, data);
  }
  return data;
}

/** A change planned by voice (loan, payment, transfer...): the route and body the server gave. */
export function voiceCall(method, path, body) {
  return request(method, path, { body: body ?? undefined });
}

// ---------- signing in ----------

/** GET /api/auth/methods — { phone: "sms"|"screen"|"off", email: "email"|"screen"|"off", default: "phone"|"email" }: which ways in this server offers. */
export function getAuthMethods() {
  return request("GET", "/auth/methods");
}

/**
 * POST /api/auth/request-otp — `who` is { phone } ("+91...") or { email }.
 * Returns { delivery: "sms"|"email"|"screen", is_new, code?, resend_in }. `code` only when nothing is set up to send it.
 */
export function requestOtp(who) {
  return request("POST", "/auth/request-otp", { body: who });
}

/** POST /api/auth/verify — signs this browser in; returns the same as getMe(). `who` as above; `name` is needed the first time. */
export function verifyOtp({ who, code, name, settings }) {
  return request("POST", "/auth/verify", { body: { ...who, code, name: name || undefined, settings } });
}

/** GET /api/auth/me — { user, books: [{ id, name, role, member_count, settings }], invites, max_books }. 401 when signed out. */
export function getMe() {
  return request("GET", "/auth/me");
}

/** PATCH /api/auth/me — change my name or my app language: { name?, lang? }. */
export function updateProfile(patch) {
  return request("PATCH", "/auth/me", { body: patch });
}

/** POST /api/auth/logout */
export function logout() {
  return request("POST", "/auth/logout");
}

// ---------- books and sharing (each returns the fresh getMe() body unless noted) ----------

/** POST /api/books — a new book. 409 book_limit when already in three. */
export function createBook(name, settings) {
  return request("POST", "/books", { body: { name, settings } });
}

export function renameBook(id, name) {
  return request("PATCH", `/books/${id}`, { body: { name } });
}

/** DELETE /api/books/{id} — owner only; 409 last_book for the only book. */
export function deleteBook(id) {
  return request("DELETE", `/books/${id}`);
}

/** GET /api/books/{id}/members — [{ user_id, name, phone, email, role, is_you }] (one of phone / email is set) */
export function getMembers(bookId) {
  return request("GET", `/books/${bookId}/members`);
}

/** PATCH — owner changes someone's role; returns the members list. 409 last_owner. */
export function changeRole(bookId, userId, role) {
  return request("PATCH", `/books/${bookId}/members/${userId}`, { body: { role } });
}

/** DELETE — an owner removes someone, or you leave (your own id). Returns getMe(). */
export function removeMember(bookId, userId) {
  return request("DELETE", `/books/${bookId}/members/${userId}`);
}

/** GET /api/books/{id}/invites — open invitations (owner). */
export function getInvites(bookId) {
  return request("GET", `/books/${bookId}/invites`);
}

/** POST — invite one person: `who` is { phone } ("+91...") or { email }; null makes a family code several people can use. Returns the invite. */
export function createInvite(bookId, role, who) {
  return request("POST", `/books/${bookId}/invites`, { body: { role, ...(who || {}) } });
}

export function cancelInvite(bookId, inviteId) {
  return request("DELETE", `/books/${bookId}/invites/${inviteId}`);
}

/** GET /api/invites/{code} — { book_name, role, invited_by, already_member } */
export function previewInvite(code) {
  return request("GET", `/invites/${encodeURIComponent(code)}`);
}

/** POST /api/invites/accept — join with a code. 409 book_limit / already_member. */
export function acceptCode(code, settings) {
  return request("POST", "/invites/accept", { body: { code, settings } });
}

/** An invitation addressed to my mobile number: accept or decline it. */
export function answerInvite(inviteId, accept, settings) {
  return request("POST", `/invites/${inviteId}/${accept ? "accept" : "decline"}`, { body: accept ? { settings } : undefined });
}

/** PATCH /api/settings — my settings in the current book: { auto_listen?, read_aloud? }. */
export function updateSettings(patch) {
  return request("PATCH", "/settings", { body: patch });
}

// ---------- meta ----------

/** GET /api/meta — accounts (with balances) and categories; call on load. */
export function getMeta() {
  return request("GET", "/meta");
}

// ---------- accounts ----------

/** GET /api/accounts — every account with today's balance. */
export function getAccounts() {
  return request("GET", "/accounts");
}

/**
 * POST /api/accounts
 * body: { name, type, opening?, is_default?, bill_day?, due_day?, card_rate?, late_fee? }
 * opening is always positive; for cards and loans it is the amount owed.
 * Errors: 409 duplicate_name, 422 validation_error.
 */
export function createAccount(body) {
  return request("POST", "/accounts", { body });
}

/** PUT /api/accounts/{id} — same full body as createAccount. Also 409 default_required. */
export function updateAccount(id, body) {
  return request("PUT", `/accounts/${id}`, { body });
}

/** DELETE /api/accounts/{id}. Errors: 409 account_in_use (entry_count), 409 last_account. */
export function deleteAccount(id) {
  return request("DELETE", `/accounts/${id}`);
}

// ---------- transactions ----------

/**
 * GET /api/transactions — list with filters and totals.
 * filters: { period, from, to, account_id, category_id, type, limit, offset }
 *   period: today | yesterday | week | prevWeek | month | lastMonth | all | custom
 * Returns { range: { from, to }, totals: { income, expense, net }, count, items }.
 */
export function getTransactions(filters = {}) {
  return request("GET", "/transactions", { query: filters });
}

/**
 * One transaction. The server has no GET /api/transactions/{id} yet
 * (see API_REQUESTS.md), so it is looked up in the full list.
 * Fails with a 404 ApiError when it doesn't exist.
 */
export async function getTransaction(id) {
  const { items } = await getTransactions({ period: "all", limit: 1000 });
  const found = items.find((t) => t.id === id);
  if (!found) throw new ApiError(404, { detail: "Not found", code: "not_found" });
  return found;
}

/**
 * POST /api/transactions
 * body: { type, amount, account_id, category_id, date, note?, source? }
 * Errors: 422 validation_error, unknown_account, unknown_category, category_kind_mismatch.
 */
export function createTransaction(body) {
  return request("POST", "/transactions", { body });
}

/** PUT /api/transactions/{id} — same full body as createTransaction. */
export function updateTransaction(id, body) {
  return request("PUT", `/transactions/${id}`, { body });
}

/** DELETE /api/transactions/{id} */
export function deleteTransaction(id) {
  return request("DELETE", `/transactions/${id}`);
}

/** DELETE /api/transactions/{id}?reason=undo — the voice panel's undo; marks the request UNDONE. */
export function undoTransaction(id) {
  return request("DELETE", `/transactions/${id}`, { query: { reason: "undo" } });
}

/** DELETE /api/transactions/{id}?ai_request_id — deleted by voice ("delete the last entry"); closes that request. */
export function deleteTransactionByVoice(id, aiRequestId) {
  return request("DELETE", `/transactions/${id}`, { query: { ai_request_id: aiRequestId } });
}

// ---------- transfers ----------

/**
 * GET /api/transfers — money moved between accounts. filters: { period, from, to, account_id }
 * Returns { range, count, items: [{ id, amount, from_account_id, to_account_id, date, note, created_by }] }.
 */
export function getTransfers(filters = {}) {
  return request("GET", "/transfers", { query: filters });
}

/** GET /api/transfers/{id} */
export function getTransfer(id) {
  return request("GET", `/transfers/${id}`);
}

/**
 * POST /api/transfers  body: { amount, from_account_id, to_account_id, date, note? }
 * Errors: 422 same_account, unknown_account, not_enough_balance, more_than_due.
 */
export function createTransfer(body) {
  return request("POST", "/transfers", { body });
}

/** PUT /api/transfers/{id} — same full body. */
export function updateTransfer(id, body) {
  return request("PUT", `/transfers/${id}`, { body });
}

/** DELETE /api/transfers/{id} */
export function deleteTransfer(id) {
  return request("DELETE", `/transfers/${id}`);
}

// ---------- loans (each loan is an account of type LOAN) ----------

/** GET /api/loans — { totals: { lent, borrowed, overdue_count, open_count }, items } with each loan's state today. */
export function getLoans() {
  return request("GET", "/loans");
}

/** GET /api/loans/{id} — one loan (id is its account id). */
export function getLoan(id) {
  return request("GET", `/loans/${id}`);
}

/**
 * POST /api/loans — a new loan, or more money on an existing one.
 * body: { direction: "LENT"|"BORROWED", name, amount, date, account_id|null (null: no money moves now),
 *         rate?, rate_period?: "MONTH"|"YEAR", interest_kind?: "SIMPLE"|"COMPOUND", interest_day?, due_date?, note?,
 *         loan_account_id? (add to this loan), new_loan? (don't offer the same loan) }
 * 409 same_loan { loan_account_id, name, owed }: an open loan with the same person and terms exists; ask, then
 * send loan_account_id (add to it) or new_loan: true.
 */
export function createLoan(body) {
  return request("POST", "/loans", { body });
}

/** PUT /api/loans/{id} — { name, rate, rate_period, interest_kind, interest_day, due_date, note, opening?, start_date? }. */
export function updateLoan(id, body) {
  return request("PUT", `/loans/${id}`, { body });
}

/** DELETE /api/loans/{id} — with its payments and interest rows. */
export function deleteLoan(id) {
  return request("DELETE", `/loans/${id}`);
}

/** GET /api/loans/{id}/split — how a payment would be used: { interest, principal, owed_before, left_after }. */
export function getRepaymentSplit(loanId, amount, date, replacing) {
  return request("GET", `/loans/${loanId}/split`, { query: { amount, date, replacing } });
}

/** POST /api/loans/{id}/payments  body: { amount, account_id, date, kind: "PAYMENT"|"TOPUP", note? }. Returns the loan.
 * 422 more_than_owed { owed, date }; 409 loan_closed. Change or delete a payment with the transfer calls. */
export function addLoanPayment(loanId, body) {
  return request("POST", `/loans/${loanId}/payments`, { body });
}

/** POST /api/loans/{id}/close  body: { date } — writes off what is still owed. */
export function closeLoan(loanId, date) {
  return request("POST", `/loans/${loanId}/close`, { body: { date } });
}

/** POST /api/loans/{id}/reopen — undoes a close. */
export function reopenLoan(loanId) {
  return request("POST", `/loans/${loanId}/reopen`);
}

/** GET /api/accounts/{id}/statement — { account, range, opening_balance, closing_balance, money_in, money_out, rows, loan }. */
export function getStatement(accountId, filters = {}) {
  return request("GET", `/accounts/${accountId}/statement`, { query: filters });
}

// ---------- voice ----------

/**
 * POST /api/ai — one turn of the voice loop.
 * body: { text, mode: "speech"|"text", lang: "en"|"ta", request_id?, pending?, history?, pick? }
 *   pick: { field: "account"|"category", id } when an option button was tapped.
 * Returns { action: ask|confirm|answer|error, request_id, engine, speak_text, card, missing,
 *           options, unusual, usual_amount, answer, error_code }.
 */
export function askAi(body) {
  return request("POST", "/ai", { body });
}

/**
 * POST /api/stt?lang — one recorded sentence (16 kHz WAV bytes) to text, for browsers
 * without their own recogniser. Returns the words; throws ApiError (code "stt_unavailable"
 * without a Gemini key, "stt_busy" when the model is busy).
 */
export async function speechToText(wavBytes, lang) {
  let response;
  try {
    response = await fetch(`/api/stt?lang=${lang === "ta" ? "ta" : "en"}`, {
      method: "POST",
      headers: bookHeaders({ "Content-Type": "audio/wav" }),
      body: wavBytes,
    });
  } catch {
    throw new ApiError(0, { detail: "The server could not be reached.", code: "network_error" });
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (response.status === 401) unauthorizedHandler?.();
    throw new ApiError(response.status, data);
  }
  return data.text ?? "";
}

/**
 * POST /api/tts — a reply read aloud by Gemini's voice on the server, for devices with no
 * voice of their own. Returns { audio: ArrayBuffer (WAV), voice, cache: "hit" | "miss" }.
 * Throws ApiError: "tts_unavailable" (no key), "tts_busy", "tts_limit"; status 0 for no
 * connection or the time limit (a new sentence takes Gemini about 5 seconds).
 */
export async function textToSpeech(text, lang, { timeoutMs = 25000 } = {}) {
  const abort = new AbortController();
  const timer = setTimeout(() => abort.abort(), timeoutMs);
  try {
    const response = await fetch("/api/tts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, lang: lang === "ta" ? "ta" : "en" }),
      signal: abort.signal,
    });
    if (!response.ok) throw new ApiError(response.status, await response.json().catch(() => ({})));
    return {
      audio: await response.arrayBuffer(),
      voice: response.headers.get("X-TTS-Voice"),
      cache: response.headers.get("X-TTS-Cache"),
    };
  } catch (error) {
    if (error instanceof ApiError) throw error;
    throw new ApiError(0, { detail: error.name === "AbortError" ? "The server voice took too long." : String(error) });
  } finally {
    clearTimeout(timer);
  }
}

/** GET /api/ai-requests?limit — the voice usage log, newest first (Settings). */
export function getAiRequests(limit = 50) {
  return request("GET", "/ai-requests", { query: { limit } });
}

/** PATCH /api/ai-requests/{id} — close a request that ended without a save: { outcome: "CANCELLED"|"FAILED" }. */
export function closeAiRequest(id, outcome) {
  return request("PATCH", `/ai-requests/${id}`, { body: { outcome } });
}

// ---------- home ----------

/**
 * GET /api/summary?period — everything the Home screen shows.
 * Returns { range, income, expense, left, by_category: [{ id, amount, share }],
 *           by_account: [{ id, amount, share }], balances, recent }.
 */
export function getSummary(period) {
  return request("GET", "/summary", { query: { period } });
}

// ---------- admin ----------

/** POST /api/admin/reset — empty the current book and load the sample book into it (owners only). */
export function loadSampleData() {
  return request("POST", "/admin/reset");
}
