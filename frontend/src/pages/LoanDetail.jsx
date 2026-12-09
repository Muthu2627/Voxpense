import { useEffect, useRef, useState } from "react";
import { Trans, useTranslation } from "react-i18next";
import { Link, useNavigate, useParams } from "react-router-dom";
import { addRepayment, deleteLoan, deleteRepayment, getLoan, getMeta, getRepaymentSplit, updateRepayment } from "../api/index.js";
import Alert from "../components/Alert.jsx";
import ConfirmDialog from "../components/ConfirmDialog.jsx";
import DatePicker from "../components/DatePicker.jsx";
import Dropdown from "../components/Dropdown.jsx";
import PageLoader from "../components/PageLoader.jsx";
import Required from "../components/Required.jsx";
import useFlashMessage from "../hooks/useFlashMessage.js";
import { useSession } from "../session/SessionContext.jsx";
import { accountLabel, accountName } from "../utils/accounts.js";
import { formatDate, todayISO } from "../utils/date.js";
import { errorMessage } from "../utils/errors.js";
import { accountIcon } from "../utils/icons.js";
import { isLent, rateText } from "../utils/loans.js";
import { cleanAmount, formatINR } from "../utils/money.js";

// One loan (/accounts/loans/:id): where it stands today, its repayments, and a
// form to record a repayment. A repayment pays the interest due first, then the
// loan amount; the form shows that split before saving. Only the latest
// repayment can be changed or deleted.
export default function LoanDetail() {
  const { id } = useParams();
  const loanId = Number(id);
  const navigate = useNavigate();
  const { t } = useTranslation();
  const { can, shared } = useSession();
  const [flash, clearFlash] = useFlashMessage();

  const [meta, setMeta] = useState(null);
  const [loan, setLoan] = useState(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [missing, setMissing] = useState(false);

  const [amount, setAmount] = useState("");
  const [date, setDate] = useState(todayISO);
  const [accountId, setAccountId] = useState("");
  const [editingRep, setEditingRep] = useState(null); // the repayment being changed
  const [split, setSplit] = useState(null); // { interest, principal, left_after, total_due } for what is typed
  const [errors, setErrors] = useState({});
  const [failure, setFailure] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState("");
  const [confirm, setConfirm] = useState(null); // "loan" | a repayment

  const amountRef = useRef(null);

  useEffect(() => {
    let cancelled = false;
    Promise.all([getMeta(), getLoan(loanId).catch((error) => (error.status === 404 ? "missing" : Promise.reject(error)))])
      .then(([data, found]) => {
        if (cancelled) return;
        if (found === "missing") setMissing(true);
        else {
          setLoan(found);
          setAccountId(String(found.account_id));
        }
        setMeta(data);
      })
      .catch(() => !cancelled && setLoadFailed(true));
    return () => {
      cancelled = true;
    };
  }, [loanId]);

  // Show how the typed amount would be used, a moment after typing stops.
  const value = Number(amount);
  const hasInterest = Boolean(loan?.rate);
  useEffect(() => {
    setSplit(null);
    if (!loan || !hasInterest || !(value > 0)) return undefined;
    let cancelled = false;
    const timer = setTimeout(() => {
      getRepaymentSplit(loanId, value, date, editingRep?.id)
        .then((result) => !cancelled && setSplit(result))
        .catch(() => {}); // too much, or a bad date: saving says why
    }, 300);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [loan, loanId, hasInterest, value, date, editingRep]);

  if (loadFailed) return <Alert kind="error">{t("loans.loadFailed")}</Alert>;
  if (!meta) return <PageLoader />;
  if (missing) {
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
  const accountsById = new Map(meta.accounts.map((a) => [a.id, a]));
  const accountOptions = meta.accounts.map((a) => ({ value: String(a.id), label: accountLabel(a), ...accountIcon(a) }));
  const errorList = [errors.amount, errors.date, failure].filter(Boolean);

  function resetForm() {
    setAmount("");
    setDate(todayISO());
    setEditingRep(null);
    setErrors({});
  }

  function startEdit(rep) {
    setEditingRep(rep);
    setAmount(String(rep.amount));
    setDate(rep.date);
    setAccountId(String(rep.account_id));
    setErrors({});
    setFailure("");
    amountRef.current?.focus();
  }

  async function saveRepayment(event) {
    event.preventDefault();
    setFailure("");
    setMessage("");
    if (!(value > 0)) {
      setErrors({ amount: t("entry.needAmount") });
      amountRef.current?.focus();
      return;
    }
    setErrors({});
    const body = { amount: value, account_id: Number(accountId), date };
    setBusy("repay");
    try {
      const updated = editingRep ? await updateRepayment(loanId, editingRep.id, body) : await addRepayment(loanId, body);
      setLoan(updated);
      resetForm();
      setMessage(t(updated.closed ? "loans.repaidAll" : "loans.repaymentSaved", { amount: formatINR(value) }));
    } catch (error) {
      if (["more_than_outstanding", "not_enough_balance", "more_than_due"].includes(error.code)) {
        setErrors({ amount: errorMessage(error, "loans.repayFailed") });
        amountRef.current?.focus();
      } else if (error.field === "date") {
        setErrors({ date: errorMessage(error, "loans.repayFailed") });
      } else {
        setFailure(errorMessage(error, "loans.repayFailed"));
      }
    } finally {
      setBusy("");
    }
  }

  async function confirmed() {
    setBusy("delete");
    try {
      if (confirm === "loan") {
        await deleteLoan(loanId);
        navigate("/accounts/loans", { state: { message: t("loans.deleted", { person: loan.person }) } });
        return;
      }
      setLoan(await deleteRepayment(loanId, confirm.id));
      if (editingRep?.id === confirm.id) resetForm();
      setMessage(t("loans.repaymentDeleted", { amount: formatINR(confirm.amount) }));
      setConfirm(null);
    } catch (error) {
      setConfirm(null);
      setFailure(errorMessage(error, "loans.deleteFailed"));
    } finally {
      setBusy("");
    }
  }

  const facts = [
    [t("loans.amount"), formatINR(loan.amount)],
    [t("loans.repaidSoFar"), formatINR(loan.repaid)],
    hasInterest && [t("loans.interest"), rateText(loan)],
    hasInterest && [t("loans.interestSoFar"), formatINR(loan.interest_total)],
    [t("loans.date"), formatDate(loan.date)],
    [t("loans.dueDate"), loan.due_date ? formatDate(loan.due_date) : t("loans.noDueDate")],
    [t(lent ? "loans.paidFrom" : "loans.receivedIn"), accountName(accountsById.get(loan.account_id)) || "—"],
    loan.note && [t("entry.note"), loan.note],
    shared && loan.created_by && [t("loans.addedBy"), loan.created_by.name],
  ].filter(Boolean);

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
          {loan.person}
          <span className={lent ? "badge badge-income" : "badge badge-expense"}>{t(lent ? "loans.lent" : "loans.borrowed")}</span>
          {loan.closed && <span className="badge">{t("loans.settled")}</span>}
          {loan.overdue && <span className="badge badge-overdue">{t("loans.overdueDays", { count: loan.days_overdue })}</span>}
        </h2>

        <div className={hasInterest ? "totals" : "totals single"}>
          <div>
            <span>{t(lent ? "loans.toGetToday" : "loans.toGiveToday")}</span>
            <strong className={lent ? "pos" : "neg"}>{formatINR(loan.total_due)}</strong>
          </div>
          {hasInterest && (
            <>
              <div>
                <span>{t("loans.loanLeft")}</span>
                <strong>{formatINR(loan.principal_left)}</strong>
              </div>
              <div>
                <span>{t("loans.interestDue")}</span>
                <strong>{formatINR(loan.interest_due)}</strong>
              </div>
            </>
          )}
        </div>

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
            <button type="button" className="btn btn-danger" disabled={Boolean(busy)} onClick={() => setConfirm("loan")}>
              {t("common.delete")}
            </button>
          </div>
        )}
      </section>

      {can.write && (!loan.closed || editingRep) && (
        <form className="card form" noValidate onSubmit={saveRepayment} aria-labelledby="repay-title">
          <h2 id="repay-title">{t(editingRep ? "loans.editRepayment" : lent ? "loans.gotBack" : "loans.gaveBack")}</h2>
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
              {!editingRep && (
                <button type="button" className="link" onClick={() => setAmount(String(loan.total_due))}>
                  {t("loans.payAll", { amount: formatINR(loan.total_due) })}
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
                {t(lent ? "loans.receivedIn" : "loans.paidFrom")} <Required />
              </label>
              <Dropdown id="r-account" labelId="r-account-label" value={accountId} onChange={setAccountId} options={accountOptions} required />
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

          <div className={editingRep ? "btn-row" : "btn-row single"}>
            {editingRep && (
              <button type="button" className="btn btn-ghost" onClick={resetForm}>
                {t("common.cancel")}
              </button>
            )}
            <button type="submit" className="btn btn-primary" disabled={Boolean(busy)}>
              {busy === "repay" ? t("common.saving") : editingRep ? t("common.saveChanges") : t("loans.saveRepayment")}
            </button>
          </div>
        </form>
      )}

      <section className="section" aria-labelledby="reps-title">
        <h2 id="reps-title">{t("loans.repayments")}</h2>
        {loan.repayments.length === 0 ? (
          <p className="empty">{t("loans.noRepayments")}</p>
        ) : (
          <ul className="acc-list">
            {loan.repayments.map((rep) => {
              const details = [
                accountName(accountsById.get(rep.account_id)),
                rep.interest > 0 && t("loans.splitShort", { principal: formatINR(rep.principal), interest: formatINR(rep.interest) }),
                shared && rep.created_by && t("entries.addedBy", { name: rep.created_by.name }),
              ]
                .filter(Boolean)
                .join(" · ");
              return (
                <li key={rep.id} className="acc-row plain rep-row">
                  <span className="acc-text">
                    <span className="acc-name">{formatDate(rep.date)}</span>
                    <span className="acc-type">{details}</span>
                  </span>
                  <span className="acc-amount">{formatINR(rep.amount)}</span>
                  {rep.is_latest && can.edit(rep) && (
                    <span className="row-actions">
                      <button type="button" className="btn btn-small btn-ghost" disabled={Boolean(busy)} onClick={() => startEdit(rep)}>
                        {t("loans.change")}
                      </button>
                      <button type="button" className="btn btn-small btn-danger" disabled={Boolean(busy)} onClick={() => setConfirm(rep)}>
                        {t("common.delete")}
                      </button>
                    </span>
                  )}
                </li>
              );
            })}
          </ul>
        )}
        {loan.repayments.length > 1 && <p className="muted small">{t("loans.latestOnly")}</p>}
      </section>

      <Link to="/accounts/loans" className="btn btn-ghost">
        {t("loans.backToLoans")}
      </Link>

      <ConfirmDialog
        open={Boolean(confirm)}
        title={confirm === "loan" ? t("loans.deleteTitle") : t("loans.deleteRepaymentTitle")}
        busy={busy === "delete"}
        onConfirm={confirmed}
        onCancel={() => setConfirm(null)}
      >
        {confirm === "loan" ? (
          <Trans i18nKey="loans.deleteText" values={{ person: loan.person, amount: formatINR(loan.amount) }} components={{ b: <strong /> }} />
        ) : (
          confirm && <Trans i18nKey="loans.deleteRepaymentText" values={{ amount: formatINR(confirm.amount) }} components={{ b: <strong /> }} />
        )}
      </ConfirmDialog>
    </div>
  );
}
