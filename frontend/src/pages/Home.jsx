import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { getMeta, getSummary } from "../api/index.js";
import VoiceIcon from "../assets/svgs/voice.svg?react";
import Alert from "../components/Alert.jsx";
import EntryRow from "../components/EntryRow.jsx";
import MaybeLink from "../components/MaybeLink.jsx";
import PageLoader from "../components/PageLoader.jsx";
import SpendTable from "../components/SpendTable.jsx";
import { useSession } from "../session/SessionContext.jsx";
import { accountName, accountTypeName, isLoanAccount } from "../utils/accounts.js";
import { categoryName } from "../utils/categories.js";
import { formatRange } from "../utils/date.js";
import { CardDue } from "./Accounts.jsx";
import { useVoice } from "../voice/VoiceContext.jsx";
import { accountIcon, categoryIcon } from "../utils/icons.js";
import { formatINR } from "../utils/money.js";

const HOME_PERIODS = ["today", "week", "month"];
const DEFAULT_PERIOD = "month";
const RECENT_COUNT = 8;

// One account and its balance today; cards and loans show what is owed.
//   balance  { account_id, balance, is_owed } from the summary
function BalanceRow({ account, balance: { balance, is_owed: owed, due_date: dueDate, overdue } }) {
  const { t } = useTranslation();
  const { Icon, color } = accountIcon(account);
  const due = Math.max(0, -balance);
  return (
    <li>
      {/* the account's statement, for everyone */}
      <MaybeLink to={`/accounts/${account.id}`} className="acc-row">
        <span className="opt-ico big" style={{ "--ico": color }}>
          <Icon />
        </span>
        <span className="acc-text">
          <span className="acc-name">{accountName(account)}</span>
          <span className="acc-type">{accountTypeName(account.type)}</span>
          <CardDue owed={balance < 0} dueDate={dueDate} overdue={overdue} bill={account.bill} />
        </span>
        {owed ? (
          <span className={due > 0 ? "acc-amount owed" : "acc-amount"}>{t("accounts.due", { amount: formatINR(due) })}</span>
        ) : (
          <span className={balance < 0 ? "acc-amount owed" : "acc-amount"}>{formatINR(balance)}</span>
        )}
      </MaybeLink>
    </li>
  );
}

export default function Home() {
  const { t } = useTranslation();
  const { openVoice } = useVoice();
  const { can } = useSession();
  const location = useLocation();
  const [params, setParams] = useSearchParams();
  const period = HOME_PERIODS.includes(params.get("period")) ? params.get("period") : DEFAULT_PERIOD;

  const [meta, setMeta] = useState(null); // { accounts, categories }
  const [summary, setSummary] = useState(null); // GET /api/summary for the chosen period
  const [loading, setLoading] = useState(true); // true while the period's summary loads
  const [loadFailed, setLoadFailed] = useState(false);

  // names, icons and types of accounts and categories: loaded once
  useEffect(() => {
    let cancelled = false;
    getMeta()
      .then((data) => !cancelled && setMeta(data))
      .catch(() => !cancelled && setLoadFailed(true));
    return () => {
      cancelled = true;
    };
  }, []);

  // One call per period. It also brings balances (today) and the newest
  // entries; those stay on screen from the previous call while it loads.
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    getSummary(period)
      .then((data) => {
        if (cancelled) return;
        setSummary(data);
        setLoading(false);
      })
      .catch(() => !cancelled && setLoadFailed(true));
    return () => {
      cancelled = true;
    };
  }, [period]);

  const accountsById = useMemo(() => new Map((meta?.accounts ?? []).map((a) => [a.id, a])), [meta]);
  const categoriesById = useMemo(() => new Map((meta?.categories ?? []).map((c) => [c.id, c])), [meta]);

  function changePeriod(next) {
    setParams(next === DEFAULT_PERIOD ? {} : { period: next }, { replace: true });
  }

  if (loadFailed) {
    return <Alert kind="error">{t("home.loadFailed")}</Alert>;
  }
  if (!meta || !summary) {
    return <PageLoader />;
  }

  const periodName = t(`periods.${period}`);
  const { range, income, expense, left, balances, recent, loans } = summary;

  // rows for the two tables; `share` is the server's percent of `expense`
  const categoryRows = summary.by_category.map(({ id, amount, share }) => {
    const category = categoriesById.get(id);
    return {
      key: id,
      name: category ? categoryName(category) : t("entries.unknownCategory"),
      amount,
      share,
      ...categoryIcon(category ?? {}),
    };
  });
  const accountRows = summary.by_account.map(({ id, amount, share }) => {
    const account = accountsById.get(id);
    return { key: id, name: account ? accountName(account) : "—", amount, share, ...accountIcon(account ?? {}) };
  });

  return (
    <div className="home">
      <button type="button" className="say-cta" onClick={openVoice}>
        <span className="mic">
          <VoiceIcon />
        </span>
        <span>
          <strong>
            {t("home.sayCta")} <span className="ai-badge">{t("nav.aiBadge")}</span>
          </strong>
          <em>{t("home.sayExample")}</em>
        </span>
      </button>

      {/* Everything that depends on the period sits in this one panel, under
          its switch, so it is clear what Today / This week / This month change. */}
      <section className="period-panel" aria-labelledby="period-title">
        <div className="period-head">
          <h2 id="period-title">
            {periodName}
            {!loading && range.from && <small>{formatRange(range.from, range.to)}</small>}
          </h2>
          <div className="seg" role="group" aria-label={t("entries.period")}>
            {HOME_PERIODS.map((value) => (
              <button key={value} type="button" aria-pressed={period === value} onClick={() => changePeriod(value)}>
                {t(`periods.${value}`)}
              </button>
            ))}
          </div>
        </div>

        {loading ? (
          <PageLoader />
        ) : (
          <>
            {/* row 1: spent, income and what is left */}
            <div className="totals home-totals">
              <div>
                <span>{t("home.spent")}</span>
                <strong className="neg">{formatINR(expense)}</strong>
              </div>
              <div>
                <span>{t("entries.income")}</span>
                <strong className="pos">{formatINR(income)}</strong>
              </div>
              <div>
                <span>{t("entries.left")}</span>
                <strong className={left < 0 ? "neg" : undefined}>
                  {left < 0 ? "−" : ""}
                  {formatINR(Math.abs(left))}
                </strong>
              </div>
            </div>

            {/* row 2: spending by category and by account, side by side on wide screens */}
            <div className="period-grid">
              <SpendTable id="by-category" title={t("home.byCategory")} nameHeading={t("entries.category")} rows={categoryRows} total={expense} />
              <SpendTable id="by-account" title={t("home.byAccount")} nameHeading={t("entries.account")} rows={accountRows} total={expense} />
            </div>
          </>
        )}
      </section>

      {/* Not tied to the period: balances are as of today, entries are the newest. */}
      <div className="home-lower">
        <section className="section" aria-labelledby="bal-title">
          <div className="section-head">
            <h2 id="bal-title">
              {t("home.balances")} <small>{t("home.asOfToday")}</small>
            </h2>
            <Link to="/accounts" className="link">
              {can.manage ? t("home.manage") : t("home.seeAll")}
            </Link>
          </div>
          {balances.length === 0 && <p className="empty">{t("accounts.none")}</p>}
          <ul className="acc-list">
            {balances.map((balance) => {
              const account = accountsById.get(balance.account_id);
              // loans are summed up in the line below; closed accounts are history
              if (!account || isLoanAccount(account) || account.closed) return null;
              return <BalanceRow key={balance.account_id} account={account} balance={balance} />;
            })}
          </ul>
          {/* loans with people: only once there is one */}
          {loans?.open_count > 0 && (
            <Link to="/accounts/loans" className="loans-line">
              <span>
                {t("home.loans")}
                {loans.overdue_count > 0 && (
                  <span className="badge badge-overdue">{t("accounts.overdueCount", { count: loans.overdue_count })}</span>
                )}
              </span>
              <span>
                {t("home.toGet")} <strong className="pos">{formatINR(loans.lent)}</strong>
              </span>
              <span>
                {t("home.toGive")} <strong className="neg">{formatINR(loans.borrowed)}</strong>
              </span>
            </Link>
          )}
          {balances.length > 0 && (
            <p className="net-worth" title={t("statement.netWorthHint")}>
              <span>{t("statement.netWorth")}</span>
              <strong>{formatINR(balances.reduce((sum, b) => sum + b.balance, 0))}</strong>
            </p>
          )}
        </section>

        <section className="section" aria-labelledby="recent-title">
          <div className="section-head">
            <h2 id="recent-title">
              {t("home.recent")} <small>{t("home.latest", { count: RECENT_COUNT })}</small>
            </h2>
            <Link to="/entries" className="link">
              {t("home.seeAll")}
            </Link>
          </div>
          {recent.length === 0 ? (
            <p className="empty">{t("home.noEntries")}</p>
          ) : (
            <ul className="tx-list">
              {recent.map((entry) => (
                <EntryRow
                  key={entry.id}
                  entry={entry}
                  category={categoriesById.get(entry.category_id)}
                  account={accountsById.get(entry.account_id)}
                  back={location.pathname + location.search}
                  showDate
                />
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}
