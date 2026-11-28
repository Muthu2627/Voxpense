import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { getMeta, getTransactions } from "../api/index.js";
import CalendarIcon from "../assets/svgs/calendar.svg?react";
import ChevronRightIcon from "../assets/svgs/chevron-right.svg?react";
import Alert from "../components/Alert.jsx";
import Dropdown from "../components/Dropdown.jsx";
import PageLoader from "../components/PageLoader.jsx";
import RangeCalendar from "../components/RangeCalendar.jsx";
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
];

const DEFAULT_PERIOD = "month";


const sum = (rows, type) => rows.filter((t) => t.type === type).reduce((total, t) => total + t.amount, 0);

// Entries grouped by day, keeping the newest-first order: [[date, entries], ...]
function groupByDay(rows) {
  const days = new Map();
  rows.forEach((t) => days.set(t.date, [...(days.get(t.date) ?? []), t]));
  return [...days];
}

// One entry. Opens the edit form, which comes back to this list with the same filters.
function EntryRow({ entry, category, account, back }) {
  const { t } = useTranslation();
  const { Icon, color } = categoryIcon(category ?? { name: "" });
  const income = entry.type === "INCOME";
  const details = [entry.note, account?.name].filter(Boolean).join(" · ");
  return (
    <li>
      <Link to={`/entries/${entry.id}/edit`} state={{ back }} className="tx">
        <span className="opt-ico big" style={{ "--ico": color }}>
          <Icon />
        </span>
        <span className="tx-main">
          <strong>{category ? categoryName(category) : t("entries.unknownCategory")}</strong>
          {details && <small>{details}</small>}
        </span>
        <span className={income ? "tx-amount pos" : "tx-amount neg"}>
          <span className="sr-only">{t(income ? "types.income" : "types.expense")} </span>
          {income ? "+" : "−"}
          {formatINR(entry.amount)}
        </span>
        <span className="acc-arrow">
          <ChevronRightIcon />
        </span>
      </Link>
    </li>
  );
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
  const [entries, setEntries] = useState(null); // entries for the current filters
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
    getTransactions({
      from: from ?? undefined,
      to: to ?? undefined,
      type: type || undefined,
      account_id: accountId ? Number(accountId) : undefined,
      category_id: categoryId ? Number(categoryId) : undefined,
    })
      .then((rows) => {
        if (cancelled) return;
        setEntries(rows);
        setLoading(false);
      })
      .catch(() => !cancelled && setLoadFailed(true));
    return () => {
      cancelled = true;
    };
  }, [from, to, type, accountId, categoryId]);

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
      .filter((c) => !type || c.type.toUpperCase() === type)
      .sort((a, b) => (a.type === b.type ? 0 : a.type.toUpperCase() === "EXPENSE" ? -1 : 1))
      .map((c) => ({
        value: String(c.id),
        label: categoryName(c),
        group: t(c.type.toUpperCase() === "EXPENSE" ? "types.expense" : "types.income"),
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
      ? { value, label: t("periods.custom"), Icon: CalendarIcon, selectedLabel: formatRange(from, to) }
      : { value, label: t(`periods.${value}`) }
  );

  function changeType(next) {
    // a chosen category of the other type would match nothing, so drop it
    const chosen = categoriesById.get(Number(categoryId));
    const dropCategory = next && chosen && chosen.type.toUpperCase() !== next;
    setFilters({ type: next, ...(dropCategory ? { category: "" } : {}) });
  }

  if (loadFailed) {
    return <Alert kind="error">{t("entries.loadFailed")}</Alert>;
  }
  if (!meta || !entries) {
    return <PageLoader />;
  }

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
          <p className="range-line">{from ? `${periodName} · ${formatRange(from, to)}` : t("entries.allEntries")}</p>

          <Totals type={type} income={sum(entries, "INCOME")} spent={sum(entries, "EXPENSE")} />

          {days.length === 0 ? (
            <p className="empty">{t(filtered ? "entries.noneForFilters" : "entries.noneInPeriod")}</p>
          ) : (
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
                      {rows.map((entry) => (
                        <EntryRow
                          key={entry.id}
                          entry={entry}
                          category={categoriesById.get(entry.category_id)}
                          account={accountsById.get(entry.account_id)}
                          back={back}
                        />
                      ))}
                    </ul>
                  </section>
                );
              })}
            </div>
          )}
        </>
      )}
    </div>
  );
}
