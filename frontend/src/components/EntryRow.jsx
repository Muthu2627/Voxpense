import { useTranslation } from "react-i18next";
import ChevronRightIcon from "../assets/svgs/chevron-right.svg?react";
import { useSession } from "../session/SessionContext.jsx";
import { accountName } from "../utils/accounts.js";
import { categoryName } from "../utils/categories.js";
import { formatDayHeading } from "../utils/date.js";
import { categoryIcon } from "../utils/icons.js";
import { formatINR } from "../utils/money.js";
import MaybeLink from "./MaybeLink.jsx";

// One entry in a list (Entries, Home's recent entries). Opens the edit form,
// handing it the entry so it needn't be fetched again; the form comes back to
// `back` (the list's address, with its filters) afterwards.
// In a shared book it says who added the entry, and it only opens the form for
// someone who may change it (an Owner, or the Member who added it).
//   showDate  adds the day ("Today · 28 Nov") in front of the note, for lists
//             that are not grouped by day
export default function EntryRow({ entry, category, account, back, showDate = false }) {
  const { t } = useTranslation();
  const { Icon, color } = categoryIcon(category ?? { name: "" });
  const income = entry.type === "INCOME";
  const { can, shared } = useSession();
  const editable = can.edit(entry);
  const details = [
    showDate && formatDayHeading(entry.date),
    entry.note,
    account && accountName(account),
    shared && entry.created_by && t("entries.addedBy", { name: entry.created_by.name }),
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <li>
      <MaybeLink to={editable ? `/entries/${entry.id}/edit` : null} state={{ back, entry }} className="tx">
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
        {editable && (
          <span className="acc-arrow">
            <ChevronRightIcon />
          </span>
        )}
      </MaybeLink>
    </li>
  );
}
