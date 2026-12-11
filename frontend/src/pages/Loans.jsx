import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { getLoans } from "../api/index.js";
import ChevronRightIcon from "../assets/svgs/chevron-right.svg?react";
import LoanIcon from "../assets/svgs/loan.svg?react";
import PlusIcon from "../assets/svgs/plus.svg?react";
import Alert from "../components/Alert.jsx";
import PageLoader from "../components/PageLoader.jsx";
import useFlashMessage from "../hooks/useFlashMessage.js";
import { useSession } from "../session/SessionContext.jsx";
import { formatDate } from "../utils/date.js";
import { closedText, isLent, rateText } from "../utils/loans.js";
import { formatINR } from "../utils/money.js";

// One loan account: who, lent or borrowed, what is owed today (interest so far included), and when it is due.
export function LoanRow({ loan }) {
  const { t } = useTranslation();
  const lent = isLent(loan);
  const details = [
    loan.due_date ? t("loans.dueOn", { date: formatDate(loan.due_date) }) : t("loans.noDueDate"),
    rateText(loan),
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <li>
      <Link to={`/accounts/loans/${loan.id}`} className="acc-row">
        <span className="opt-ico big" style={{ "--ico": lent ? "#15803d" : "#be123c" }}>
          <LoanIcon />
        </span>
        <span className="acc-text">
          <span className="acc-name">
            {loan.name}
            <span className={lent ? "badge badge-income" : "badge badge-expense"}>{t(lent ? "loans.lent" : "loans.borrowed")}</span>
            {loan.overdue && <span className="badge badge-overdue">{t("loans.overdue")}</span>}
          </span>
          <span className="acc-type">{loan.closed ? t("loans.closedOn", { date: formatDate(loan.closed_on) }) : details}</span>
        </span>
        <span className={loan.closed ? "acc-amount muted" : lent ? "acc-amount" : "acc-amount owed"}>
          {loan.closed ? closedText(loan) : formatINR(loan.total_due)}
        </span>
        <span className="acc-arrow">
          <ChevronRightIcon />
        </span>
      </Link>
    </li>
  );
}

// Accounts › Loans: money lent to people and borrowed from them.
export default function Loans() {
  const { t } = useTranslation();
  const { can } = useSession();
  const [data, setData] = useState(null); // { totals, items }
  const [loadFailed, setLoadFailed] = useState(false);
  const [message, clearMessage] = useFlashMessage();

  useEffect(() => {
    let cancelled = false;
    getLoans()
      .then((result) => !cancelled && setData(result))
      .catch(() => !cancelled && setLoadFailed(true));
    return () => {
      cancelled = true;
    };
  }, []);

  if (loadFailed) return <Alert kind="error">{t("loans.loadFailed")}</Alert>;
  if (!data) return <PageLoader />;

  const open = data.items.filter((loan) => !loan.closed);
  const closed = data.items.filter((loan) => loan.closed);

  return (
    <div className="page">
      {message && (
        <Alert kind="success" onClose={clearMessage}>
          {message}
        </Alert>
      )}

      <div className="totals two">
        <div>
          <span>{t("loans.toGet")}</span>
          <strong className="pos">{formatINR(data.totals.lent)}</strong>
        </div>
        <div>
          <span>{t("loans.toGive")}</span>
          <strong className="neg">{formatINR(data.totals.borrowed)}</strong>
        </div>
      </div>

      {data.items.length === 0 && <p className="empty">{t("loans.none")}</p>}

      {open.length > 0 && (
        <ul className="acc-list">
          {open.map((loan) => (
            <LoanRow key={loan.id} loan={loan} />
          ))}
        </ul>
      )}

      {can.write ? (
        <Link to="/accounts/loans/new" className="btn btn-primary">
          <PlusIcon />
          {t("loans.add")}
        </Link>
      ) : (
        <p className="callout">{t("loans.viewOnly")}</p>
      )}

      {closed.length > 0 && (
        <section className="section" aria-labelledby="closed-title">
          <h2 id="closed-title">{t("loans.closedTitle")}</h2>
          <ul className="acc-list">
            {closed.map((loan) => (
              <LoanRow key={loan.id} loan={loan} />
            ))}
          </ul>
        </section>
      )}

      <p className="muted small">{t("loans.hint")}</p>
    </div>
  );
}
