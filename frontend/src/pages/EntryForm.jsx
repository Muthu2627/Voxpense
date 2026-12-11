import { useCallback, useEffect, useRef, useState } from "react";
import { Trans, useTranslation } from "react-i18next";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { createTransaction, deleteTransaction, getMeta, getTransaction, updateTransaction } from "../api/index.js";
import Alert from "../components/Alert.jsx";
import ConfirmDialog from "../components/ConfirmDialog.jsx";
import DatePicker from "../components/DatePicker.jsx";
import Dropdown from "../components/Dropdown.jsx";
import PageLoader from "../components/PageLoader.jsx";
import Required from "../components/Required.jsx";
import useAutoClear from "../hooks/useAutoClear.js";
import { accountLabel, forEntries } from "../utils/accounts.js";
import { useSession } from "../session/SessionContext.jsx";
import { errorMessage } from "../utils/errors.js";
import { categoryName } from "../utils/categories.js";
import { todayISO } from "../utils/date.js";
import { accountIcon, categoryIcon } from "../utils/icons.js";
import { cleanAmount, formatINR } from "../utils/money.js";

// The two kinds of entry; their names are in the i18n files under types.<key>.
const TYPES = [
  { value: "EXPENSE", key: "expense" },
  { value: "INCOME", key: "income" },
];

// i18n keys that depend on whether the entry is an expense or an income
const BY_TYPE = {
  EXPENSE: { save: "entry.saveExpense", saved: "entry.savedExpense", deleted: "entry.deletedExpense", confirm: "entry.deleteExpense" },
  INCOME: { save: "entry.saveIncome", saved: "entry.savedIncome", deleted: "entry.deletedIncome", confirm: "entry.deleteIncome" },
};

// Add entry (/add) and edit entry (/entries/:id/edit).
// When editing, Save and Delete go back to the page the entry was opened from
// (the Entries list with its filters), passed in as location.state.back.
export default function EntryForm() {
  const { id } = useParams();
  const editing = id !== undefined;
  const entryId = Number(id);
  const navigate = useNavigate();
  const location = useLocation();
  const { t } = useTranslation();
  const { can } = useSession();
  const back = location.state?.back ?? "/entries";

  const [meta, setMeta] = useState(null); // { accounts, categories } once loaded
  const [loadFailed, setLoadFailed] = useState(false);
  const [entry, setEntry] = useState(null); // the entry being edited, once loaded
  const [missing, setMissing] = useState(false); // the entry to edit doesn't exist

  // the transfer form's Expense / Income tabs open this form on that type
  const [type, setType] = useState(location.state?.type === "INCOME" ? "INCOME" : "EXPENSE");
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
    // A new entry starts on the default account (Settings › Accounts › "use as
    // default"). An entry opened from a list arrives with its own account;
    // after a reload it is fetched.
    const passed = location.state?.entry;
    const loadEntry = !editing
      ? Promise.resolve(null)
      : passed?.id === entryId
        ? Promise.resolve(passed)
        : getTransaction(entryId);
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
        } else if (data.default_account_id != null && location.state?.prefill?.account_id == null) {
          setAccountId(String(data.default_account_id));
        }
        setMeta(data);
      })
      .catch(() => !cancelled && setLoadFailed(true));
    return () => {
      cancelled = true;
    };
    // location.state is read once, when the form opens
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [editing, entryId]);

  // "Open the form" from the voice panel brings what was said so far
  // (location.state.prefill, a voice card); the user finishes it here.
  useEffect(() => {
    const card = location.state?.prefill;
    if (editing || !card) return;
    if (card.type) setType(card.type);
    if (card.amount != null) setAmount(String(card.amount));
    if (card.account_id != null) setAccountId(String(card.account_id));
    if (card.category_id != null) setCategoryId(String(card.category_id));
    if (card.date) setDate(card.date);
    if (card.note) setNote(card.note);
    // a new prefill each time the panel opens the form
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [location.key]);

  // the success message removes itself after a few seconds
  const clearSaved = useCallback(() => setSavedMessage(""), []);
  useAutoClear(savedMessage, clearSaved);

  // no loans (the app adds their interest) and no closed accounts, but keep the one already chosen
  const accountOptions = (meta?.accounts ?? []).filter((a) => forEntries(a) || String(a.id) === accountId).map((a) => ({
    value: String(a.id),
    label: accountLabel(a),
    ...accountIcon(a),
  }));
  const categoryOptions = (meta?.categories ?? [])
    .filter((c) => c.kind === type)
    .map((c) => ({ value: String(c.id), label: categoryName(c), ...categoryIcon(c) }));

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
    if (!(value > 0)) found.amount = t("entry.needAmount");
    if (!accountId) found.account = t("entry.needAccount");
    if (!categoryId) found.category = t("entry.needCategory");
    setErrors(found);

    const firstWrong = found.amount ? amountRef : found.account ? accountRef : found.category ? categoryRef : null;
    if (firstWrong) {
      firstWrong.current?.focus();
      return;
    }

    // PUT needs the full object: an edited entry keeps how it was first added
    const body = {
      type,
      amount: value,
      date,
      account_id: Number(accountId),
      category_id: Number(categoryId),
      note: note.trim(),
      source: entry?.source ?? "FORM",
    };

    setBusy("save");
    if (editing) {
      try {
        await updateTransaction(entryId, body);
        navigate(back, { state: { message: t(BY_TYPE[type].saved, { amount: formatINR(value) }) } });
      } catch (error) {
        showSaveError(error);
        setBusy("");
      }
      return;
    }

    try {
      await createTransaction(body);
      setSavedMessage(t(BY_TYPE[type].saved, { amount: formatINR(value) }));
      // Ready for the next entry: keep the type, account and date.
      setAmount("");
      setCategoryId("");
      setNote("");
      amountRef.current?.focus();
    } catch (error) {
      showSaveError(error);
    } finally {
      setBusy("");
    }
  }

  // A field the server rejected is marked like a missing one; anything else
  // shows as one message.
  function showSaveError(error) {
    const FIELD_ERRORS = {
      amount: ["amount", "entry.needAmount", amountRef],
      account_id: ["account", "entry.needAccount", accountRef],
      category_id: ["category", "entry.needCategory", categoryRef],
    };
    if (error.code === "not_enough_balance" || error.code === "more_than_due") {
      setErrors({ amount: errorMessage(error, "entry.saveFailed") });
      amountRef.current?.focus();
      return;
    }
    const fieldError = FIELD_ERRORS[error.field];
    if (fieldError) {
      const [field, key, ref] = fieldError;
      setErrors({ [field]: t(key) });
      ref.current?.focus();
    } else {
      setSaveError(error.code === "not_found" ? t("entry.missing") : errorMessage(error, "entry.saveFailed"));
    }
  }

  async function handleDelete() {
    setBusy("delete");
    try {
      await deleteTransaction(entryId);
      navigate(back, { state: { message: t(BY_TYPE[entry.type].deleted, { amount: formatINR(entry.amount) }) } });
    } catch (error) {
      setConfirmOpen(false);
      setSaveError(error.code === "not_found" ? t("entry.missing") : errorMessage(error, "entry.deleteFailed"));
      setBusy("");
    }
  }

  if (loadFailed) {
    return (
      <Alert kind="error">{t("entry.loadFailed")}</Alert>
    );
  }
  if (!meta) {
    return <PageLoader />;
  }
  if (missing) {
    return (
      <div className="page">
        <Alert kind="error">{t("entry.missing")}</Alert>
        <Link to={back} className="btn btn-ghost">
          {t("entry.backToEntries")}
        </Link>
      </div>
    );
  }

  // Reached by its address by someone whose role does not allow it.
  if (editing ? entry && !can.edit(entry) : !can.write) {
    return (
      <div className="page">
        <p className="callout">{t(editing ? "entry.notYours" : "entry.viewOnly")}</p>
        <Link to={back} className="btn btn-ghost">
          {t("entry.backToEntries")}
        </Link>
      </div>
    );
  }

  // A book started empty has nothing to pick from yet.
  if (!editing && meta.accounts.length === 0) {
    return (
      <div className="page">
        <p className="callout">{t("entry.needAccountFirst")}</p>
        <Link to="/accounts/new" className="btn btn-primary">
          {t("accounts.addAccount")}
        </Link>
      </div>
    );
  }
  if (!editing && meta.categories.length === 0) {
    return <p className="callout">{t("entry.noCategories")}</p>;
  }

  const entryCategory = meta.categories.find((c) => String(c.id) === String(entry?.category_id));

  return (
    <form className="form" onSubmit={handleSubmit} noValidate>
      {/* a saved entry keeps its kind: the tabs are only for adding (same as a transfer) */}
      {!editing && (
        <div className="seg" role="group" aria-label={t("types.entryType")}>
          {TYPES.map(({ value, key }) => (
            <button key={value} type="button" aria-pressed={type === value} onClick={() => changeType(value)}>
              {t(`types.${key}`)}
            </button>
          ))}
          {/* moving money between accounts has its own form */}
          <button type="button" aria-pressed="false" onClick={() => navigate("/accounts/transfer", { replace: true, state: { back: "/add" } })}>
            {t("types.transfer")}
          </button>
        </div>
      )}

      {/* what this kind of entry does, like the line on the transfer form */}
      <p className="muted">{t(type === "INCOME" ? "entry.incomeHint" : "entry.expenseHint")}</p>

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
          {t("entry.amount")} <Required />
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
            {t("entry.account")} <Required />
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
            placeholder={t("entry.chooseAccount")}
          />
        </div>

        <div className="field">
          <label id="f-category-label" htmlFor="f-category">
            {t("entry.category")} <Required />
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
            placeholder={t("entry.chooseCategory")}
          />
        </div>

        <div className="field">
          <label id="f-date-label" htmlFor="f-date">
            {t("entry.date")} <Required />
          </label>
          <DatePicker id="f-date" labelId="f-date-label" value={date} onChange={setDate} max={todayISO()} />
        </div>

        <div className="field">
          <label htmlFor="f-note">
            {t("entry.note")} <small>({t("common.optional")})</small>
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
        {busy === "save" ? t("common.saving") : editing ? t("common.saveChanges") : t(BY_TYPE[type].save)}
      </button>

      {editing && (
        <>
          <div className="btn-row">
            <Link to={back} className="btn btn-ghost">
              {t("common.cancel")}
            </Link>
            <button type="button" className="btn btn-danger" disabled={Boolean(busy)} onClick={() => setConfirmOpen(true)}>
              {t("common.delete")}
            </button>
          </div>

          <ConfirmDialog
            open={confirmOpen}
            title={t("entry.deleteTitle")}
            busy={busy === "delete"}
            onConfirm={handleDelete}
            onCancel={() => setConfirmOpen(false)}
          >
            <Trans
              i18nKey={BY_TYPE[entry.type].confirm}
              values={{
                amount: formatINR(entry.amount),
                category: entryCategory ? ` (${categoryName(entryCategory)})` : "",
              }}
              components={{ b: <strong /> }}
            />
          </ConfirmDialog>
        </>
      )}
    </form>
  );
}
