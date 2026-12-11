import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { getAccounts, getLoans } from "../api/index.js";
import ChevronRightIcon from "../assets/svgs/chevron-right.svg?react";
import LoanIcon from "../assets/svgs/loan.svg?react";
import PlusIcon from "../assets/svgs/plus.svg?react";
import TransferIcon from "../assets/svgs/transfer.svg?react";
import Alert from "../components/Alert.jsx";
import MaybeLink from "../components/MaybeLink.jsx";
import PageLoader from "../components/PageLoader.jsx";
import { LoanRow } from "./Loans.jsx";
import useFlashMessage from "../hooks/useFlashMessage.js";
import { useSession } from "../session/SessionContext.jsx";
import { ACCOUNT_TYPES, accountName, accountTypeName, isLoanAccount } from "../utils/accounts.js";
import { formatDate } from "../utils/date.js";
import { accountIcon } from "../utils/icons.js";
import { formatINR } from "../utils/money.js";

// Account types that are listed but not available yet (bank loans, investments).
const COMING_SOON = ACCOUNT_TYPES.filter((t) => t.comingSoon);

// Under a credit card that owes money: when it is to be paid, or that the date has passed,
// and (a card with a bill day) the current bill: amount, minimum and what is still unpaid.
export function CardDue({ owed, dueDate, overdue, bill }) {
  const { t } = useTranslation();
  if (!dueDate || !owed) return null;
  const billLeft = bill && bill.unpaid > 0;
  return (
    <>
      <span className="acc-type">
        {t(overdue ? "accounts.wasDueOn" : "accounts.dueOn", { date: formatDate(dueDate) })}
        {overdue && <span className="badge badge-overdue">{t("accounts.overdue")}</span>}
      </span>
      {billLeft && (
        <span className="acc-type">
          {t(bill.paid > 0 ? "accounts.billLinePaid" : "accounts.billLine", {
            amount: formatINR(bill.amount),
            min: formatINR(bill.min_due),
            left: formatINR(bill.unpaid),
          })}
        </span>
      )}
    </>
  );
}

// Credit cards show what is owed ("₹6,400 due"); other accounts show the balance.
function Balance({ account }) {
  const { t } = useTranslation();
  if (account.is_owed) {
    const due = Math.max(0, -account.balance);
    return <span className={due > 0 ? "acc-amount owed" : "acc-amount"}>{t("accounts.due", { amount: formatINR(due) })}</span>;
  }
  return <span className={account.balance < 0 ? "acc-amount owed" : "acc-amount"}>{formatINR(account.balance)}</span>;
}

export default function Accounts() {
  const [accounts, setAccounts] = useState(null); // null while loading
  const [loans, setLoans] = useState(null); // { lent, borrowed, overdue_count, open_count }
  const [loanItems, setLoanItems] = useState([]); // every loan account, open first
  const [loadFailed, setLoadFailed] = useState(false);
  const { t } = useTranslation();
  const { can } = useSession();

  // "Saved" / "Deleted" message handed over by the account form
  const [message, clearMessage] = useFlashMessage();

  useEffect(() => {
    let cancelled = false;
    getAccounts()
      .then((data) => !cancelled && setAccounts(data))
      .catch(() => !cancelled && setLoadFailed(true));
    getLoans()
      .then((data) => {
        if (cancelled) return;
        setLoans(data.totals);
        setLoanItems(data.items);
      })
      .catch(() => {}); // the Loans row then just shows no figures
    return () => {
      cancelled = true;
    };
  }, []);

  if (loadFailed) {
    return <Alert kind="error">{t("accounts.loadFailed")}</Alert>;
  }

  if (!accounts) {
    return <PageLoader />;
  }

  // Loans are accounts too: they count in the net worth and are listed under Loans.
  const netWorth = accounts.reduce((sum, a) => sum + a.balance, 0);
  const listed = accounts.filter((a) => !isLoanAccount(a) && !a.closed);

  return (
    <div className="page">
      {message && (
        <Alert kind="success" onClose={clearMessage}>
          {message}
        </Alert>
      )}

      {accounts.length > 0 && (
        <div className="totals single net-worth-card" title={t("statement.netWorthHint")}>
          <div>
            <span>{t("statement.netWorth")}</span>
            <strong className={netWorth < 0 ? "neg" : undefined}>{formatINR(netWorth)}</strong>
          </div>
        </div>
      )}

      {listed.length === 0 && <p className="muted">{t("accounts.none")}</p>}

      {listed.length > 0 && (
        <ul className="acc-list">
          {listed.map((account) => {
            const { Icon, color } = accountIcon(account);
            return (
              <li key={account.id}>
                <MaybeLink to={`/accounts/${account.id}`} className="acc-row">
                  <span className="opt-ico big" style={{ "--ico": color }}>
                    <Icon />
                  </span>
                  <span className="acc-text">
                    <span className="acc-name">
                      {accountName(account)}
                      {account.is_default && <span className="badge badge-accent">{t("accounts.default")}</span>}
                    </span>
                    <span className="acc-type">{accountTypeName(account.type)}</span>
                    <CardDue owed={account.balance < 0} dueDate={account.due_date} overdue={account.overdue} bill={account.bill} />
                  </span>
                  <Balance account={account} />
                  <span className="acc-arrow">
                    <ChevronRightIcon />
                  </span>
                </MaybeLink>
              </li>
            );
          })}
        </ul>
      )}

      {loanItems.length > 0 && (
        <section className="section" aria-labelledby="loan-accounts-title">
          <h2 id="loan-accounts-title">{t("accounts.loanAccounts")}</h2>
          <ul className="acc-list">
            {loanItems.map((loan) => (
              <LoanRow key={loan.id} loan={loan} />
            ))}
          </ul>
        </section>
      )}

      {can.manage ? (
        <Link to="/accounts/new" className="btn btn-primary">
          <PlusIcon />
          {t("accounts.addAccount")}
        </Link>
      ) : (
        <p className="callout">{t("accounts.ownersOnly")}</p>
      )}

      <section className="section" aria-labelledby="more-title">
        <h2 id="more-title">{t("accounts.moreTitle")}</h2>
        <ul className="acc-list">
          {can.write && listed.length > 1 && (
            <li>
              <Link to="/accounts/transfer" className="acc-row">
                <span className="opt-ico big" style={{ "--ico": "#475569" }}>
                  <TransferIcon />
                </span>
                <span className="acc-text">
                  <span className="acc-name">{t("accounts.moveMoney")}</span>
                  <span className="acc-type">{t("accounts.moveMoneyHint")}</span>
                </span>
                <span className="acc-arrow">
                  <ChevronRightIcon />
                </span>
              </Link>
            </li>
          )}
          <li>
            <Link to="/accounts/loans" className="acc-row">
              <span className="opt-ico big" style={{ "--ico": "#be123c" }}>
                <LoanIcon />
              </span>
              <span className="acc-text">
                <span className="acc-name">
                  {t("accounts.loans")}
                  {loans?.overdue_count > 0 && (
                    <span className="badge badge-overdue">{t("accounts.overdueCount", { count: loans.overdue_count })}</span>
                  )}
                </span>
                <span className="acc-type">
                  {loans?.open_count
                    ? t("accounts.loansLine", { lent: formatINR(loans.lent), borrowed: formatINR(loans.borrowed) })
                    : t("accounts.loansHint")}
                </span>
              </span>
              <span className="acc-arrow">
                <ChevronRightIcon />
              </span>
            </Link>
          </li>
        </ul>
      </section>

      <section className="section" aria-labelledby="soon-title">
        <h2 id="soon-title">{t("accounts.moreTypes")}</h2>
        <ul className="acc-list">
          {COMING_SOON.map((type) => {
            const { Icon, color } = accountIcon({ type: type.value });
            return (
              <li key={type.value} className="acc-row soon">
                <span className="opt-ico big" style={{ "--ico": color }}>
                  <Icon />
                </span>
                <span className="acc-text">
                  <span className="acc-name">{accountTypeName(type.value)}</span>
                </span>
                <span className="badge">{t("common.comingSoon")}</span>
              </li>
            );
          })}
        </ul>
      </section>
    </div>
  );
}
