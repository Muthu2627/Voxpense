import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { createTransaction, deleteTransaction, getMeta, getTransaction, updateTransaction } from "../api/index.js";
import Alert from "../components/Alert.jsx";
import ConfirmDialog from "../components/ConfirmDialog.jsx";
import DatePicker from "../components/DatePicker.jsx";
import Dropdown from "../components/Dropdown.jsx";
import PageLoader from "../components/PageLoader.jsx";
import Required from "../components/Required.jsx";
import useAutoClear from "../hooks/useAutoClear.js";
import { accountLabel } from "../utils/accounts.js";
import { todayISO } from "../utils/date.js";
import { accountIcon, categoryIcon } from "../utils/icons.js";
import { cleanAmount, formatINR } from "../utils/money.js";

const TYPES = [
  { value: "EXPENSE", label: "Expense" },
  { value: "INCOME", label: "Income" },
];

// Add entry (/add) and edit entry (/entries/:id/edit).
// When editing, Save and Delete go back to the page the entry was opened from
// (the Entries list with its filters), passed in as location.state.back.
export default function EntryForm() {
  const { id } = useParams();
  const editing = id !== undefined;
  const entryId = Number(id);
  const navigate = useNavigate();
  const location = useLocation();
  const back = location.state?.back ?? "/entries";

  const [meta, setMeta] = useState(null); // { accounts, categories } once loaded
  const [loadFailed, setLoadFailed] = useState(false);
  const [entry, setEntry] = useState(null); // the entry being edited, once loaded
  const [missing, setMissing] = useState(false); // the entry to edit doesn't exist

  const [type, setType] = useState("EXPENSE");
  const [amount, setAmount] = useState("");
  const [accountId, setAccountId] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [date, setDate] = useState(todayISO);
  const [note, setNote] = useState("");

  const [errors, setErrors] = useState({}); // one message per mandatory field that is wrong, keyed by field
  const [saveError, setSaveError] = useState("");
  const [busy, setBusy] = useState(""); // "save" or "delete" while that call is running
  const [confirmOpen, setConfirmOpen] = useState(false); // the "Delete this entry?" modal
  const [savedMessage, setSavedMessage] = useState("");

  const amountRef = useRef(null);
  const accountRef = useRef(null);
  const categoryRef = useRef(null);

  useEffect(() => {
    let cancelled = false;
    // a new entry starts with no account chosen: the user picks one themselves
    const loadEntry = editing ? getTransaction(entryId) : Promise.resolve(null);
    Promise.all([getMeta(), loadEntry.catch((error) => (error.status === 404 ? "missing" : Promise.reject(error)))])
      .then(([data, found]) => {
        if (cancelled) return;
        if (found === "missing") setMissing(true);
        else if (found) {
          setEntry(found);
          setType(found.type);
          setAmount(String(found.amount));
          setAccountId(String(found.account_id));
          setCategoryId(String(found.category_id));
          setDate(found.date);
          setNote(found.note ?? "");
        }
        setMeta(data);
      })
      .catch(() => !cancelled && setLoadFailed(true));
    return () => {
      cancelled = true;
    };
  }, [editing, entryId]);

  // the success message removes itself after a few seconds
  const clearSaved = useCallback(() => setSavedMessage(""), []);
  useAutoClear(savedMessage, clearSaved);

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

    const body = {
      type,
      amount: value,
      date,
      account_id: Number(accountId),
      category_id: Number(categoryId),
      note: note.trim(),
    };

    setBusy("save");
    if (editing) {
      try {
        await updateTransaction(entryId, body);
        navigate(back, { state: { message: `Saved ${typeLabel} of ${formatINR(value)}.` } });
      } catch {
        setSaveError("Couldn't save the entry. Please try again.");
        setBusy("");
      }
      return;
    }

    try {
      await createTransaction({ ...body, source: "FORM" });
      setSavedMessage(`Saved ${typeLabel} of ${formatINR(value)}.`);
      // Ready for the next entry: keep the type, account and date.
      setAmount("");
      setCategoryId("");
      setNote("");
      amountRef.current?.focus();
    } catch {
      setSaveError("Couldn't save the entry. Please try again.");
    } finally {
      setBusy("");
    }
  }

  async function handleDelete() {
    setBusy("delete");
    try {
      await deleteTransaction(entryId);
      navigate(back, { state: { message: `Deleted ${typeLabel} of ${formatINR(entry.amount)}.` } });
    } catch {
      setConfirmOpen(false);
      setSaveError("Couldn't delete the entry. Please try again.");
      setBusy("");
    }
  }

  if (loadFailed) {
    return (
      <Alert kind="error">Couldn't load accounts and categories. Please reload the page.</Alert>
    );
  }
  if (!meta) {
    return <PageLoader />;
  }
  if (missing) {
    return (
      <div className="page">
        <Alert kind="error">This entry doesn't exist any more.</Alert>
        <Link to={back} className="btn btn-ghost">
          Back to entries
        </Link>
      </div>
    );
  }

  const categoryName = meta.categories.find((c) => String(c.id) === String(entry?.category_id))?.name_formatted;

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
            placeholder="Choose an account"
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
            placeholder="Choose a category"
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

      <button type="submit" className="btn btn-primary" disabled={Boolean(busy)}>
        {busy === "save" ? "Saving…" : editing ? "Save changes" : `Save ${typeLabel}`}
      </button>

      {editing && (
        <>
          <div className="btn-row">
            <Link to={back} className="btn btn-ghost">
              Cancel
            </Link>
            <button type="button" className="btn btn-danger" disabled={Boolean(busy)} onClick={() => setConfirmOpen(true)}>
              Delete
            </button>
          </div>

          <ConfirmDialog
            open={confirmOpen}
            title="Delete this entry?"
            busy={busy === "delete"}
            onConfirm={handleDelete}
            onCancel={() => setConfirmOpen(false)}
          >
            Are you sure you want to delete this {entry.type === "INCOME" ? "income" : "expense"} of{" "}
            <strong>{formatINR(entry.amount)}</strong>
            {categoryName ? ` (${categoryName})` : ""}? This can't be undone.
          </ConfirmDialog>
        </>
      )}
    </form>
  );
}
