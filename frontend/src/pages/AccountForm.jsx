import { useEffect, useRef, useState } from "react";
import { Trans, useTranslation } from "react-i18next";
import { Link, useNavigate, useParams } from "react-router-dom";
import { createAccount, deleteAccount, getAccounts, updateAccount } from "../api/index.js";
import Alert from "../components/Alert.jsx";
import ConfirmDialog from "../components/ConfirmDialog.jsx";
import Dropdown from "../components/Dropdown.jsx";
import PageLoader from "../components/PageLoader.jsx";
import Required from "../components/Required.jsx";
import { useSession } from "../session/SessionContext.jsx";
import { ACCOUNT_TYPES, accountName, accountTypeName, isOwedType } from "../utils/accounts.js";
import { errorMessage } from "../utils/errors.js";
import { accountIcon } from "../utils/icons.js";
import { cleanAmount, formatINR } from "../utils/money.js";
import LoanForm from "./LoanForm.jsx";

// Add account (/accounts/new) and edit account (/accounts/:id/edit).
export default function AccountForm() {
  const { id } = useParams();
  const editing = id !== undefined;
  const accountId = Number(id);
  const navigate = useNavigate();
  const { t } = useTranslation();
  const { can } = useSession();

  // Investment is listed but can't be chosen yet. Loan shows the loan's own fields (lent /
  // borrowed, amount, interest...); an account can't be changed into a loan.
  const typeOptions = ACCOUNT_TYPES.map((type) => ({
    value: type.value,
    label: accountTypeName(type.value),
    ...accountIcon({ type: type.value }),
    disabled: Boolean(type.comingSoon || (type.loanFields && editing)),
    badge: type.comingSoon ? t("common.comingSoon") : undefined,
  }));

  const [accounts, setAccounts] = useState(null); // every account, once loaded
  const [loadFailed, setLoadFailed] = useState(false);

  const [name, setName] = useState("");
  const [type, setType] = useState("");
  const [amount, setAmount] = useState(""); // balance, or amount owed for a credit card
  const [isDefault, setIsDefault] = useState(false);
  // credit card only: day of the month the bill comes and the day it must be paid by
  const [billDay, setBillDay] = useState("");
  const [dueDay, setDueDay] = useState("");
  // credit card only: % a month on a bill not paid in full, and the late fee (app/cards.py)
  const [cardRate, setCardRate] = useState("");
  const [lateFee, setLateFee] = useState("");

  const [errors, setErrors] = useState({}); // one message per mandatory field that is wrong
  const [saveError, setSaveError] = useState("");
  const [busy, setBusy] = useState(""); // "save" or "delete" while that call is running
  const [confirmOpen, setConfirmOpen] = useState(false); // the "Delete this account?" modal

  const nameRef = useRef(null);
  const typeRef = useRef(null);

  const account = editing ? accounts?.find((a) => a.id === accountId) : undefined;
  const owed = isOwedType(type);
  const defaultLocked = Boolean(account?.is_default);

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
          // money owed comes back negative but is typed, and sent, as a plain number
          setAmount(String(Math.abs(current.opening)));
          setIsDefault(current.is_default);
          setBillDay(current.bill_day ? String(current.bill_day) : "");
          setDueDay(current.due_day ? String(current.due_day) : "");
          setCardRate(current.card_rate ? String(current.card_rate) : "");
          setLateFee(current.late_fee ? String(current.late_fee) : "");
        }
      })
      .catch(() => !cancelled && setLoadFailed(true));
    return () => {
      cancelled = true;
    };
  }, [editing, accountId]);

  const errorList = [errors.name, errors.type, errors.charges, saveError].filter(Boolean);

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
    const isCard = type === "CREDIT_CARD";
    const charges = isCard && (Number(cardRate) > 0 || Number(lateFee) > 0);
    if (charges && !(billDay && dueDay)) found.charges = t("accountForm.needBillDays");
    else if (isCard && Number(cardRate) > 10) found.charges = t("accountForm.rateTooHigh");
    setErrors(found);

    const firstWrong = found.name ? nameRef : found.type ? typeRef : null;
    if (firstWrong) {
      firstWrong.current?.focus();
      return;
    }
    if (found.charges) return;

    // The server keeps the bill day, due day and charges only for a credit card.
    const body = {
      name: trimmed,
      type,
      opening: Number(amount) || 0, // always positive; an empty box means zero
      is_default: isDefault,
      bill_day: Number(billDay) || null,
      due_day: Number(dueDay) || null,
      card_rate: isCard ? Number(cardRate) || 0 : 0,
      late_fee: isCard ? Number(lateFee) || 0 : 0,
    };

    setBusy("save");
    try {
      if (editing) await updateAccount(accountId, body);
      else await createAccount(body);
      navigate("/accounts", { state: { message: t(editing ? "accounts.saved" : "accounts.added", { name: trimmed }) } });
    } catch (error) {
      if (error.code === "duplicate_name") {
        setErrors({ name: t("accountForm.nameTaken") });
        nameRef.current?.focus();
      } else {
        setSaveError(error.code === "not_found" ? t("accountForm.missing") : errorMessage(error, "accountForm.saveFailed"));
      }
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
      navigate("/accounts", { state: { message: t("accounts.deleted", { name: accountName(account) }) } });
    } catch (error) {
      setSaveError(errorMessage(error, "accountForm.deleteFailed"));
      setConfirmOpen(false);
      setBusy("");
    }
  }

  if (!can.manage) {
    // reached by its address: accounts are the Owner's to change
    return (
      <div className="page">
        <p className="callout">{t("accounts.ownersOnly")}</p>
        <Link to="/accounts" className="btn btn-ghost">
          {t("accountForm.backToAccounts")}
        </Link>
      </div>
    );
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

  // "Not set", then the 1st to the 31st of every month
  const dayOptions = [
    { value: "", label: t("accountForm.noDay") },
    ...Array.from({ length: 31 }, (_, i) => ({ value: String(i + 1), label: t("accountForm.day", { day: i + 1 }) })),
  ];

  const typeField = (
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
  );

  // A loan account: the same Name and Type at the top, then the loan's own fields
  if (!editing && ACCOUNT_TYPES.find((option) => option.value === type)?.loanFields) {
    return <LoanForm accountMode={{ name, setName, typeField, back: "/accounts" }} />;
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
          {account.is_owed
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
            maxLength={60}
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

        {typeField}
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
            onChange={(e) => setAmount(cleanAmount(e.target.value))}
          />
        </div>
        <small id="a-amount-hint">
          {owed
            ? t("accountForm.owedHint")
            : t("accountForm.zeroHint")}
        </small>
      </div>

      {type === "CREDIT_CARD" && (
        <>
          <div className="form-grid">
            {[
              ["a-bill", t("accountForm.billDate"), billDay, setBillDay],
              ["a-due", t("accountForm.dueDate"), dueDay, setDueDay],
            ].map(([fieldId, label, value, change]) => (
              <div className="field" key={fieldId}>
                <label id={`${fieldId}-label`} htmlFor={fieldId}>
                  {label} <small>({t("common.optional")})</small>
                </label>
                <Dropdown id={fieldId} labelId={`${fieldId}-label`} value={value} onChange={change} options={dayOptions} />
              </div>
            ))}
          </div>
          <small className="muted small">{t("accountForm.cardHint")}</small>
          <div className="form-grid">
            <div className="field">
              <label htmlFor="a-rate">
                {t("accountForm.cardRate")} <small>({t("common.optional")})</small>
              </label>
              <div className={errors.charges ? "amount-in invalid" : "amount-in"}>
                <input
                  id="a-rate"
                  inputMode="decimal"
                  autoComplete="off"
                  placeholder="3.5"
                  value={cardRate}
                  onChange={(e) => {
                    setCardRate(cleanAmount(e.target.value));
                    clearError("charges");
                  }}
                />
                <span aria-hidden="true">%</span>
              </div>
            </div>
            <div className="field">
              <label htmlFor="a-fee">
                {t("accountForm.lateFee")} <small>({t("common.optional")})</small>
              </label>
              <div className={errors.charges ? "amount-in invalid" : "amount-in"}>
                <span aria-hidden="true">₹</span>
                <input
                  id="a-fee"
                  inputMode="decimal"
                  autoComplete="off"
                  placeholder="0"
                  value={lateFee}
                  onChange={(e) => {
                    setLateFee(cleanAmount(e.target.value));
                    clearError("charges");
                  }}
                />
              </div>
            </div>
          </div>
          <small className="muted small">{t("accountForm.chargesHint")}</small>
        </>
      )}

      <label className="check">
        <input
          type="checkbox"
          checked={isDefault}
          // the server needs one default account: it can only be moved by
          // making another account the default, not switched off here
          disabled={defaultLocked}
          aria-describedby={defaultLocked ? "a-default-hint" : undefined}
          onChange={(e) => setIsDefault(e.target.checked)}
        />
        {t("accountForm.useDefault")}
      </label>
      {defaultLocked && (
        <small id="a-default-hint" className="muted small">
          {t("accountForm.defaultLocked")}
        </small>
      )}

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
