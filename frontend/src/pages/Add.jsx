import { useEffect, useRef, useState } from "react";
import { createTransaction, getMeta } from "../api/index.js";
import Alert from "../components/Alert.jsx";
import DatePicker from "../components/DatePicker.jsx";
import Dropdown from "../components/Dropdown.jsx";
import { todayISO } from "../utils/date.js";
import { accountIcon, categoryIcon } from "../utils/icons.js";

const TYPES = [
  { value: "EXPENSE", label: "Expense" },
  { value: "INCOME", label: "Income" },
];

const ACCOUNT_TYPE_NAMES = {
  CASH: "Cash",
  BANK: "Bank",
  DEBIT_CARD: "Debit card",
  UPI: "UPI",
  CREDIT_CARD: "Credit card",
  LOAN: "Loan",
  INVESTMENT: "Investment",
  OTHER: "Other",
};

// Keep only digits and one decimal point with at most two decimals.
function cleanAmount(text) {
  const [whole, ...rest] = text.replace(/[^\d.]/g, "").split(".");
  return rest.length ? `${whole}.${rest.join("").slice(0, 2)}` : whole;
}

const SUCCESS_HIDE_MS = 5000; // the success message removes itself after this long

// Star shown next to the label of a mandatory field. Hidden from screen
// readers, which are told through aria-required on the field itself.
function Required() {
  return (
    <span className="req" aria-hidden="true">
      *
    </span>
  );
}

function accountLabel({ name, type }) {
  const typeName = ACCOUNT_TYPE_NAMES[type] ?? type;
  return name === typeName ? name : `${name} · ${typeName}`;
}

export default function Add() {
  const [meta, setMeta] = useState(null); // { accounts, categories } once loaded
  const [loadFailed, setLoadFailed] = useState(false);

  const [type, setType] = useState("EXPENSE");
  const [amount, setAmount] = useState("");
  const [accountId, setAccountId] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [date, setDate] = useState(todayISO);
  const [note, setNote] = useState("");

  const [errors, setErrors] = useState({}); // one message per mandatory field that is wrong, keyed by field
  const [saveError, setSaveError] = useState("");
  const [saving, setSaving] = useState(false);
  const [savedMessage, setSavedMessage] = useState("");

  const amountRef = useRef(null);
  const accountRef = useRef(null);
  const categoryRef = useRef(null);

  useEffect(() => {
    let cancelled = false;
    getMeta()
      // no account is chosen for the user: they pick one themselves
      .then((data) => !cancelled && setMeta(data))
      .catch(() => !cancelled && setLoadFailed(true));
    return () => {
      cancelled = true;
    };
  }, []);

  // the success message removes itself after a few seconds
  useEffect(() => {
    if (!savedMessage) return undefined;
    const timer = setTimeout(() => setSavedMessage(""), SUCCESS_HIDE_MS);
    return () => clearTimeout(timer);
  }, [savedMessage]);

  const accountOptions = (meta?.accounts ?? []).map((a) => ({
    value: String(a.id),
    label: accountLabel(a),
    ...accountIcon(a),
  }));
  const categoryOptions = (meta?.categories ?? [])
    .filter((c) => c.type.toUpperCase() === type) // the server sends "expense" / "income"
    .map((c) => ({ value: String(c.id), label: c.name_formatted, ...categoryIcon(c) }));
  const typeLabel = TYPES.find((t) => t.value === type).label.toLowerCase();

  const errorList = [errors.amount, errors.account, errors.category, saveError].filter(Boolean);

  function clearErrors() {
    setErrors({});
    setSaveError("");
  }

  // Once a field is corrected, its own message goes away.
  function clearError(field) {
    setErrors((current) => {
      if (!current[field]) return current;
      const { [field]: _fixed, ...rest } = current;
      return rest;
    });
  }

  function changeType(next) {
    if (next === type) return;
    setType(next);
    setCategoryId(""); // categories differ between expense and income
    clearErrors();
    setSavedMessage("");
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setSavedMessage("");
    setSaveError("");

    // Check every mandatory field, so all the problems are shown together.
    const value = Number(amount);
    const found = {};
    if (!(value > 0)) found.amount = "Enter an amount above zero.";
    if (!accountId) found.account = "Choose an account.";
    if (!categoryId) found.category = "Choose a category.";
    setErrors(found);

    const firstWrong = found.amount ? amountRef : found.account ? accountRef : found.category ? categoryRef : null;
    if (firstWrong) {
      firstWrong.current?.focus();
      return;
    }

    setSaving(true);
    try {
      await createTransaction({
        type,
        amount: value,
        date,
        account_id: Number(accountId),
        category_id: Number(categoryId),
        note: note.trim(),
        source: "FORM",
      });
      const shown = value.toLocaleString("en-IN", { maximumFractionDigits: 2 });
      setSavedMessage(`Saved ${typeLabel} of ₹${shown}.`);
      // Ready for the next entry: keep the type, account and date.
      setAmount("");
      setCategoryId("");
      setNote("");
      amountRef.current?.focus();
    } catch {
      setSaveError("Couldn't save the entry. Please try again.");
    } finally {
      setSaving(false);
    }
  }

  if (loadFailed) {
    return (
      <Alert kind="error">Couldn't load accounts and categories. Please reload the page.</Alert>
    );
  }

  return (
    <form className="form" onSubmit={handleSubmit} noValidate>
      <div className="seg" role="group" aria-label="Entry type">
        {TYPES.map((t) => (
          <button key={t.value} type="button" aria-pressed={type === t.value} onClick={() => changeType(t.value)}>
            {t.label}
          </button>
        ))}
      </div>

      {errorList.length > 0 && (
        <Alert kind="error" onClose={clearErrors}>
          <ul>
            {errorList.map((message) => (
              <li key={message}>{message}</li>
            ))}
          </ul>
        </Alert>
      )}
      {savedMessage && (
        <Alert kind="success" onClose={() => setSavedMessage("")}>
          {savedMessage}
        </Alert>
      )}

      <div className="field">
        <label htmlFor="f-amount">
          Amount <Required />
        </label>
        <div className={`amount-in amount-${type.toLowerCase()}${errors.amount ? " invalid" : ""}`}>
          <span aria-hidden="true">₹</span>
          <input
            id="f-amount"
            ref={amountRef}
            inputMode="decimal"
            autoComplete="off"
            placeholder="0"
            aria-required="true"
            aria-invalid={Boolean(errors.amount)}
            value={amount}
            onChange={(e) => {
              setAmount(cleanAmount(e.target.value));
              clearError("amount");
            }}
          />
        </div>
      </div>

      <div className="form-grid">
        <div className="field">
          <label id="f-account-label" htmlFor="f-account">
            Account <Required />
          </label>
          <Dropdown
            id="f-account"
            labelId="f-account-label"
            ref={accountRef}
            value={accountId}
            onChange={(next) => {
              setAccountId(next);
              clearError("account");
            }}
            required
            invalid={Boolean(errors.account)}
            options={accountOptions}
            placeholder={meta ? "Choose an account" : "Loading…"}
            disabled={!meta}
          />
        </div>

        <div className="field">
          <label id="f-category-label" htmlFor="f-category">
            Category <Required />
          </label>
          <Dropdown
            id="f-category"
            labelId="f-category-label"
            ref={categoryRef}
            value={categoryId}
            onChange={(next) => {
              setCategoryId(next);
              clearError("category");
            }}
            required
            invalid={Boolean(errors.category)}
            options={categoryOptions}
            placeholder={meta ? "Choose a category" : "Loading…"}
            disabled={!meta}
          />
        </div>

        <div className="field">
          <label id="f-date-label" htmlFor="f-date">
            Date <Required />
          </label>
          <DatePicker id="f-date" labelId="f-date-label" value={date} onChange={setDate} max={todayISO()} />
        </div>

        <div className="field">
          <label htmlFor="f-note">
            Note <small>(optional)</small>
          </label>
          <input
            id="f-note"
            className="text-in"
            maxLength={120}
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
        </div>
      </div>

      <button type="submit" className="btn btn-primary" disabled={!meta || saving}>
        {saving ? "Saving…" : `Save ${typeLabel}`}
      </button>
    </form>
  );
}
