import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { getAccounts, getMeta, getSummary, getTransactions } from "../api/index.js";
import MicIcon from "../assets/svgs/mic.svg?react";
import Alert from "../components/Alert.jsx";
import EntryRow from "../components/EntryRow.jsx";
import PageLoader from "../components/PageLoader.jsx";
import SpendTable from "../components/SpendTable.jsx";
import { accountTypeName, isOwedType } from "../utils/accounts.js";
import { categoryName } from "../utils/categories.js";
import { formatRange } from "../utils/date.js";
import { accountIcon, categoryIcon } from "../utils/icons.js";
import { formatINR } from "../utils/money.js";

const HOME_PERIODS = ["today", "week", "month"];
const DEFAULT_PERIOD = "month";
const RECENT_COUNT = 8;

// One account and its balance today; credit cards show what is owed.
function BalanceRow({ account }) {
  const { t } = useTranslation();
  const { Icon, color } = accountIcon(account);
  const owed = isOwedType(account.type);
  const due = Math.max(0, -account.balance);
  return (
    <li>
      <Link to={`/accounts/${account.id}/edit`} className="acc-row">
        <span className="opt-ico big" style={{ "--ico": color }}>
          <Icon />
        </span>
        <span className="acc-text">
          <span className="acc-name">{account.name}</span>
          <span className="acc-type">{accountTypeName(account.type)}</span>
        </span>
        {owed ? (
          <span className={due > 0 ? "acc-amount owed" : "acc-amount"}>{t("accounts.due", { amount: formatINR(due) })}</span>
        ) : (
          <span className={account.balance < 0 ? "acc-amount owed" : "acc-amount"}>{formatINR(account.balance)}</span>
        )}
      </Link>
    </li>
  );
}

export default function Home() {
  const { t } = useTranslation();
  const location = useLocation();
  const [params, setParams] = useSearchParams();
  const period = HOME_PERIODS.includes(params.get("period")) ? params.get("period") : DEFAULT_PERIOD;

  const [meta, setMeta] = useState(null); // { accounts, categories }
  const [accounts, setAccounts] = useState(null); // with today's balances
  const [recent, setRecent] = useState(null); // newest entries, whatever the period
  const [summary, setSummary] = useState(null); // totals for the chosen period
  const [loading, setLoading] = useState(true); // true while the period's totals load
  const [loadFailed, setLoadFailed] = useState(false);

  // things that don't depend on the period: loaded once
  useEffect(() => {
    let cancelled = false;
    Promise.all([getMeta(), getAccounts(), getTransactions({ limit: RECENT_COUNT })])
      .then(([metaData, accountData, recentData]) => {
        if (cancelled) return;
        setMeta(metaData);
        setAccounts(accountData);
        setRecent(recentData);
      })
      .catch(() => !cancelled && setLoadFailed(true));
    return () => {
      cancelled = true;
    };
  }, []);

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
  if (!meta || !accounts || !recent || !summary) {
    return <PageLoader />;
  }

  const periodName = t(`periods.${period}`);
  const left = summary.income - summary.spent;

  const categoryRows = summary.by_category.map(({ category_id, amount }) => {
    const category = categoriesById.get(category_id);
    return {
      key: category_id,
      name: category ? categoryName(category) : t("entries.unknownCategory"),
      amount,
      ...categoryIcon(category ?? { name: "" }),
    };
  });
  const accountRows = summary.by_account.map(({ account_id, amount }) => {
    const account = accountsById.get(account_id);
    return { key: account_id, name: account?.name ?? "—", amount, ...accountIcon(account ?? {}) };
  });

  return (
    <div className="home">
      <Link to="/speak" className="say-cta">
        <span className="mic">
          <MicIcon />
        </span>
        <span>
          <strong>{t("home.sayCta")}</strong>
          <em>{t("home.sayExample")}</em>
        </span>
      </Link>

      {/* Everything that depends on the period sits in this one panel, under
          its switch, so it is clear what Today / This week / This month change. */}
      <section className="period-panel" aria-labelledby="period-title">
        <div className="period-head">
          <h2 id="period-title">
            {periodName}
            {summary && !loading && <small>{formatRange(summary.from, summary.to)}</small>}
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
                <strong className="neg">{formatINR(summary.spent)}</strong>
              </div>
              <div>
                <span>{t("entries.income")}</span>
                <strong className="pos">{formatINR(summary.income)}</strong>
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
              <SpendTable id="by-category" title={t("home.byCategory")} nameHeading={t("entries.category")} rows={categoryRows} />
              <SpendTable id="by-account" title={t("home.byAccount")} nameHeading={t("entries.account")} rows={accountRows} />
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
              {t("home.manage")}
            </Link>
          </div>
          <ul className="acc-list">
            {accounts.map((account) => (
              <BalanceRow key={account.id} account={account} />
            ))}
          </ul>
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
