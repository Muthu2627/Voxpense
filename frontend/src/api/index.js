// The server API (see the "Voxpense API reference" shared by the server team).
// Screens import from this file only. Every call goes to /api/...; in
// development Vite forwards it to the backend (vite.config.js).
//
// Money is in rupees, dates are "YYYY-MM-DD". Card and loan accounts hold
// money owed: their opening and balance come back negative with is_owed true.
// Gaps found while wiring this up are listed in frontend/API_REQUESTS.md.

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
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError(0, { detail: "The server could not be reached.", code: "network_error" });
  }

  if (response.status === 204) return null;
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new ApiError(response.status, data);
  return data;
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
 * body: { name, type, opening?, is_default?, bill_day?, due_day?, autopay? }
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
      headers: { "Content-Type": "audio/wav" },
      body: wavBytes,
    });
  } catch {
    throw new ApiError(0, { detail: "The server could not be reached.", code: "network_error" });
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new ApiError(response.status, data);
  return data.text ?? "";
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

/** POST /api/admin/reset — replace everything with the sample book. 403 reset_disabled on production. */
export function loadSampleData() {
  return request("POST", "/admin/reset");
}
