import { useEffect, useRef, useState } from "react";
import { Trans, useTranslation } from "react-i18next";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { createLoan, getLoan, getLoans, getMeta, updateLoan } from "../api/index.js";
import Alert from "../components/Alert.jsx";
import DatePicker from "../components/DatePicker.jsx";
import Dropdown from "../components/Dropdown.jsx";
import PageLoader from "../components/PageLoader.jsx";
import Required from "../components/Required.jsx";
import { useSession } from "../session/SessionContext.jsx";
import { accountLabel, forEntries } from "../utils/accounts.js";
import { formatDate, todayISO } from "../utils/date.js";
import { errorMessage } from "../utils/errors.js";
import { accountIcon } from "../utils/icons.js";
import { closedText, isLent, rateText } from "../utils/loans.js";
import { cleanAmount, formatINR } from "../utils/money.js";

const DIRECTIONS = [
  { value: "LENT", key: "iLent" },
  { value: "BORROWED", key: "iBorrowed" },
];
const RATE_PERIODS = [
  { value: "MONTH", key: "perMonth" },
  { value: "YEAR", key: "perYear" },
];
const KINDS = [
  { value: "SIMPLE", key: "simpleLong" },
  { value: "COMPOUND", key: "compoundLong" },
];
const NO_MONEY = "none"; // the account choice "No money moves now"

// Add a loan (/accounts/loans/new) and change one (/accounts/loans/:id/edit).
// A loan is an account. On a new loan you can pick an existing loan to add the
// money to (a top-up). If you don't, and an open loan with the same person and
// terms exists, the server says so and the form asks: add to it, or a new loan.
// Changing the terms works every interest row out again.
// The voice panel can open this form filled in (location.state.prefill).
// Add account shows it when Loan is chosen as the type: accountMode = { name, setName,
// typeField, back }. The name is the account form's own (so it stays when the type is
// changed back), its Type field sits next to it, and saving goes back to Accounts.
export default function LoanForm({ accountMode = null }) {
  const { id } = useParams();
  const editing = id !== undefined;
  const loanId = Number(id);
  const navigate = useNavigate();
  const location = useLocation();
  const { t } = useTranslation();
  const { can } = useSession();
  // opened from Add account (choosing Loan): Cancel goes back there
  const back = accountMode?.back ?? (editing ? `/accounts/loans/${loanId}` : location.state?.back ?? "/accounts/loans");

  const [meta, setMeta] = useState(null);
  const [loans, setLoans] = useState([]);
  const [loan, setLoan] = useState(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [missing, setMissing] = useState(false);

  const [direction, setDirection] = useState("LENT");
  const [pickedId, setPickedId] = useState(""); // an existing loan to add to
  const [ownName, setOwnName] = useState("");
  const name = accountMode ? accountMode.name : ownName;
  const setName = accountMode ? accountMode.setName : setOwnName;
  const [amount, setAmount] = useState("");
  const [accountId, setAccountId] = useState("");
  const [date, setDate] = useState(todayISO);
  const [dueDate, setDueDate] = useState("");
  const [rate, setRate] = useState("");
  const [ratePeriod, setRatePeriod] = useState("MONTH");
  const [kind, setKind] = useState("SIMPLE");
  const [interestDay, setInterestDay] = useState("");
  const [note, setNote] = useState("");

  const [errors, setErrors] = useState({});
  const [saveError, setSaveError] = useState("");
  const [busy, setBusy] = useState(false);
  const [same, setSame] = useState(null); // { loan_account_id, name, owed } from a 409 same_loan

  const nameRef = useRef(null);
  const amountRef = useRef(null);
  const accountRef = useRef(null);
  const dueRef = useRef(null);

  useEffect(() => {
    let cancelled = false;
    const load = editing ? getLoan(loanId).catch((error) => (error.status === 404 ? "missing" : Promise.reject(error))) : Promise.resolve(null);
    Promise.all([getMeta(), load, editing ? Promise.resolve({ items: [] }) : getLoans()])
      .then(([data, found, list]) => {
        if (cancelled) return;
        if (found === "missing") setMissing(true);
        else if (found) {
          setLoan(found);
          setDirection(found.direction);
          setName(found.name);
          setAmount(found.opening ? String(found.opening) : "");
          setDate(found.start_date ?? todayISO());
          setDueDate(found.due_date ?? "");
          setRate(found.rate ? String(found.rate) : "");
          setRatePeriod(found.rate_period);
          setKind(found.interest_kind);
          setInterestDay(found.interest_day ? String(found.interest_day) : "");
          setNote(found.note ?? "");
        } else {
          const prefill = location.state?.prefill ?? {};
          if (prefill.direction) setDirection(prefill.direction);
          if (prefill.name) setName(prefill.name);
          if (prefill.amount) setAmount(String(prefill.amount));
          if (prefill.rate) setRate(String(prefill.rate));
          if (prefill.rate_period) setRatePeriod(prefill.rate_period);
          if (prefill.interest_kind) setKind(prefill.interest_kind);
          if (prefill.date) setDate(prefill.date);
          if (prefill.loan_account_id) setPickedId(String(prefill.loan_account_id));
          if (prefill.account_id) setAccountId(String(prefill.account_id));
          else if (data.default_account_id != null) setAccountId(String(data.default_account_id));
        }
        setLoans(list.items ?? []);
        setMeta(data);
      })
      .catch(() => !cancelled && setLoadFailed(true));
    return () => {
      cancelled = true;
    };
    // location.state is read once, when the form opens
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [editing, loanId]);

  const lent = direction === "LENT";
  const picked = loans.find((l) => String(l.id) === pickedId) ?? null;
  // every loan account can be picked: picking one sets lent / borrowed to match it, and
  // adding to a closed one opens it again (the server removes a write-off)
  // (not on Add account: that makes a new loan account; a matching open loan is still offered)
  const pickable = accountMode ? [] : [...loans].sort((a, b) => Number(a.closed) - Number(b.closed));
  const fromOpening = editing ? Boolean(loan?.opening) : accountId === NO_MONEY;
  const moneyOptions = [
    ...(meta?.accounts ?? []).filter(forEntries).map((a) => ({ value: String(a.id), label: accountLabel(a), ...accountIcon(a) })),
    ...(picked ? [] : [{ value: NO_MONEY, label: t("loans.noMoney") }]),
  ];
  const loanOptions = [
    { value: "", label: t("loans.pickLoanNone") },
    ...pickable.map((l) => ({
      value: String(l.id),
      label: `${l.name} · ${t(isLent(l) ? "loans.lent" : "loans.borrowed")} · ${l.closed ? closedText(l) : formatINR(l.total_due)}`,
    })),
  ];
  const errorList = [errors.name, errors.amount, errors.account, errors.due, errors.rate, errors.day, saveError].filter(Boolean);
  const clearErrors = () => {
    setErrors({});
    setSaveError("");
  };
  const clearError = (field) => setErrors((current) => (current[field] ? { ...current, [field]: undefined } : current));

  function validate() {
    const found = {};
    const value = Number(amount);
    const percent = Number(rate) || 0;
    const day = interestDay ? Number(interestDay) : null;
    if (!picked && !name.trim()) found.name = t("loans.needName");
    if ((!editing || fromOpening) && !(value > 0)) found.amount = t("entry.needAmount");
    if (!editing && !accountId) found.account = t("entry.needAccount");
    if (dueDate && dueDate < date) found.due = t("loans.dueBeforeStart");
    if (percent > 100) found.rate = t("loans.rateTooHigh");
    if (day !== null && !(Number.isInteger(day) && day >= 1 && day <= 31)) found.day = t("loans.needInterestDay");
    setErrors(found);
    const firstWrong = found.name ? nameRef : found.amount ? amountRef : found.account ? accountRef : found.due ? dueRef : null;
    if (Object.keys(found).length) {
      firstWrong?.current?.focus();
      return null;
    }
    return { value, percent, day };
  }

  async function submit(extra = {}) {
    const checked = validate();
    if (!checked) return;
    const { value, percent, day } = checked;
    const terms = {
      rate: percent,
      rate_period: ratePeriod,
      interest_kind: kind,
      interest_day: day,
      due_date: dueDate || null,
      note: note.trim(),
    };
    setBusy(true);
    setSaveError("");
    try {
      let saved;
      let message;
      if (editing) {
        saved = await updateLoan(loanId, {
          ...terms,
          name: name.trim(),
          ...(fromOpening ? { opening: value, start_date: date } : {}),
        });
        message = t("loans.saved", { name: saved.name });
      } else {
        const body = {
          ...terms,
          direction,
          name: picked ? picked.name : name.trim(),
          amount: value,
          date,
          account_id: accountId === NO_MONEY ? null : Number(accountId),
          ...(picked ? { loan_account_id: picked.id } : {}),
          ...extra,
        };
        saved = await createLoan(body);
        const toppedUp = Boolean(body.loan_account_id);
        const key = toppedUp ? "loans.toppedUp" : lent ? "loans.addedLent" : "loans.addedBorrowed";
        message = t(key, { amount: formatINR(value), name: saved.name });
      }
      navigate(accountMode ? "/accounts" : `/accounts/loans/${saved.id}`, { state: { message } });
    } catch (error) {
      setBusy(false);
      if (error.code === "same_loan") {
        setSame(error.data);
        return;
      }
      if (error.code === "not_enough_balance" || error.code === "more_than_due") {
        setErrors({ amount: errorMessage(error, "loans.saveFailed") });
        amountRef.current?.focus();
      } else if (error.field === "due_date") {
        setErrors({ due: errorMessage(error, "loans.saveFailed") });
      } else {
        setSaveError(error.code === "not_found" ? t("loans.missing") : errorMessage(error, "loans.saveFailed"));
      }
    }
  }

  function handleSubmit(event) {
    event.preventDefault();
    submit();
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

  const showTerms = !picked; // a top-up keeps the loan's own terms
  const nameField = (
    <div className="field">
      <label htmlFor="l-name">
        {t("loans.name")} <Required />
      </label>
      <input
        id="l-name"
        ref={nameRef}
        className={errors.name ? "text-in invalid" : "text-in"}
        maxLength={60}
        autoComplete="off"
        placeholder={t("loans.namePlaceholder")}
        aria-required="true"
        aria-invalid={Boolean(errors.name)}
        value={name}
        onChange={(e) => {
          setName(e.target.value);
          clearError("name");
        }}
      />
    </div>
  );
  return (
    <form className="form" onSubmit={handleSubmit} noValidate>
      {accountMode && (
        <div className="form-grid">
          {nameField}
          {accountMode.typeField}
        </div>
      )}
      <div className="seg" role="group" aria-label={t("loans.kind")}>
        {DIRECTIONS.map(({ value, key }) => (
          <button
            key={value}
            type="button"
            aria-pressed={direction === value}
            disabled={editing && direction !== value}
            onClick={() => {
              setDirection(value);
              setPickedId("");
            }}
          >
            {t(`loans.${key}`)}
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

      <div className="form-grid">
        {!editing && pickable.length > 0 && (
          <div className="field">
            <label id="l-pick-label" htmlFor="l-pick">
              {t("loans.pickLoan")} <small>({t("common.optional")})</small>
            </label>
            <Dropdown
              id="l-pick"
              labelId="l-pick-label"
              value={pickedId}
              onChange={(next) => {
                setPickedId(next);
                const loan = loans.find((l) => String(l.id) === next);
                if (loan) setDirection(loan.direction);
                if (next && accountId === NO_MONEY) setAccountId(meta.default_account_id != null ? String(meta.default_account_id) : "");
                clearError("name");
              }}
              options={loanOptions}
            />
            <small>
              {picked ? t("loans.keepsTerms", { name: picked.name, terms: rateText(picked) }) : t("loans.pickLoanHint")}
              {picked?.closed && ` ${t("loans.reopensOnAdd")}`}
            </small>
          </div>
        )}

        {!picked && !accountMode && nameField}

        {(!editing || fromOpening) && (
          <div className="field">
            <label htmlFor="l-amount">
              {t(fromOpening ? "loans.amountExisting" : "loans.amount")} <Required />
            </label>
            <div className={errors.amount ? "amount-in invalid" : "amount-in"}>
              <span aria-hidden="true">₹</span>
              <input
                id="l-amount"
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
        )}

        {!editing && (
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
              options={moneyOptions}
              placeholder={t("entry.chooseAccount")}
            />
            {accountId === NO_MONEY && <small>{t("loans.noMoneyHint")}</small>}
          </div>
        )}

        {(!editing || fromOpening) && (
          <div className="field">
            <label id="l-date-label" htmlFor="l-date">
              {t(fromOpening ? "loans.startDate" : "loans.date")} <Required />
            </label>
            <DatePicker id="l-date" labelId="l-date-label" value={date} onChange={setDate} max={todayISO()} />
          </div>
        )}
        {editing && !fromOpening && loan?.start_date && (
          <div className="field">
            <span className="label">{t("loans.date")}</span>
            <div className="text-in soon-box">{formatDate(loan.start_date)}</div>
          </div>
        )}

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

        {showTerms && (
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
                  <button key={value} type="button" aria-pressed={ratePeriod === value} onClick={() => setRatePeriod(value)}>
                    {t(`loans.${key}`)}
                  </button>
                ))}
              </div>
            </div>
            <small id="l-rate-hint">{t("loans.interestHint")}</small>
          </div>
        )}

        {showTerms && Number(rate) > 0 && (
          <div className="field">
            <span className="label" id="l-kind-label">
              {t("loans.interestKind")}
            </span>
            <div className="seg seg-small" role="group" aria-labelledby="l-kind-label">
              {KINDS.map(({ value, key }) => (
                <button key={value} type="button" aria-pressed={kind === value} onClick={() => setKind(value)}>
                  {t(`loans.${key}`)}
                </button>
              ))}
            </div>
            <small>{t(kind === "COMPOUND" ? "loans.compoundHint" : "loans.simpleHint")}</small>
          </div>
        )}

        {showTerms && Number(rate) > 0 && (
          <div className="field">
            <label htmlFor="l-day">
              {t("loans.interestDay")} <small>({t("common.optional")})</small>
            </label>
            <input
              id="l-day"
              className={errors.day ? "text-in invalid" : "text-in"}
              inputMode="numeric"
              maxLength={2}
              autoComplete="off"
              placeholder={t("loans.interestDayPlaceholder")}
              value={interestDay}
              onChange={(e) => {
                setInterestDay(e.target.value.replace(/\D/g, ""));
                clearError("day");
              }}
            />
            <small>{t("loans.interestDayHint")}</small>
          </div>
        )}
      </div>

      <div className="field">
        <label htmlFor="l-note">
          {t("entry.note")} <small>({t("common.optional")})</small>
        </label>
        <input id="l-note" className="text-in" maxLength={120} value={note} onChange={(e) => setNote(e.target.value)} />
      </div>

      {/* An open loan with the same person and terms exists: add to it, or a separate one? */}
      {same && (
        <section className="callout same-loan" role="alertdialog" aria-labelledby="same-title" aria-describedby="same-text">
          <h2 id="same-title">{t("loans.sameTitle")}</h2>
          <p id="same-text">
            <Trans i18nKey="loans.sameText" values={{ name: same.name, owed: formatINR(same.owed) }} components={{ b: <strong /> }} />
          </p>
          <div className="btn-row">
            <button
              type="button"
              className="btn btn-primary"
              disabled={busy}
              autoFocus
              onClick={() => {
                const target = same;
                setSame(null);
                submit({ loan_account_id: target.loan_account_id });
              }}
            >
              {t("loans.sameAdd", { name: same.name })}
            </button>
            <button
              type="button"
              className="btn btn-ghost"
              disabled={busy}
              onClick={() => {
                setSame(null);
                submit({ new_loan: true });
              }}
            >
              {t("loans.sameNew")}
            </button>
          </div>
          <button type="button" className="link" onClick={() => setSame(null)}>
            {t("common.cancel")}
          </button>
        </section>
      )}

      {!same && (
        <button type="submit" className="btn btn-primary" disabled={busy}>
          {busy ? t("common.saving") : editing ? t("common.saveChanges") : t("loans.save")}
        </button>
      )}
      <div className="btn-row single">
        <Link to={back} className="btn btn-ghost">
          {t("common.cancel")}
        </Link>
      </div>

    </form>
  );
}
