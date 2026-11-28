// Dummy API. Screens import from this file only, so when the server is ready
// each function body is replaced with the real call and no screen changes:
//
//   getMeta()               ->  GET    /api/meta
//   getTransactions(f)      ->  GET    /api/transactions?from&to&type&account_id&category_id
//   getTransaction(id)      ->  GET    /api/transactions/{id}
//   createTransaction(b)    ->  POST   /api/transactions
//   updateTransaction(id,b) ->  PUT    /api/transactions/{id}
//   deleteTransaction(id)   ->  DELETE /api/transactions/{id}
//   getAccounts()           ->  GET    /api/accounts
//   createAccount(b)        ->  POST   /api/accounts
//   updateAccount(id, b)    ->  PUT    /api/accounts/{id}
//   deleteAccount(id)       ->  DELETE /api/accounts/{id}
//
// Request and response shapes follow docs/Voxpense_Planning_Notes.md.
import { accounts, categories, transactions } from "./mockData.js";

const DELAY_MS = 400; // pretend network time, so loading states are visible

/** A failed call. `status` is the HTTP status the server would send; `data` holds any extra details. */
export class ApiError extends Error {
  constructor(status, message, data = {}) {
    super(message);
    this.status = status;
    this.data = data;
  }
}

function respond(data) {
  // structuredClone: callers get a copy, as they would from a real JSON response
  return new Promise((resolve) => setTimeout(() => resolve(structuredClone(data)), DELAY_MS));
}

function fail(status, message, data) {
  return new Promise((_, reject) => setTimeout(() => reject(new ApiError(status, message, data)), DELAY_MS));
}

// The server works out each balance: opening balance, plus income, minus expenses.
function withBalance(account) {
  const moved = transactions
    .filter((t) => t.account_id === account.id)
    .reduce((sum, t) => sum + (t.type === "INCOME" ? t.amount : -t.amount), 0);
  return { ...account, balance: account.opening_balance + moved };
}

function nameTaken(name, exceptId) {
  const wanted = name.trim().toLowerCase();
  return accounts.some((a) => a.id !== exceptId && a.name.trim().toLowerCase() === wanted);
}

// Only one account can be the default.
function clearOtherDefaults(keepId) {
  accounts.forEach((a) => {
    if (a.id !== keepId) a.is_default = false;
  });
}

/** GET /api/meta — the book's accounts and categories. */
export function getMeta() {
  return respond({ accounts: accounts.map(withBalance), categories });
}

/**
 * POST /api/transactions — save one entry.
 * body: { type: "EXPENSE" | "INCOME", amount, date: "YYYY-MM-DD", account_id, category_id, note, source: "FORM" }
 * Returns the saved entry with its new id.
 */
export function createTransaction(body) {
  const saved = { id: Math.max(0, ...transactions.map((t) => t.id)) + 1, ...body };
  transactions.push(saved);
  return respond(saved);
}

/**
 * GET /api/transactions — entries matching the filters, newest first.
 * filters (all optional): { from, to: "YYYY-MM-DD", type: "EXPENSE" | "INCOME", account_id, category_id }
 */
export function getTransactions({ from, to, type, account_id, category_id } = {}) {
  const rows = transactions
    .filter(
      (t) =>
        (!from || t.date >= from) &&
        (!to || t.date <= to) &&
        (!type || t.type === type) &&
        (!account_id || t.account_id === account_id) &&
        (!category_id || t.category_id === category_id)
    )
    .sort((a, b) => b.date.localeCompare(a.date) || b.id - a.id);
  return respond(rows);
}

/** GET /api/transactions/{id} — one entry. Fails with 404 when it doesn't exist. */
export function getTransaction(id) {
  const entry = transactions.find((t) => t.id === id);
  return entry ? respond(entry) : fail(404, "This entry no longer exists.");
}

/** PUT /api/transactions/{id} — change an entry. Same body as createTransaction. */
export function updateTransaction(id, body) {
  const entry = transactions.find((t) => t.id === id);
  if (!entry) return fail(404, "This entry no longer exists.");
  Object.assign(entry, body);
  return respond(entry);
}

/** DELETE /api/transactions/{id} — remove an entry. */
export function deleteTransaction(id) {
  const index = transactions.findIndex((t) => t.id === id);
  if (index < 0) return fail(404, "This entry no longer exists.");
  transactions.splice(index, 1);
  return respond({ id });
}

/** GET /api/accounts — every account, each with its balance today. */
export function getAccounts() {
  return respond(accounts.map(withBalance));
}

/**
 * POST /api/accounts — add an account.
 * body: { name, type, opening_balance, is_default }
 * opening_balance is negative for money owed (credit cards).
 * Fails with 409 when the name is already used.
 */
export function createAccount(body) {
  if (nameTaken(body.name)) return fail(409, "An account with this name already exists.");
  const saved = { id: Math.max(0, ...accounts.map((a) => a.id)) + 1, ...body };
  accounts.push(saved);
  if (saved.is_default) clearOtherDefaults(saved.id);
  return respond(withBalance(saved));
}

/** PUT /api/accounts/{id} — change an account. Same body and errors as createAccount. */
export function updateAccount(id, body) {
  const account = accounts.find((a) => a.id === id);
  if (!account) return fail(404, "This account no longer exists.");
  if (nameTaken(body.name, id)) return fail(409, "An account with this name already exists.");
  Object.assign(account, body);
  if (account.is_default) clearOtherDefaults(id);
  return respond(withBalance(account));
}

/**
 * DELETE /api/accounts/{id} — remove an account.
 * Fails with 409 when entries still use it; data.entry_count says how many.
 */
export function deleteAccount(id) {
  const index = accounts.findIndex((a) => a.id === id);
  if (index < 0) return fail(404, "This account no longer exists.");
  const entryCount = transactions.filter((t) => t.account_id === id).length;
  if (entryCount > 0) {
    return fail(409, "Entries still use this account.", { entry_count: entryCount });
  }
  accounts.splice(index, 1);
  return respond({ id });
}
