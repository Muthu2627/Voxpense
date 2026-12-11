import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { getStatement } from "../api/index.js";
import { useSession } from "../session/SessionContext.jsx";
import { accountName } from "../utils/accounts.js";
import { categoryName } from "../utils/categories.js";
import { formatDate } from "../utils/date.js";
import { formatINR } from "../utils/money.js";
import Alert from "./Alert.jsx";
import MaybeLink from "./MaybeLink.jsx";

// What the period buttons send to GET /api/accounts/{id}/statement
// ("lastMonth" there is "Previous month" here).
const PERIODS = [
  { value: "month", label: "periods.month" },
  { value: "lastMonth", label: "periods.prevMonth" },
  { value: "all", label: "periods.all" },
];

// One account's statement: every line with the balance after it, newest first.
// Works for cash, bank, card and loan accounts. Loan payments show their split
// (interest + loan amount); interest rows are marked "auto" and open the loan.
//   accountsById, categoriesById  Maps from /api/meta, for names
//   reloadKey                     change it to fetch again (after a payment)
//   onLoaded                      gets the whole response (e.g. the loan's state)
export default function Statement({ accountId, accountsById, categoriesById, reloadKey = 0, onLoaded, initialPeriod = "all" }) {
  const { t } = useTranslation();
  const { can } = useSession();
  const [period, setPeriod] = useState(initialPeriod);
  const [data, setData] = useState(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setFailed(false);
    getStatement(accountId, { period })
      .then((result) => {
        if (cancelled) return;
        setData(result);
        onLoaded?.(result);
      })
      .catch(() => !cancelled && setFailed(true));
    return () => {
      cancelled = true;
    };
    // onLoaded is a callback from the parent; refetch only when these change
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [accountId, period, reloadKey]);

  function rowTitle(row) {
    if (row.kind === "OPENING") return t("statement.openingRow");
    if (row.kind === "TRANSFER_IN" || row.kind === "TRANSFER_OUT") {
      const other = accountName(accountsById.get(row.other_account_id)) || "—";
      return t(row.kind === "TRANSFER_IN" ? "statement.from" : "statement.to", { name: other });
    }
    const category = categoriesById.get(row.category_id);
    return category ? categoryName(category) : t("entries.unknownCategory");
  }

  function rowLink(row) {
    if (row.auto) return null; // the loan's own page is where this is
    if (row.kind === "INCOME" || row.kind === "EXPENSE") return can.edit(row) ? `/entries/${row.id}/edit` : null;
    if (row.kind === "TRANSFER_IN" || row.kind === "TRANSFER_OUT") return can.edit(row) ? `/accounts/transfer/${row.id}/edit` : null;
    return null;
  }

  return (
    <section className="section statement" aria-labelledby={`st-title-${accountId}`}>
      <div className="section-head">
        <h2 id={`st-title-${accountId}`}>{t("statement.title")}</h2>
        <div className="seg seg-small" role="group" aria-label={t("statement.title")}>
          {PERIODS.map((p) => (
            <button key={p.value} type="button" aria-pressed={period === p.value} onClick={() => setPeriod(p.value)}>
              {t(p.label)}
            </button>
          ))}
        </div>
      </div>

      {failed && <Alert kind="error">{t("statement.loadFailed")}</Alert>}
      {data && (
        <>
          <div className="totals st-totals">
            <div>
              <span>{t("statement.opening")}</span>
              <strong>{formatINR(data.opening_balance)}</strong>
            </div>
            <div>
              <span>{t("statement.moneyIn")}</span>
              <strong className="pos">{formatINR(data.money_in)}</strong>
            </div>
            <div>
              <span>{t("statement.moneyOut")}</span>
              <strong className="neg">{formatINR(data.money_out)}</strong>
            </div>
            <div>
              <span>{t("statement.closing")}</span>
              <strong>{formatINR(data.closing_balance)}</strong>
            </div>
          </div>

          {data.rows.length === 0 ? (
            <p className="empty">{t("statement.none")}</p>
          ) : (
            <ul className="tx-list st-list">
              {data.rows.map((row) => {
                const details = [
                  formatDate(row.date),
                  row.note,
                  row.loan_interest > 0 &&
                    t("loans.splitShort", { interest: formatINR(row.loan_interest), principal: formatINR(row.loan_principal) }),
                ]
                  .filter(Boolean)
                  .join(" · ");
                return (
                  <li key={`${row.kind}-${row.id ?? "o"}`}>
                    <MaybeLink to={rowLink(row)} className="tx">
                      <span className="tx-main">
                        <strong>
                          {rowTitle(row)}
                          {row.auto && <span className="badge">{t("statement.auto")}</span>}
                        </strong>
                        <small>{details}</small>
                      </span>
                      <span className="st-amounts">
                        <span className={row.amount >= 0 ? "tx-amount pos" : "tx-amount neg"}>
                          {row.amount >= 0 ? "+" : "−"}
                          {formatINR(Math.abs(row.amount))}
                        </span>
                        <small className="st-balance">{formatINR(row.balance)}</small>
                      </span>
                    </MaybeLink>
                  </li>
                );
              })}
            </ul>
          )}
        </>
      )}
    </section>
  );
}
