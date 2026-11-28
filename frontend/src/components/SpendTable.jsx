import { useTranslation } from "react-i18next";
import { formatINR } from "../utils/money.js";

// Share of a small part: "<1%" instead of "0%", so it doesn't look like nothing.
function formatShare(share) {
  return share > 0 && share < 1 ? "<1%" : `${Math.round(share)}%`;
}

// Spending split into rows (by category or by account): amount, share of the
// total with a small bar, and a total row. Amounts, shares and the total come
// from the server; nothing is worked out here.
//   rows   [{ key, name, amount, share, Icon, color }], largest first; share is a percent
//   total  the total row (the period's expense)
export default function SpendTable({ id, title, nameHeading, rows, total }) {
  const { t } = useTranslation();

  return (
    <section className="section" aria-labelledby={id}>
      <h2 id={id}>{title}</h2>
      {rows.length === 0 ? (
        <p className="empty">{t("home.noSpending")}</p>
      ) : (
        <div className="tbl-wrap">
          <table className="spend">
            <thead>
              <tr>
                <th scope="col">{nameHeading}</th>
                <th scope="col" className="r">
                  {t("entry.amount")}
                </th>
                <th scope="col" className="r">
                  {t("home.share")}
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map(({ key, name, amount, share, Icon, color }) => {
                return (
                  <tr key={key}>
                    <th scope="row">
                      <span className="cell-name">
                        {Icon && (
                          <span className="opt-ico" style={{ "--ico": color }}>
                            <Icon />
                          </span>
                        )}
                        {name}
                      </span>
                    </th>
                    <td className="r num">{formatINR(amount)}</td>
                    <td className="r">
                      <span className="share">
                        <span className="num">{formatShare(share)}</span>
                        <span className="share-bar" aria-hidden="true">
                          <i style={{ width: `${share.toFixed(1)}%`, "--bar": color }} />
                        </span>
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
            <tfoot>
              <tr>
                <th scope="row">{t("home.total")}</th>
                <td className="r num">{formatINR(total)}</td>
                <td className="r num">100%</td>
              </tr>
            </tfoot>
          </table>
        </div>
      )}
    </section>
  );
}
