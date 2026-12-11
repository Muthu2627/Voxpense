import { useEffect, useMemo, useRef, useState } from "react";
import { Trans, useTranslation } from "react-i18next";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { addLoanPayment, closeLoan, deleteLoan, getLoan, getMeta, getRepaymentSplit, reopenLoan } from "../api/index.js";
import Alert from "../components/Alert.jsx";
import ConfirmDialog from "../components/ConfirmDialog.jsx";
import DatePicker from "../components/DatePicker.jsx";
import Dropdown from "../components/Dropdown.jsx";
import PageLoader from "../components/PageLoader.jsx";
import Required from "../components/Required.jsx";
import Statement from "../components/Statement.jsx";
import useFlashMessage from "../hooks/useFlashMessage.js";
import { useSession } from "../session/SessionContext.jsx";
import { accountLabel, forEntries } from "../utils/accounts.js";
import { formatDate, todayISO } from "../utils/date.js";
import { errorMessage } from "../utils/errors.js";
import { accountIcon } from "../utils/icons.js";
import { closedText, isLent, rateText } from "../utils/loans.js";
import { cleanAmount, formatINR } from "../utils/money.js";

// One loan (/accounts/loans/:id). A loan is an account: this page shows what is
// owed today, a form for money paid back (or more lent / borrowed), close /
// reopen, and the account's statement with every payment's split and the
// interest rows the app adds. A payment can be back-dated, changed or deleted
// (from the statement, as a transfer): the interest is worked out again.
// The voice panel can open it with a payment filled in (location.state.prefill).
export default function LoanDetail() {
  const { id } = useParams();
  const loanId = Number(id);
  const navigate = useNavigate();
  const location = useLocation();
  const { t } = useTranslation();
  const { can } = useSession();
  const [flash, clearFlash] = useFlashMessage();

  const [meta, setMeta] = useState(null);
  const [loan, setLoan] = useState(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [missing, setMissing] = useState(false);
  const [reload, setReload] = useState(0); // bumps the statement after a change

  const [kind, setKind] = useState("PAYMENT"); // or "TOPUP"
  const [amount, setAmount] = useState("");
  const [date, setDate] = useState(todayISO);
  const [accountId, setAccountId] = useState("");
  const [split, setSplit] = useState(null); // { interest, principal, owed_before, left_after } for what is typed
  const [errors, setErrors] = useState({});
  const [failure, setFailure] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState("");
  const [confirm, setConfirm] = useState(null); // "delete" | "close"
  const [closeDate, setCloseDate] = useState(todayISO);

  const amountRef = useRef(null);

  useEffect(() => {
    let cancelled = false;
    Promise.all([getMeta(), getLoan(loanId).catch((error) => (error.status === 404 ? "missing" : Promise.reject(error)))])
      .then(([data, found]) => {
        if (cancelled) return;
        if (found === "missing") setMissing(true);
        else setLoan(found);
        setMeta(data);
        const prefill = location.state?.prefill;
        if (prefill?.amount) setAmount(String(prefill.amount));
        if (prefill?.kind) setKind(prefill.kind);
        if (prefill?.date) setDate(prefill.date);
        setAccountId(String(prefill?.account_id ?? data.default_account_id ?? ""));
      })
      .catch(() => !cancelled && setLoadFailed(true));
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loanId]);

  // How the typed payment would be used, before it is saved
  useEffect(() => {
    const value = Number(amount);
    if (kind !== "PAYMENT" || !(value > 0) || !loan || loan.closed) {
      setSplit(null);
      return undefined;
    }
    let cancelled = false;
    const timer = setTimeout(() => {
      getRepaymentSplit(loanId, value, date)
        .then((result) => !cancelled && setSplit(result))
        .catch(() => !cancelled && setSplit(null));
    }, 250);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [amount, date, kind, loanId, loan]);

  const accountsById = useMemo(() => new Map((meta?.accounts ?? []).map((a) => [a.id, a])), [meta]);
  const categoriesById = useMemo(() => new Map((meta?.categories ?? []).map((c) => [c.id, c])), [meta]);

  if (loadFailed) return <Alert kind="error">{t("loans.loadFailed")}</Alert>;
  if (!meta) return <PageLoader />;
  if (missing || !loan) {
    return (
      <div className="page">
        <Alert kind="error">{t("loans.missing")}</Alert>
        <Link to="/accounts/loans" className="btn btn-ghost">
          {t("loans.backToLoans")}
        </Link>
      </div>
    );
  }

  const lent = isLent(loan);
  const hasInterest = loan.rate > 0;
  const accountOptions = meta.accounts.filter(forEntries).map((a) => ({ value: String(a.id), label: accountLabel(a), ...accountIcon(a) }));
  const errorList = [errors.amount, errors.account, failure].filter(Boolean);
  const facts = [
    [t("loans.interest"), rateText(loan)],
    loan.interest_day && [t("loans.interestDay"), String(loan.interest_day)],
    [t("loans.date"), loan.start_date ? formatDate(loan.start_date) : "—"],
    [t("loans.dueDate"), loan.due_date ? formatDate(loan.due_date) : t("loans.noDueDate")],
    [t(lent ? "loans.givenTotal" : "loans.borrowedTotal"), formatINR(loan.given_total)],
    [t("loans.repaidSoFar"), formatINR(loan.repaid_total)],
    hasInterest && [t("loans.interestSoFar"), formatINR(loan.interest_total)],
    loan.closed && [closedText(loan), formatDate(loan.closed_on)],
    loan.note && [t("entry.note"), loan.note],
    loan.created_by && [t("loans.addedBy"), loan.created_by.name],
  ].filter(Boolean);

  function after(updated, text) {
    setLoan(updated);
    setMessage(text);
    setReload((n) => n + 1);
    setAmount("");
    setSplit(null);
    setErrors({});
    setFailure("");
  }

  async function savePayment(event) {
    event.preventDefault();
    setMessage("");
    const value = Number(amount);
    const found = {};
    if (!(value > 0)) found.amount = t("entry.needAmount");
    if (!accountId) found.account = t("entry.needAccount");
    setErrors(found);
    if (Object.keys(found).length) {
      amountRef.current?.focus();
      return;
    }
    setBusy("pay");
    try {
      const updated = await addLoanPayment(loanId, { amount: value, account_id: Number(accountId), date, kind });
      const key = kind === "TOPUP" ? "loans.toppedUp" : updated.closed ? "loans.paidAll" : "loans.paymentSaved";
      after(updated, t(key, { amount: formatINR(value), name: updated.name }));
    } catch (error) {
      if (["more_than_owed", "not_enough_balance", "more_than_due"].includes(error.code)) {
        setErrors({ amount: errorMessage(error, "loans.payFailed") });
        amountRef.current?.focus();
      } else {
        setFailure(errorMessage(error, "loans.payFailed"));
      }
    } finally {
      setBusy("");
    }
  }

  async function confirmed() {
    setBusy(confirm);
    try {
      if (confirm === "delete") {
        await deleteLoan(loanId);
        navigate("/accounts/loans", { state: { message: t("loans.deleted", { name: loan.name }) } });
        return;
      }
      const updated = await closeLoan(loanId, closeDate);
      setConfirm(null);
      after(updated, t("loans.closedDone", { name: updated.name }));
    } catch (error) {
      setConfirm(null);
      setFailure(errorMessage(error, confirm === "delete" ? "loans.deleteFailed" : "loans.saveFailed"));
    } finally {
      setBusy("");
    }
  }

  async function reopen() {
    setBusy("reopen");
    try {
      const updated = await reopenLoan(loanId);
      after(updated, t("loans.reopened", { name: updated.name }));
    } catch (error) {
      setFailure(errorMessage(error, "loans.saveFailed"));
    } finally {
      setBusy("");
    }
  }

  const canPay = can.write && loan.close_kind !== "WRITTEN_OFF";
  const owedToday = loan.total_due;
  return (
    <div className="page">
      {(flash || message) && (
        <Alert
          kind="success"
          onClose={() => {
            clearFlash();
            setMessage("");
          }}
        >
          {message || flash}
        </Alert>
      )}
      {errorList.length > 0 && (
        <Alert
          kind="error"
          onClose={() => {
            setErrors({});
            setFailure("");
          }}
        >
          <ul>
            {errorList.map((text) => (
              <li key={text}>{text}</li>
            ))}
          </ul>
        </Alert>
      )}

      <section className="card" aria-labelledby="loan-title">
        <h2 id="loan-title" className="loan-title">
          {loan.name}
          <span className={lent ? "badge badge-income" : "badge badge-expense"}>{t(lent ? "loans.lent" : "loans.borrowed")}</span>
          {loan.closed && <span className="badge">{closedText(loan)}</span>}
          {loan.overdue && <span className="badge badge-overdue">{t("loans.overdueDays", { count: loan.days_overdue })}</span>}
        </h2>

        <div className={hasInterest ? "totals" : "totals single"}>
          <div>
            <span>{t(lent ? "loans.toGet" : "loans.toGive")}</span>
            <strong className={lent ? "pos" : "neg"}>{formatINR(owedToday)}</strong>
          </div>
          {hasInterest && (
            <>
              <div>
                <span>{t("loans.principal")}</span>
                <strong>{formatINR(loan.principal)}</strong>
              </div>
              <div>
                <span>{t("loans.interestUnpaid")}</span>
                <strong>{formatINR(loan.interest_unpaid + loan.interest_pending)}</strong>
              </div>
            </>
          )}
        </div>
        {loan.interest_pending > 0 && (
          <p className="muted small">
            {t("loans.interestPending")}: {formatINR(loan.interest_pending)} · {t("loans.pendingHint")}
          </p>
        )}

        <dl className="kv">
          {facts.map(([label, text]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{text}</dd>
            </div>
          ))}
        </dl>

        {can.edit(loan) && (
          <div className="btn-row">
            <Link to={`/accounts/loans/${loan.id}/edit`} className="btn btn-ghost">
              {t("loans.edit")}
            </Link>
            {loan.close_kind === "WRITTEN_OFF" ? (
              <button type="button" className="btn btn-ghost" disabled={Boolean(busy)} onClick={reopen}>
                {t("loans.reopen")}
              </button>
            ) : (
              !loan.closed && (
                <button type="button" className="btn btn-ghost" disabled={Boolean(busy)} onClick={() => setConfirm("close")}>
                  {t("loans.closeLoan")}
                </button>
              )
            )}
            <button type="button" className="btn btn-danger" disabled={Boolean(busy)} onClick={() => setConfirm("delete")}>
              {t("common.delete")}
            </button>
          </div>
        )}
      </section>

      {canPay && (
        <form className="card form" noValidate onSubmit={savePayment} aria-labelledby="pay-title">
          <h2 id="pay-title">{t(kind === "TOPUP" ? (lent ? "loans.lendMore" : "loans.borrowMore") : lent ? "loans.gotBack" : "loans.gaveBack")}</h2>
          <div className="seg seg-small" role="group" aria-labelledby="pay-title">
            {[
              ["PAYMENT", "loans.payment"],
              ["TOPUP", lent ? "loans.lendMore" : "loans.borrowMore"],
            ].map(([value, key]) => (
              <button key={value} type="button" aria-pressed={kind === value} disabled={value === "PAYMENT" && loan.closed} onClick={() => setKind(value)}>
                {t(key)}
              </button>
            ))}
          </div>
          <div className="form-grid">
            <div className="field">
              <label htmlFor="r-amount">
                {t("entry.amount")} <Required />
              </label>
              <div className={errors.amount ? "amount-in invalid" : "amount-in"}>
                <span aria-hidden="true">₹</span>
                <input
                  id="r-amount"
                  ref={amountRef}
                  inputMode="decimal"
                  autoComplete="off"
                  placeholder="0"
                  aria-required="true"
                  aria-invalid={Boolean(errors.amount)}
                  aria-describedby="r-split"
                  value={amount}
                  onChange={(e) => {
                    setAmount(cleanAmount(e.target.value));
                    setErrors({});
                  }}
                />
              </div>
              {kind === "PAYMENT" && owedToday > 0 && (
                <button type="button" className="link" onClick={() => setAmount(String(owedToday))}>
                  {t("loans.payAll", { amount: formatINR(owedToday) })}
                </button>
              )}
            </div>

            <div className="field">
              <label id="r-date-label" htmlFor="r-date">
                {t("entry.date")} <Required />
              </label>
              <DatePicker id="r-date" labelId="r-date-label" value={date} onChange={setDate} max={todayISO()} />
            </div>

            <div className="field">
              <label id="r-account-label" htmlFor="r-account">
                {t((kind === "PAYMENT") === lent ? "loans.receivedIn" : "loans.paidFrom")} <Required />
              </label>
              <Dropdown
                id="r-account"
                labelId="r-account-label"
                value={accountId}
                onChange={setAccountId}
                options={accountOptions}
                invalid={Boolean(errors.account)}
                required
              />
            </div>
          </div>

          <p id="r-split" className="callout" role="status" hidden={!split}>
            {split && (
              <Trans
                i18nKey="loans.split"
                values={{ interest: formatINR(split.interest), principal: formatINR(split.principal), left: formatINR(split.left_after) }}
                components={{ b: <strong /> }}
              />
            )}
          </p>

          <button type="submit" className="btn btn-primary" disabled={Boolean(busy)}>
            {busy === "pay" ? t("common.saving") : t("loans.savePayment")}
          </button>
        </form>
      )}

      <Statement accountId={loan.id} accountsById={accountsById} categoriesById={categoriesById} reloadKey={reload} />

      <Link to="/accounts/loans" className="btn btn-ghost">
        {t("loans.backToLoans")}
      </Link>

      <ConfirmDialog
        open={Boolean(confirm)}
        title={confirm === "close" ? t("loans.closeTitle") : t("loans.deleteTitle")}
        confirmLabel={confirm === "close" ? t("loans.closeLoan") : undefined}
        tone={confirm === "close" ? "primary" : "danger"}
        busy={busy === "delete" || busy === "close"}
        onConfirm={confirmed}
        onCancel={() => setConfirm(null)}
      >
        {confirm === "delete" && <Trans i18nKey="loans.deleteText" values={{ name: loan.name }} components={{ b: <strong /> }} />}
        {confirm === "close" && (
          <>
            <p>
              <Trans
                i18nKey="loans.closeText"
                values={{ owed: formatINR(owedToday), effect: t(lent ? "loans.closeEffectLent" : "loans.closeEffectBorrowed") }}
                components={{ b: <strong /> }}
              />
            </p>
            <div className="field">
              <label id="c-date-label" htmlFor="c-date">
                {t("loans.closeDate")}
              </label>
              <DatePicker id="c-date" labelId="c-date-label" value={closeDate} onChange={setCloseDate} max={todayISO()} />
            </div>
          </>
        )}
      </ConfirmDialog>
    </div>
  );
}
