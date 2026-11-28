import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import ChevronRightIcon from "../assets/svgs/chevron-right.svg?react";
import { accountName } from "../utils/accounts.js";
import { categoryName } from "../utils/categories.js";
import { formatDayHeading } from "../utils/date.js";
import { categoryIcon } from "../utils/icons.js";
import { formatINR } from "../utils/money.js";

// One entry in a list (Entries, Home's recent entries). Opens the edit form,
// handing it the entry so it needn't be fetched again; the form comes back to
// `back` (the list's address, with its filters) afterwards.
//   showDate  adds the day ("Today · 28 Nov") in front of the note, for lists
//             that are not grouped by day
export default function EntryRow({ entry, category, account, back, showDate = false }) {
  const { t } = useTranslation();
  const { Icon, color } = categoryIcon(category ?? { name: "" });
  const income = entry.type === "INCOME";
  const details = [showDate && formatDayHeading(entry.date), entry.note, account && accountName(account)].filter(Boolean).join(" · ");
  return (
    <li>
      <Link to={`/entries/${entry.id}/edit`} state={{ back, entry }} className="tx">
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
