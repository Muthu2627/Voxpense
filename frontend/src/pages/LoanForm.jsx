import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams } from "react-router-dom";
import { createLoan, getLoan, getMeta, updateLoan } from "../api/index.js";
import Alert from "../components/Alert.jsx";
import DatePicker from "../components/DatePicker.jsx";
import Dropdown from "../components/Dropdown.jsx";
import PageLoader from "../components/PageLoader.jsx";
import Required from "../components/Required.jsx";
import { useSession } from "../session/SessionContext.jsx";
import { accountLabel } from "../utils/accounts.js";
import { formatDate, todayISO } from "../utils/date.js";
import { errorMessage } from "../utils/errors.js";
import { accountIcon } from "../utils/icons.js";
import { cleanAmount, formatINR } from "../utils/money.js";

const DIRECTIONS = [
  { value: "LENT", key: "iLent" },
  { value: "BORROWED", key: "iBorrowed" },
];
const RATE_PERIODS = [
  { value: "MONTH", key: "perMonth" },
  { value: "YEAR", key: "perYear" },
];

// Add a loan (/accounts/loans/new) and change one (/accounts/loans/:id/edit).
// A loan is money lent to a person or borrowed from one. Interest is optional.
// Once a loan has repayments, its type, amount, date and interest are fixed
// (the server refuses a change): only the person, due date, account and note can change.
export default function LoanForm() {
  const { id } = useParams();
  const editing = id !== undefined;
  const loanId = Number(id);
  const navigate = useNavigate();
  const { t } = useTranslation();
  const { can } = useSession();
  const back = editing ? `/accounts/loans/${loanId}` : "/accounts/loans";

  const [meta, setMeta] = useState(null);
  const [loan, setLoan] = useState(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [missing, setMissing] = useState(false);

  const [direction, setDirection] = useState("LENT");
  const [person, setPerson] = useState("");
  const [amount, setAmount] = useState("");
  const [accountId, setAccountId] = useState("");
  const [date, setDate] = useState(todayISO);
  const [dueDate, setDueDate] = useState("");
  const [rate, setRate] = useState("");
  const [ratePeriod, setRatePeriod] = useState("MONTH");
  const [note, setNote] = useState("");

  const [errors, setErrors] = useState({});
  const [saveError, setSaveError] = useState("");
  const [busy, setBusy] = useState(false);

  const personRef = useRef(null);
  const amountRef = useRef(null);
  const accountRef = useRef(null);
  const dueRef = useRef(null);

  useEffect(() => {
    let cancelled = false;
    const load = editing ? getLoan(loanId).catch((error) => (error.status === 404 ? "missing" : Promise.reject(error))) : Promise.resolve(null);
    Promise.all([getMeta(), load])
      .then(([data, found]) => {
        if (cancelled) return;
        if (found === "missing") setMissing(true);
        else if (found) {
          setLoan(found);
          setDirection(found.direction);
          setPerson(found.person);
          setAmount(String(found.amount));
          setAccountId(String(found.account_id));
          setDate(found.date);
          setDueDate(found.due_date ?? "");
          setRate(found.rate ? String(found.rate) : "");
          setRatePeriod(found.rate_period);
          setNote(found.note ?? "");
        } else if (data.default_account_id != null) {
          setAccountId(String(data.default_account_id));
        }
        setMeta(data);
      })
      .catch(() => !cancelled && setLoadFailed(true));
    return () => {
      cancelled = true;
    };
  }, [editing, loanId]);

  const fixed = Boolean(loan?.repayment_count); // has repayments
  const lent = direction === "LENT";
  const accountOptions = (meta?.accounts ?? []).map((a) => ({ value: String(a.id), label: accountLabel(a), ...accountIcon(a) }));
  const errorList = [errors.person, errors.amount, errors.account, errors.due, errors.rate, saveError].filter(Boolean);
  const clearErrors = () => {
    setErrors({});
    setSaveError("");
  };
  const clearError = (field) => setErrors((current) => (current[field] ? { ...current, [field]: undefined } : current));

  async function handleSubmit(event) {
    event.preventDefault();
    setSaveError("");
    const value = Number(amount);
    const percent = Number(rate) || 0;
    const found = {};
    if (!person.trim()) found.person = t("loans.needPerson");
    if (!(value > 0)) found.amount = t("entry.needAmount");
    if (!accountId) found.account = t("entry.needAccount");
    if (dueDate && dueDate < date) found.due = t("loans.dueBeforeStart");
    if (percent > 100) found.rate = t("loans.rateTooHigh");
    setErrors(found);
    const firstWrong = found.person ? personRef : found.amount ? amountRef : found.account ? accountRef : found.due ? dueRef : null;
    if (Object.keys(found).length) {
      firstWrong?.current?.focus();
      return;
    }

    const body = {
      direction,
      person: person.trim(),
      amount: value,
      account_id: Number(accountId),
      date,
      due_date: dueDate || null,
      rate: percent,
      rate_period: ratePeriod,
      note: note.trim(),
    };
    setBusy(true);
    try {
      const saved = editing ? await updateLoan(loanId, body) : await createLoan(body);
      const key = editing ? "loans.saved" : lent ? "loans.addedLent" : "loans.addedBorrowed";
      navigate(`/accounts/loans/${saved.id}`, { state: { message: t(key, { amount: formatINR(value), person: body.person }) } });
    } catch (error) {
      if (error.code === "not_enough_balance" || error.code === "more_than_due") {
        setErrors({ amount: errorMessage(error, "loans.saveFailed") });
        amountRef.current?.focus();
      } else if (error.field === "due_date") {
        setErrors({ due: errorMessage(error, "loans.saveFailed") });
      } else {
        setSaveError(error.code === "not_found" ? t("loans.missing") : errorMessage(error, "loans.saveFailed"));
      }
      setBusy(false);
    }
  }

  if (loadFailed) return <Alert kind="error">{t("loans.loadFailed")}</Alert>;
  if (!meta) return <PageLoader />;

  const backLink = (
    <Link to={missing ? "/accounts/loans" : back} className="btn btn-ghost">
      {t("loans.backToLoans")}
    </Link>
  );
  if (missing) {
    return (
      <div className="page">
        <Alert kind="error">{t("loans.missing")}</Alert>
        {backLink}
      </div>
    );
  }
  if (editing ? loan && !can.edit(loan) : !can.write) {
    return (
      <div className="page">
        <p className="callout">{t(editing ? "loans.notYours" : "loans.viewOnly")}</p>
        {backLink}
      </div>
    );
  }
  if (meta.accounts.length === 0) {
    return <p className="callout">{t("entry.needAccountFirst")}</p>;
  }

  return (
    <form className="form" onSubmit={handleSubmit} noValidate>
      <div className="seg" role="group" aria-label={t("loans.kind")}>
        {DIRECTIONS.map(({ value, key }) => (
          <button key={value} type="button" aria-pressed={direction === value} disabled={fixed && direction !== value} onClick={() => setDirection(value)}>
            {t(`loans.${key}`)}
          </button>
        ))}
      </div>

      {fixed && <p className="callout">{t("loans.fixed")}</p>}

      {errorList.length > 0 && (
        <Alert kind="error" onClose={clearErrors}>
          <ul>
            {errorList.map((message) => (
              <li key={message}>{message}</li>
            ))}
          </ul>
        </Alert>
      )}

      <div className="form-grid">
        <div className="field">
          <label htmlFor="l-person">
            {t(lent ? "loans.lentTo" : "loans.borrowedFrom")} <Required />
          </label>
          <input
            id="l-person"
            ref={personRef}
            className={errors.person ? "text-in invalid" : "text-in"}
            maxLength={60}
            autoComplete="off"
            placeholder={t("loans.personPlaceholder")}
            aria-required="true"
            aria-invalid={Boolean(errors.person)}
            value={person}
            onChange={(e) => {
              setPerson(e.target.value);
              clearError("person");
            }}
          />
        </div>

        <div className="field">
          <label htmlFor="l-amount">
            {t("loans.amount")} <Required />
          </label>
          <div className={errors.amount ? "amount-in invalid" : "amount-in"}>
            <span aria-hidden="true">₹</span>
            <input
              id="l-amount"
              ref={amountRef}
              inputMode="decimal"
              autoComplete="off"
              placeholder="0"
              disabled={fixed}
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

        <div className="field">
          <label id="l-account-label" htmlFor="l-account">
            {t(lent ? "loans.paidFrom" : "loans.receivedIn")} <Required />
          </label>
          <Dropdown
            id="l-account"
            labelId="l-account-label"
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
          <label id="l-date-label" htmlFor="l-date">
            {t("loans.date")} <Required />
          </label>
          {fixed ? (
            <div className="text-in soon-box">{formatDate(date)}</div>
          ) : (
            <DatePicker id="l-date" labelId="l-date-label" value={date} onChange={setDate} max={todayISO()} />
          )}
        </div>

        <div className="field" ref={dueRef} tabIndex={-1}>
          <label id="l-due-label" htmlFor="l-due">
            {t("loans.dueDate")} <small>({t("common.optional")})</small>
          </label>
          <DatePicker
            id="l-due"
            labelId="l-due-label"
            value={dueDate}
            onChange={(next) => {
              setDueDate(next);
              clearError("due");
            }}
            placeholder={t("loans.noDueDate")}
            onClear={() => setDueDate("")}
          />
          <small>{t("loans.dueHint")}</small>
        </div>

        <div className="field">
          <label htmlFor="l-rate">
            {t("loans.interest")} <small>({t("common.optional")})</small>
          </label>
          <div className="rate-row">
            <div className={errors.rate ? "amount-in invalid" : "amount-in"}>
              <input
                id="l-rate"
                inputMode="decimal"
                autoComplete="off"
                placeholder="0"
                disabled={fixed}
                aria-describedby="l-rate-hint"
                value={rate}
                onChange={(e) => {
                  setRate(cleanAmount(e.target.value));
                  clearError("rate");
                }}
              />
              <span aria-hidden="true">%</span>
            </div>
            <div className="seg seg-small" role="group" aria-label={t("loans.ratePeriod")}>
              {RATE_PERIODS.map(({ value, key }) => (
                <button key={value} type="button" aria-pressed={ratePeriod === value} disabled={fixed && ratePeriod !== value} onClick={() => setRatePeriod(value)}>
                  {t(`loans.${key}`)}
                </button>
              ))}
            </div>
          </div>
          <small id="l-rate-hint">{t("loans.interestHint")}</small>
        </div>
      </div>

      <div className="field">
        <label htmlFor="l-note">
          {t("entry.note")} <small>({t("common.optional")})</small>
        </label>
        <input id="l-note" className="text-in" maxLength={120} value={note} onChange={(e) => setNote(e.target.value)} />
      </div>

      <button type="submit" className="btn btn-primary" disabled={busy}>
        {busy ? t("common.saving") : editing ? t("common.saveChanges") : t("loans.save")}
      </button>
      <div className="btn-row single">
        <Link to={back} className="btn btn-ghost">
          {t("common.cancel")}
        </Link>
      </div>
    </form>
  );
}
