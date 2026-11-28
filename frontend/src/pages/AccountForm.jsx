import { useEffect, useRef, useState } from "react";
import { Trans, useTranslation } from "react-i18next";
import { Link, useNavigate, useParams } from "react-router-dom";
import { createAccount, deleteAccount, getAccounts, updateAccount } from "../api/index.js";
import Alert from "../components/Alert.jsx";
import ConfirmDialog from "../components/ConfirmDialog.jsx";
import Dropdown from "../components/Dropdown.jsx";
import PageLoader from "../components/PageLoader.jsx";
import Required from "../components/Required.jsx";
import { ACCOUNT_TYPES, accountTypeName, isOwedType } from "../utils/accounts.js";
import { accountIcon } from "../utils/icons.js";
import { cleanAmount, formatINR } from "../utils/money.js";

// Add account (/accounts/new) and edit account (/accounts/:id/edit).
export default function AccountForm() {
  const { id } = useParams();
  const editing = id !== undefined;
  const accountId = Number(id);
  const navigate = useNavigate();
  const { t } = useTranslation();

  // Loan and Investment are listed but can't be chosen yet.
  const typeOptions = ACCOUNT_TYPES.map((type) => ({
    value: type.value,
    label: accountTypeName(type.value),
    ...accountIcon({ type: type.value }),
    disabled: Boolean(type.comingSoon),
    badge: type.comingSoon ? t("common.comingSoon") : undefined,
  }));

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
    if (!trimmed) found.name = t("accountForm.needName");
    else if (accounts.some((a) => a.id !== accountId && a.name.trim().toLowerCase() === trimmed.toLowerCase()))
      found.name = t("accountForm.nameTaken");
    if (!type) found.type = t("accountForm.needType");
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
      navigate("/accounts", { state: { message: t(editing ? "accounts.saved" : "accounts.added", { name: trimmed }) } });
    } catch (error) {
      setSaveError(
        t(error.status === 409 ? "accountForm.nameTaken" : error.status === 404 ? "accountForm.missing" : "accountForm.saveFailed")
      );
      setBusy("");
    }
  }

  // Delete button: ask first. The account is removed only from the modal.
  function askDelete() {
    setSaveError("");
    if (accounts.length <= 1) {
      setSaveError(t("accountForm.keepOne"));
      return;
    }
    setConfirmOpen(true);
  }

  async function handleDelete() {
    setBusy("delete");
    try {
      await deleteAccount(accountId);
      navigate("/accounts", { state: { message: t("accounts.deleted", { name: account.name }) } });
    } catch (error) {
      const count = error.data?.entry_count;
      setSaveError(
        count
          ? count === 1
            ? t("accountForm.inUseOne")
            : t("accountForm.inUseMany", { count })
          : t("accountForm.deleteFailed")
      );
      setConfirmOpen(false);
      setBusy("");
    }
  }

  if (loadFailed) {
    return <Alert kind="error">{t("accountForm.loadFailed")}</Alert>;
  }
  if (!accounts) {
    return <PageLoader />;
  }
  if (editing && !account) {
    return (
      <div className="page">
        <Alert kind="error">{t("accountForm.missing")}</Alert>
        <Link to="/accounts" className="btn btn-ghost">
          {t("accountForm.backToAccounts")}
        </Link>
      </div>
    );
  }

  const amountLabel = owed
    ? editing
      ? t("accountForm.openingOwed")
      : t("accountForm.owedNow")
    : editing
      ? t("accountForm.openingBalance")
      : t("accountForm.balanceNow");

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
            ? t("accountForm.owedToday", { amount: formatINR(Math.max(0, -account.balance)) })
            : t("accountForm.balanceToday", { amount: formatINR(account.balance) })}
        </p>
      )}

      <div className="form-grid">
        <div className="field">
          <label htmlFor="a-name">
            {t("accountForm.name")} <Required />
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
            {t("accountForm.type")} <Required />
          </label>
          <Dropdown
            id="a-type"
            labelId="a-type-label"
            ref={typeRef}
            value={type}
            onChange={changeType}
            options={typeOptions}
            placeholder={t("accountForm.chooseType")}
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
            ? t("accountForm.owedHint")
            : t("accountForm.zeroHint")}
        </small>
      </div>

      {type === "CREDIT_CARD" && (
        <div className="form-grid">
          {[t("accountForm.billDate"), t("accountForm.dueDate")].map((label) => (
            <div className="field" key={label}>
              <span className="field-label">
                {label} <span className="badge">{t("common.comingSoon")}</span>
              </span>
              <div className="text-in soon-box">{t("accountForm.notAvailable")}</div>
            </div>
          ))}
        </div>
      )}

      <label className="check">
        <input type="checkbox" checked={isDefault} onChange={(e) => setIsDefault(e.target.checked)} />
        {t("accountForm.useDefault")}
      </label>

      <button type="submit" className="btn btn-primary" disabled={Boolean(busy)}>
        {busy === "save" ? t("common.saving") : editing ? t("common.saveChanges") : t("accounts.addAccount")}
      </button>

      <div className={editing ? "btn-row" : "btn-row single"}>
        <Link to="/accounts" className="btn btn-ghost">
          {t("common.cancel")}
        </Link>
        {editing && (
          <button type="button" className="btn btn-danger" disabled={Boolean(busy)} onClick={askDelete}>
            {t("common.delete")}
          </button>
        )}
      </div>

      {editing && (
        <ConfirmDialog
          open={confirmOpen}
          title={t("accountForm.deleteTitle")}
          busy={busy === "delete"}
          onConfirm={handleDelete}
          onCancel={() => setConfirmOpen(false)}
        >
          <Trans i18nKey="accountForm.deleteText" values={{ name: account.name }} components={{ b: <strong /> }} />
        </ConfirmDialog>
      )}
    </form>
  );
}
