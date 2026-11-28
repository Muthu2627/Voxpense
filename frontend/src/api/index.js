// Dummy API. Screens import from this file only, so when the server is ready
// each function body is replaced with the real call and no screen changes:
//
//   getMeta()             ->  fetch("/api/meta")
//   createTransaction(b)  ->  fetch("/api/transactions", { method: "POST", body: JSON.stringify(b) })
//
// Request and response shapes follow docs/Voxpense_Planning_Notes.md.
import { accounts, categories, transactions } from "./mockData.js";

const DELAY_MS = 400; // pretend network time, so loading states are visible

function respond(data) {
  // structuredClone: callers get a copy, as they would from a real JSON response
  return new Promise((resolve) => setTimeout(() => resolve(structuredClone(data)), DELAY_MS));
}

/** GET /api/meta — the book's accounts and categories. */
export function getMeta() {
  return respond({ accounts, categories });
}

/**
 * POST /api/transactions — save one entry.
 * body: { type: "EXPENSE" | "INCOME", amount, date: "YYYY-MM-DD", account_id, category_id, note, source: "FORM" }
 * Returns the saved entry with its new id.
 */
export function createTransaction(body) {
  const saved = { id: transactions.length + 1, ...body };
  transactions.push(saved);
  return respond(saved);
}
