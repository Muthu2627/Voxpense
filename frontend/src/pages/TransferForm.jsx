import { useEffect, useRef, useState } from "react";
import { Trans, useTranslation } from "react-i18next";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { createTransfer, deleteTransfer, getMeta, getTransfer, updateTransfer } from "../api/index.js";
import Alert from "../components/Alert.jsx";
import ConfirmDialog from "../components/ConfirmDialog.jsx";
import DatePicker from "../components/DatePicker.jsx";
import Dropdown from "../components/Dropdown.jsx";
import PageLoader from "../components/PageLoader.jsx";
import Required from "../components/Required.jsx";
import { useSession } from "../session/SessionContext.jsx";
import { accountLabel, accountName, forTransfers } from "../utils/accounts.js";
import { todayISO } from "../utils/date.js";
import { errorMessage } from "../utils/errors.js";
import { accountIcon } from "../utils/icons.js";
import { cleanAmount, formatINR } from "../utils/money.js";

// Move money between two accounts (/accounts/transfer) and change one
// (/accounts/transfer/:id/edit). Bank to cash, bank to credit card...
// Both balances change; it is not counted as spent or income.
export default function TransferForm() {
  const { id } = useParams();
  const editing = id !== undefined;
  const transferId = Number(id);
  const navigate = useNavigate();
  const location = useLocation();
  const { t } = useTranslation();
  const { can } = useSession();
  const back = location.state?.back ?? "/accounts";

  const [meta, setMeta] = useState(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [transfer, setTransfer] = useState(null); // the one being edited
  const [missing, setMissing] = useState(false);

  const [amount, setAmount] = useState("");
  const [fromId, setFromId] = useState("");
  const [toId, setToId] = useState("");
  const [date, setDate] = useState(todayISO);
  const [note, setNote] = useState("");

  const [errors, setErrors] = useState({});
  const [saveError, setSaveError] = useState("");
  const [busy, setBusy] = useState("");
  const [confirmOpen, setConfirmOpen] = useState(false);

  const amountRef = useRef(null);
  const fromRef = useRef(null);
  const toRef = useRef(null);

  useEffect(() => {
    let cancelled = false;
    const passed = location.state?.transfer;
    const load = !editing ? Promise.resolve(null) : passed?.id === transferId ? Promise.resolve(passed) : getTransfer(transferId);
    Promise.all([getMeta(), load.catch((error) => (error.status === 404 ? "missing" : Promise.reject(error)))])
      .then(([data, found]) => {
        if (cancelled) return;
        const prefill = !editing ? location.state?.prefill : null; // from the voice: what was said
        if (prefill) {
          if (prefill.amount) setAmount(String(prefill.amount));
          if (prefill.from_account_id) setFromId(String(prefill.from_account_id));
          if (prefill.to_account_id) setToId(String(prefill.to_account_id));
          if (prefill.date) setDate(prefill.date);
        }
        if (found === "missing") setMissing(true);
        else if (found) {
          setTransfer(found);
          setAmount(String(found.amount));
          setFromId(String(found.from_account_id));
          setToId(String(found.to_account_id));
          setDate(found.date);
          setNote(found.note ?? "");
        }
        setMeta(data);
      })
      .catch(() => !cancelled && setLoadFailed(true));
    return () => {
      cancelled = true;
    };
    // location.state is read once, when the form opens
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [editing, transferId]);

  const option = (a) => ({ value: String(a.id), label: `${accountLabel(a)} · ${balanceText(a)}`, selectedLabel: accountLabel(a), ...accountIcon(a) });
  const balanceText = (a) => (a.is_owed ? t("accounts.due", { amount: formatINR(Math.max(0, -a.balance)) }) : formatINR(a.balance));
  // open accounts, loans included (a payment or top-up); a closed one only when it is already chosen
  const accounts = (meta?.accounts ?? []).filter((a) => forTransfers(a) || [fromId, toId].includes(String(a.id)));
  const fromOptions = accounts.map(option);
  const toOptions = accounts.filter((a) => String(a.id) !== fromId).map(option); // not the account the money leaves

  const errorList = [errors.amount, errors.from, errors.to, saveError].filter(Boolean);
  const clearErrors = () => {
    setErrors({});
    setSaveError("");
  };
  const clearError = (field) => setErrors((current) => (current[field] ? { ...current, [field]: undefined } : current));

  async function handleSubmit(event) {
    event.preventDefault();
    setSaveError("");
    const value = Number(amount);
    const found = {};
    if (!(value > 0)) found.amount = t("entry.needAmount");
    if (!fromId) found.from = t("transfer.needFrom");
    if (!toId) found.to = t("transfer.needTo");
    else if (toId === fromId) found.to = t("transfer.sameAccount");
    setErrors(found);
    const firstWrong = found.amount ? amountRef : found.from ? fromRef : found.to ? toRef : null;
    if (firstWrong) {
      firstWrong.current?.focus();
      return;
    }

    const body = { amount: value, from_account_id: Number(fromId), to_account_id: Number(toId), date, note: note.trim() };
    const name = (accountId) => accountName(accounts.find((a) => String(a.id) === accountId));
    setBusy("save");
    try {
      if (editing) await updateTransfer(transferId, body);
      else await createTransfer(body);
      navigate(back, { state: { message: t("transfer.saved", { amount: formatINR(value), from: name(fromId), to: name(toId) }) } });
    } catch (error) {
      if (error.code === "not_enough_balance" || error.code === "more_than_due") {
        setErrors({ amount: errorMessage(error, "transfer.saveFailed") });
        amountRef.current?.focus();
      } else if (error.code === "same_account") {
        setErrors({ to: t("transfer.sameAccount") });
        toRef.current?.focus();
      } else {
        setSaveError(error.code === "not_found" ? t("transfer.missing") : errorMessage(error, "transfer.saveFailed"));
      }
      setBusy("");
    }
  }

  async function handleDelete() {
    setBusy("delete");
    try {
      await deleteTransfer(transferId);
      navigate(back, { state: { message: t("transfer.deleted", { amount: formatINR(transfer.amount) }) } });
    } catch (error) {
      setConfirmOpen(false);
      setSaveError(error.code === "not_found" ? t("transfer.missing") : errorMessage(error, "transfer.deleteFailed"));
      setBusy("");
    }
  }

  if (loadFailed) return <Alert kind="error">{t("transfer.loadFailed")}</Alert>;
  if (!meta) return <PageLoader />;

  const backLink = (
    <Link to={back} className="btn btn-ghost">
      {t("transfer.back")}
    </Link>
  );
  if (missing) {
    return (
      <div className="page">
        <Alert kind="error">{t("transfer.missing")}</Alert>
        {backLink}
      </div>
    );
  }
  if (editing ? transfer && !can.edit(transfer) : !can.write) {
    return (
      <div className="page">
        <p className="callout">{t(editing ? "transfer.notYours" : "transfer.viewOnly")}</p>
        {backLink}
      </div>
    );
  }
  // the same tabs as the Add form, so the three kinds of entry sit side by side
  const tabs = !editing && (
    <div className="seg" role="group" aria-label={t("types.entryType")}>
      {["EXPENSE", "INCOME"].map((type) => (
        <button key={type} type="button" aria-pressed="false" onClick={() => navigate("/add", { replace: true, state: { type } })}>
          {t(`types.${type.toLowerCase()}`)}
        </button>
      ))}
      <button type="button" aria-pressed="true">
        {t("types.transfer")}
      </button>
    </div>
  );
  if (accounts.length < 2) {
    return (
      <div className="page">
        {tabs}
        <p className="callout">{t("transfer.needTwo")}</p>
        {can.manage && (
          <Link to="/accounts/new" className="btn btn-primary">
            {t("accounts.addAccount")}
          </Link>
        )}
      </div>
    );
  }

  return (
    <form className="form" onSubmit={handleSubmit} noValidate>
      {tabs}
      <p className="muted">{t("transfer.hint")}</p>

      {errorList.length > 0 && (
        <Alert kind="error" onClose={clearErrors}>
          <ul>
            {errorList.map((message) => (
              <li key={message}>{message}</li>
            ))}
          </ul>
        </Alert>
      )}

      <div className="field">
        <label htmlFor="t-amount">
          {t("entry.amount")} <Required />
        </label>
        <div className={errors.amount ? "amount-in invalid" : "amount-in"}>
          <span aria-hidden="true">₹</span>
          <input
            id="t-amount"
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
          <label id="t-from-label" htmlFor="t-from">
            {t("transfer.from")} <Required />
          </label>
          <Dropdown
            id="t-from"
            labelId="t-from-label"
            ref={fromRef}
            value={fromId}
            onChange={(next) => {
              setFromId(next);
              if (next === toId) setToId(""); // can't move money to the same account
              clearError("from");
            }}
            required
            invalid={Boolean(errors.from)}
            options={fromOptions}
            placeholder={t("entry.chooseAccount")}
          />
        </div>

        <div className="field">
          <label id="t-to-label" htmlFor="t-to">
            {t("transfer.to")} <Required />
          </label>
          <Dropdown
            id="t-to"
            labelId="t-to-label"
            ref={toRef}
            value={toId}
            onChange={(next) => {
              setToId(next);
              clearError("to");
            }}
            required
            invalid={Boolean(errors.to)}
            options={toOptions}
            placeholder={t("entry.chooseAccount")}
          />
        </div>

        <div className="field">
          <label id="t-date-label" htmlFor="t-date">
            {t("entry.date")} <Required />
          </label>
          <DatePicker id="t-date" labelId="t-date-label" value={date} onChange={setDate} max={todayISO()} />
        </div>

        <div className="field">
          <label htmlFor="t-note">
            {t("entry.note")} <small>({t("common.optional")})</small>
          </label>
          <input id="t-note" className="text-in" maxLength={120} value={note} onChange={(e) => setNote(e.target.value)} />
        </div>
      </div>

      <button type="submit" className="btn btn-primary" disabled={Boolean(busy)}>
        {busy === "save" ? t("common.saving") : editing ? t("common.saveChanges") : t("transfer.save")}
      </button>

      <div className={editing ? "btn-row" : "btn-row single"}>
        <Link to={back} className="btn btn-ghost">
          {t("common.cancel")}
        </Link>
        {editing && (
          <button type="button" className="btn btn-danger" disabled={Boolean(busy)} onClick={() => setConfirmOpen(true)}>
            {t("common.delete")}
          </button>
        )}
      </div>

      {editing && (
        <ConfirmDialog
          open={confirmOpen}
          title={t("transfer.deleteTitle")}
          busy={busy === "delete"}
          onConfirm={handleDelete}
          onCancel={() => setConfirmOpen(false)}
        >
          <Trans i18nKey="transfer.deleteText" values={{ amount: formatINR(transfer.amount) }} components={{ b: <strong /> }} />
        </ConfirmDialog>
      )}
    </form>
  );
}
