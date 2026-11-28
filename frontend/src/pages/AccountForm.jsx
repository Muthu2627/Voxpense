import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { createAccount, deleteAccount, getAccounts, updateAccount } from "../api/index.js";
import Alert from "../components/Alert.jsx";
import ConfirmDialog from "../components/ConfirmDialog.jsx";
import Dropdown from "../components/Dropdown.jsx";
import PageLoader from "../components/PageLoader.jsx";
import Required from "../components/Required.jsx";
import { ACCOUNT_TYPES, isOwedType } from "../utils/accounts.js";
import { accountIcon } from "../utils/icons.js";
import { cleanAmount, formatINR } from "../utils/money.js";

// Loan and Investment are listed but can't be chosen yet.
const TYPE_OPTIONS = ACCOUNT_TYPES.map((t) => ({
  value: t.value,
  label: t.label,
  ...accountIcon({ type: t.value }),
  disabled: Boolean(t.comingSoon),
  badge: t.comingSoon ? "Coming soon" : undefined,
}));

// Add account (/accounts/new) and edit account (/accounts/:id/edit).
export default function AccountForm() {
  const { id } = useParams();
  const editing = id !== undefined;
  const accountId = Number(id);
  const navigate = useNavigate();

  const [accounts, setAccounts] = useState(null); // every account, once loaded
  const [loadFailed, setLoadFailed] = useState(false);

  const [name, setName] = useState("");
  const [type, setType] = useState("");
  const [amount, setAmount] = useState(""); // balance, or amount owed for a credit card
  const [isDefault, setIsDefault] = useState(false);

  const [errors, setErrors] = useState({}); // one message per mandatory field that is wrong
  const [saveError, setSaveError] = useState("");
  const [busy, setBusy] = useState(""); // "save" or "delete" while that call is running
  const [confirmOpen, setConfirmOpen] = useState(false); // the "Delete this account?" modal

  const nameRef = useRef(null);
  const typeRef = useRef(null);

  const account = editing ? accounts?.find((a) => a.id === accountId) : undefined;
  const owed = isOwedType(type);

  useEffect(() => {
    let cancelled = false;
    getAccounts()
      .then((data) => {
        if (cancelled) return;
        setAccounts(data);
        const current = data.find((a) => a.id === accountId);
        if (editing && current) {
          setName(current.name);
          setType(current.type);
          // money owed is stored as a negative number but typed as a plain one
          setAmount(String(isOwedType(current.type) ? Math.abs(current.opening_balance) : current.opening_balance));
          setIsDefault(current.is_default);
        }
      })
      .catch(() => !cancelled && setLoadFailed(true));
    return () => {
      cancelled = true;
    };
  }, [editing, accountId]);

  const errorList = [errors.name, errors.type, saveError].filter(Boolean);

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
    setType(next);
    clearError("type");
    // an amount owed can't be negative, so drop a minus sign typed earlier
    if (isOwedType(next)) setAmount((current) => current.replace("-", ""));
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setSaveError("");

    // Check every mandatory field, so all the problems are shown together.
    const trimmed = name.trim();
    const found = {};
    if (!trimmed) found.name = "Enter an account name.";
    else if (accounts.some((a) => a.id !== accountId && a.name.trim().toLowerCase() === trimmed.toLowerCase()))
      found.name = "An account with this name already exists.";
    if (!type) found.type = "Choose an account type.";
    setErrors(found);

    const firstWrong = found.name ? nameRef : found.type ? typeRef : null;
    if (firstWrong) {
      firstWrong.current?.focus();
      return;
    }

    const value = Number(amount) || 0; // an empty box means zero
    const body = {
      name: trimmed,
      type,
      opening_balance: owed ? -Math.abs(value) : value,
      is_default: isDefault,
    };

    setBusy("save");
    try {
      if (editing) await updateAccount(accountId, body);
      else await createAccount(body);
      navigate("/accounts", { state: { message: editing ? `Saved ${trimmed}.` : `Added ${trimmed}.` } });
    } catch (error) {
      setSaveError(error.status === 409 || error.status === 404 ? error.message : "Couldn't save the account. Please try again.");
      setBusy("");
    }
  }

  // Delete button: ask first. The account is removed only from the modal.
  function askDelete() {
    setSaveError("");
    if (accounts.length <= 1) {
      setSaveError("Keep at least one account.");
      return;
    }
    setConfirmOpen(true);
  }

  async function handleDelete() {
    setBusy("delete");
    try {
      await deleteAccount(accountId);
      navigate("/accounts", { state: { message: `Deleted ${account.name}.` } });
    } catch (error) {
      const count = error.data?.entry_count;
      setSaveError(
        count
          ? count === 1
            ? "1 entry uses this account. Delete it or move it to another account first."
            : `${count} entries use this account. Delete them or move them to another account first.`
          : "Couldn't delete the account. Please try again."
      );
      setConfirmOpen(false);
      setBusy("");
    }
  }

  if (loadFailed) {
    return <Alert kind="error">Couldn't load the account. Please reload the page.</Alert>;
  }
  if (!accounts) {
    return <PageLoader />;
  }
  if (editing && !account) {
    return (
      <div className="page">
        <Alert kind="error">This account doesn't exist any more.</Alert>
        <Link to="/accounts" className="btn btn-ghost">
          Back to accounts
        </Link>
      </div>
    );
  }

  const amountLabel = owed
    ? editing
      ? "Opening amount owed"
      : "Amount owed now"
    : editing
      ? "Opening balance"
      : "Balance now";

  return (
    <form className="form" onSubmit={handleSubmit} noValidate>
      {errorList.length > 0 && (
        <Alert kind="error" onClose={clearErrors}>
          <ul>
            {errorList.map((message) => (
              <li key={message}>{message}</li>
            ))}
          </ul>
        </Alert>
      )}

      {editing && (
        <p className="callout">
          {isOwedType(account.type)
            ? `Owed today, after all entries: ${formatINR(Math.max(0, -account.balance))}`
            : `Balance today, after all entries: ${formatINR(account.balance)}`}
        </p>
      )}

      <div className="form-grid">
        <div className="field">
          <label htmlFor="a-name">
            Name <Required />
          </label>
          <input
            id="a-name"
            ref={nameRef}
            className={errors.name ? "text-in invalid" : "text-in"}
            maxLength={40}
            autoComplete="off"
            aria-required="true"
            aria-invalid={Boolean(errors.name)}
            value={name}
            onChange={(e) => {
              setName(e.target.value);
              clearError("name");
            }}
          />
        </div>

        <div className="field">
          <label id="a-type-label" htmlFor="a-type">
            Type <Required />
          </label>
          <Dropdown
            id="a-type"
            labelId="a-type-label"
            ref={typeRef}
            value={type}
            onChange={changeType}
            options={TYPE_OPTIONS}
            placeholder="Choose a type"
            required
            invalid={Boolean(errors.type)}
          />
        </div>
      </div>

      <div className="field">
        <label htmlFor="a-amount">{amountLabel}</label>
        <div className="amount-in">
          <span aria-hidden="true">₹</span>
          <input
            id="a-amount"
            inputMode="decimal"
            autoComplete="off"
            placeholder="0"
            aria-describedby="a-amount-hint"
            value={amount}
            onChange={(e) => setAmount(cleanAmount(e.target.value, { allowNegative: !owed }))}
          />
        </div>
        <small id="a-amount-hint">
          {owed
            ? "Enter what you owe as a plain number. Voxpense shows it as money due."
            : "Leave it empty if the balance is zero."}
        </small>
      </div>

      {type === "CREDIT_CARD" && (
        <div className="form-grid">
          {["Bill date", "Due date"].map((label) => (
            <div className="field" key={label}>
              <span className="field-label">
                {label} <span className="badge">Coming soon</span>
              </span>
              <div className="text-in soon-box">Not available yet</div>
            </div>
          ))}
        </div>
      )}

      <label className="check">
        <input type="checkbox" checked={isDefault} onChange={(e) => setIsDefault(e.target.checked)} />
        Use as default account
      </label>

      <button type="submit" className="btn btn-primary" disabled={Boolean(busy)}>
        {busy === "save" ? "Saving…" : editing ? "Save changes" : "Add account"}
      </button>

      <div className={editing ? "btn-row" : "btn-row single"}>
        <Link to="/accounts" className="btn btn-ghost">
          Cancel
        </Link>
        {editing && (
          <button type="button" className="btn btn-danger" disabled={Boolean(busy)} onClick={askDelete}>
            Delete
          </button>
        )}
      </div>

      {editing && (
        <ConfirmDialog
          open={confirmOpen}
          title="Delete this account?"
          busy={busy === "delete"}
          onConfirm={handleDelete}
          onCancel={() => setConfirmOpen(false)}
        >
          Are you sure you want to delete <strong>{account.name}</strong>? This can't be undone.
        </ConfirmDialog>
      )}
    </form>
  );
}
