import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, Navigate, useParams } from "react-router-dom";
import { getMeta } from "../api/index.js";
import Alert from "../components/Alert.jsx";
import PageLoader from "../components/PageLoader.jsx";
import Statement from "../components/Statement.jsx";
import { useSession } from "../session/SessionContext.jsx";
import { accountLabel, isLoanAccount } from "../utils/accounts.js";
import { accountIcon } from "../utils/icons.js";
import { formatINR } from "../utils/money.js";

// /accounts/:id — one account's balance and statement. A loan opens its own page,
// which has the same statement plus the loan's figures and payments.
export default function AccountStatement() {
  const { id } = useParams();
  const accountId = Number(id);
  const { t } = useTranslation();
  const { can } = useSession();
  const [meta, setMeta] = useState(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getMeta()
      .then((data) => !cancelled && setMeta(data))
      .catch(() => !cancelled && setFailed(true));
    return () => {
      cancelled = true;
    };
  }, []);

  const accountsById = useMemo(() => new Map((meta?.accounts ?? []).map((a) => [a.id, a])), [meta]);
  const categoriesById = useMemo(() => new Map((meta?.categories ?? []).map((c) => [c.id, c])), [meta]);

  if (failed) return <Alert kind="error">{t("statement.loadFailed")}</Alert>;
  if (!meta) return <PageLoader />;
  const account = accountsById.get(accountId);
  if (!account) return <Alert kind="error">{t("accountForm.missing")}</Alert>;
  if (isLoanAccount(account)) return <Navigate to={`/accounts/loans/${account.id}`} replace />;

  const { Icon, color } = accountIcon(account);
  const owed = account.is_owed;
  return (
    <div className="page">
      <section className="card st-head">
        <span className="opt-ico big" style={{ "--ico": color }}>
          <Icon />
        </span>
        <span className="acc-text">
          <span className="acc-name">{accountLabel(account)}</span>
          <span className="acc-type">{t("home.asOfToday")}</span>
        </span>
        <strong className={account.balance < 0 ? "acc-amount owed" : "acc-amount"}>
          {owed ? t("accounts.due", { amount: formatINR(Math.max(0, -account.balance)) }) : formatINR(account.balance)}
        </strong>
      </section>

      {can.manage && (
        <Link to={`/accounts/${account.id}/edit`} className="btn btn-ghost">
          {t("statement.editAccount")}
        </Link>
      )}

      <Statement accountId={account.id} accountsById={accountsById} categoriesById={categoriesById} initialPeriod="month" />
    </div>
  );
}
