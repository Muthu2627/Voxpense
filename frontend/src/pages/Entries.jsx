import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { getMeta, getTransactions, getTransfers } from "../api/index.js";
import CalendarIcon from "../assets/svgs/calendar.svg?react";
import Alert from "../components/Alert.jsx";
import Dropdown from "../components/Dropdown.jsx";
import EntryRow from "../components/EntryRow.jsx";
import PageLoader from "../components/PageLoader.jsx";
import RangeCalendar from "../components/RangeCalendar.jsx";
import TransferRow from "../components/TransferRow.jsx";
import useClickOutside from "../hooks/useClickOutside.js";
import useFlashMessage from "../hooks/useFlashMessage.js";
import { accountLabel } from "../utils/accounts.js";
import { categoryName } from "../utils/categories.js";
import { addDays, formatDayHeading, formatRange, PERIODS, periodRange, todayISO } from "../utils/date.js";
import { accountIcon, categoryIcon } from "../utils/icons.js";
import { formatINR } from "../utils/money.js";

// The type switch; names are in the i18n files under types.<key>.
const TYPES = [
  { value: "", key: "all" },
  { value: "EXPENSE", key: "expense" },
  { value: "INCOME", key: "income" },
  // money moved between accounts: its own list, with no totals (it is not spent or earned)
  { value: "TRANSFER", key: "transfers" },
];

const DEFAULT_PERIOD = "month";


// The list shows at most this many transactions; the totals still cover all of them.
const PAGE_SIZE = 500;

const sum = (rows, type) => rows.filter((t) => t.type === type).reduce((total, t) => total + t.amount, 0);

// Entries grouped by day, keeping the newest-first order: [[date, entries], ...]
function groupByDay(rows) {
  const days = new Map();
  rows.forEach((t) => days.set(t.date, [...(days.get(t.date) ?? []), t]));
  return [...days];
}


// Income / spent / left. With the Expense or Income switch on, only that total.
function Totals({ type, income, spent }) {
  const { t } = useTranslation();
  if (type === "EXPENSE") {
    return (
      <div className="totals single">
        <div>
          <span>{t("entries.totalSpent")}</span>
          <strong className="neg">{formatINR(spent)}</strong>
        </div>
      </div>
    );
  }
  if (type === "INCOME") {
    return (
      <div className="totals single">
        <div>
          <span>{t("entries.totalIncome")}</span>
          <strong className="pos">{formatINR(income)}</strong>
        </div>
      </div>
    );
  }
  const left = income - spent;
  return (
    <div className="totals">
      <div>
        <span>{t("entries.income")}</span>
        <strong className="pos">{formatINR(income)}</strong>
      </div>
      <div>
        <span>{t("entries.spent")}</span>
        <strong className="neg">{formatINR(spent)}</strong>
      </div>
      <div>
        <span>{t("entries.left")}</span>
        <strong className={left < 0 ? "neg" : undefined}>
          {left < 0 ? "−" : ""}
          {formatINR(Math.abs(left))}
        </strong>
      </div>
    </div>
  );
}

export default function Entries() {
  const [meta, setMeta] = useState(null); // { accounts, categories }
  const [result, setResult] = useState(null); // { range, totals, count, items } for the current filters
  const [loading, setLoading] = useState(true); // true while entries are being fetched
  const [loadFailed, setLoadFailed] = useState(false);
  const [message, clearMessage] = useFlashMessage(); // "Saved" / "Deleted" from the edit form
  const location = useLocation();
  const { t } = useTranslation();

  // The filters live in the address (?period=…&account=…), so they are kept
  // when the user opens an entry and comes back, or reloads the page.
  const [params, setParams] = useSearchParams();
  const period = params.get("period") ?? DEFAULT_PERIOD;
  const accountId = params.get("account") ?? "";
  const categoryId = params.get("category") ?? "";
  const type = params.get("type") ?? "";
  const transfers = type === "TRANSFER";
  const customFrom = params.get("from") ?? addDays(todayISO(), -6);
  const customTo = params.get("to") ?? todayISO();

  // "Custom dates" has no field of its own: choosing it opens a range calendar
  // under the Period field, and the field then shows the chosen dates.
  const [rangeOpen, setRangeOpen] = useState(false);
  const periodWrapRef = useRef(null);
  const periodRef = useRef(null);
  const closeRange = useCallback(() => setRangeOpen(false), []);
  useClickOutside(periodWrapRef, rangeOpen, closeRange);

  function setFilters(changes) {
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        Object.entries(changes).forEach(([key, value]) => (value ? next.set(key, value) : next.delete(key)));
        if (next.get("period") === DEFAULT_PERIOD) next.delete("period");
        if (next.get("period") !== "custom") {
          next.delete("from");
          next.delete("to");
        }
        return next;
      },
      { replace: true }
    );
  }

  const { from, to } = periodRange(period, { from: customFrom, to: customTo });

  useEffect(() => {
    let cancelled = false;
    getMeta()
      .then((data) => !cancelled && setMeta(data))
      .catch(() => !cancelled && setLoadFailed(true));
    return () => {
      cancelled = true;
    };
  }, []);

  // fetch again whenever a filter changes
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    const serverPeriod = period === "prevMonth" ? "lastMonth" : period;
    const dates = { from: period === "custom" ? from : undefined, to: period === "custom" ? to : undefined };
    const call = transfers
      ? getTransfers({ period: serverPeriod, ...dates, account_id: accountId || undefined }).then((data) => ({
          ...data,
          totals: { income: 0, expense: 0 },
          transfers: true,
        }))
      : getTransactions({
      // the server calls "Previous month" lastMonth
      period: period === "prevMonth" ? "lastMonth" : period,
      from: period === "custom" ? from : undefined,
      to: period === "custom" ? to : undefined,
      type: type || undefined,
      account_id: accountId || undefined,
      category_id: categoryId || undefined,
      limit: PAGE_SIZE,
    });
    call
      .then((data) => {
        if (cancelled) return;
        setResult(data);
        setLoading(false);
      })
      .catch(() => !cancelled && setLoadFailed(true));
    return () => {
      cancelled = true;
    };
  }, [period, from, to, type, transfers, accountId, categoryId]);

  const accountsById = useMemo(() => new Map((meta?.accounts ?? []).map((a) => [a.id, a])), [meta]);
  const categoriesById = useMemo(() => new Map((meta?.categories ?? []).map((c) => [c.id, c])), [meta]);

  const accountOptions = [
    { value: "", label: t("entries.allAccounts") },
    ...(meta?.accounts ?? []).map((a) => ({ value: String(a.id), label: accountLabel(a), ...accountIcon(a) })),
  ];

  // Only the categories of the chosen type; with "All", expense and income
  // categories are listed under their own headings.
  const categoryOptions = [
    { value: "", label: t("entries.allCategories") },
    ...(meta?.categories ?? [])
      .filter((c) => !type || c.kind === type) // the server sends them sorted, expense first
      .map((c) => ({
        value: String(c.id),
        label: categoryName(c),
        group: t(c.kind === "EXPENSE" ? "types.expense" : "types.income"),
        ...categoryIcon(c),
      })),
  ];

  // "Custom dates" only opens the calendar: the list keeps its current period
  // until a range is picked. Closing the calendar without picking changes nothing.
  function changePeriod(next) {
    if (next === "custom") {
      setRangeOpen(true);
      return;
    }
    setRangeOpen(false);
    setFilters({ period: next });
  }

  function applyRange(range) {
    setFilters({ period: "custom", ...range });
    setRangeOpen(false);
    periodRef.current?.focus();
  }

  const periodOptions = PERIODS.map((value) =>
    value === "custom"
      ? {
          value,
          label: t("periods.custom"),
          Icon: CalendarIcon,
          // the chosen dates, shown in the field only while custom dates are in use
          selectedLabel: period === "custom" ? formatRange(from, to) : undefined,
        }
      : { value, label: t(`periods.${value}`) }
  );

  function changeType(next) {
    // a chosen category of the other type would match nothing, so drop it
    const chosen = categoriesById.get(Number(categoryId));
    const dropCategory = next && chosen && chosen.kind !== next; // transfers have no category either
    setFilters({ type: next, ...(dropCategory ? { category: "" } : {}) });
  }

  if (loadFailed) {
    return <Alert kind="error">{t("entries.loadFailed")}</Alert>;
  }
  if (!meta || !result) {
    return <PageLoader />;
  }

  // range and totals come from the server and cover every match, not just this page
  const { range, totals, count, items: entries } = result;
  const days = groupByDay(entries);
  const filtered = period !== DEFAULT_PERIOD || Boolean(accountId || categoryId || type);
  const periodName = t(`periods.${period}`);
  const back = location.pathname + location.search;

  return (
    <div className="entries">
      {message && (
        <Alert kind="success" onClose={clearMessage}>
          {message}
        </Alert>
      )}

      <div className="filter-bar">
        <div className="field">
          <label id="e-period-label" htmlFor="e-period">
            {t("entries.period")}
          </label>
          <div
            className="dropdown"
            ref={periodWrapRef}
            // opening the period list closes the calendar, so only one is shown
            onPointerDownCapture={(e) => {
              if (rangeOpen && e.target.closest(".dropdown-btn")) setRangeOpen(false);
            }}
            onKeyDown={(e) => {
              if (rangeOpen && e.key === "Escape") {
                setRangeOpen(false);
                periodRef.current?.focus();
              }
            }}
          >
            <Dropdown
              id="e-period"
              labelId="e-period-label"
              ref={periodRef}
              value={period}
              onChange={changePeriod}
              options={periodOptions}
            />
            {rangeOpen && (
              <RangeCalendar
                // the current custom range is shaded; coming from another period, nothing is
                from={period === "custom" ? from : null}
                to={period === "custom" ? to : null}
                max={todayISO()}
                onApply={applyRange}
              />
            )}
          </div>
        </div>

        <div className="field">
          <label id="e-account-label" htmlFor="e-account">
            {t("entries.account")}
          </label>
          <Dropdown
            id="e-account"
            labelId="e-account-label"
            value={accountId}
            onChange={(next) => setFilters({ account: next })}
            options={accountOptions}
          />
        </div>

        <div className="field">
          <label id="e-category-label" htmlFor="e-category">
            {t("entries.category")}
          </label>
          <Dropdown
            id="e-category"
            labelId="e-category-label"
            value={categoryId}
            onChange={(next) => setFilters({ category: next })}
            options={categoryOptions}
            disabled={transfers}
          />
        </div>

        {filtered && (
          <button type="button" className="clear-filters" onClick={() => setParams({}, { replace: true })}>
            {t("entries.clearFilters")}
          </button>
        )}
      </div>

      <div className="seg" role="group" aria-label={t("types.entryType")}>
        {TYPES.map(({ value, key }) => (
          <button key={key} type="button" aria-pressed={type === value} onClick={() => changeType(value)}>
            {t(`types.${key}`)}
          </button>
        ))}
      </div>

      {loading ? (
        <PageLoader />
      ) : (
        <>
          <p className="range-line">{range.from ? `${periodName} · ${formatRange(range.from, range.to)}` : t("entries.allEntries")}</p>

          {/* the list on screen may still be the other kind for a moment after the switch */}
          {result.transfers ? (
            <p className="muted small">{t("transfer.hint")}</p>
          ) : (
            <Totals type={type} income={totals.income} spent={totals.expense} />
          )}

          {days.length === 0 ? (
            <p className="empty">
              {t(result.transfers ? "transfer.none" : filtered ? "entries.noneForFilters" : "entries.noneInPeriod")}
            </p>
          ) : (
            <>
              <div className="entries-days">
                {days.map(([date, rows]) => {
                  const daySpent = sum(rows, "EXPENSE");
                  return (
                    <section key={date} className="day" aria-label={formatDayHeading(date)}>
                      <h2 className="day-head">
                        {formatDayHeading(date)}
                        {daySpent > 0 && <span>{t("entries.daySpent", { amount: formatINR(daySpent) })}</span>}
                      </h2>
                      <ul className="tx-list">
                        {rows.map((entry) =>
                          result.transfers ? (
                            <TransferRow
                              key={entry.id}
                              transfer={entry}
                              from={accountsById.get(entry.from_account_id)}
                              to={accountsById.get(entry.to_account_id)}
                              back={back}
                            />
                          ) : (
                          <EntryRow
                            key={entry.id}
                            entry={entry}
                            category={categoriesById.get(entry.category_id)}
                            account={accountsById.get(entry.account_id)}
                            back={back}
                          />
                          )
                        )}
                      </ul>
                    </section>
                  );
                })}
              </div>
              {count > entries.length && (
                <p className="muted small">{t("entries.showingNewest", { shown: entries.length, count })}</p>
              )}
            </>
          )}
        </>
      )}
    </div>
  );
}
