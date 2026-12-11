import { useTranslation } from "react-i18next";
import ChevronRightIcon from "../assets/svgs/chevron-right.svg?react";
import TransferIcon from "../assets/svgs/transfer.svg?react";
import { useSession } from "../session/SessionContext.jsx";
import { accountName } from "../utils/accounts.js";
import { formatDayHeading } from "../utils/date.js";
import { formatINR } from "../utils/money.js";
import MaybeLink from "./MaybeLink.jsx";

// One transfer between two accounts ("Canara Bank → Cash"). It is neither
// spending nor income, so the amount has no sign and no colour. Opens the
// transfer form for someone who may change it.
export default function TransferRow({ transfer, from, to, back, showDate = false }) {
  const { t } = useTranslation();
  const { can, shared } = useSession();
  const editable = can.edit(transfer);
  const details = [
    showDate && formatDayHeading(transfer.date),
    transfer.note,
    transfer.loan_interest > 0 &&
      t("loans.splitShort", { interest: formatINR(transfer.loan_interest), principal: formatINR(transfer.loan_principal) }),
    shared && transfer.created_by && t("entries.addedBy", { name: transfer.created_by.name }),
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <li>
      <MaybeLink to={editable ? `/accounts/transfer/${transfer.id}/edit` : null} state={{ back, transfer }} className="tx">
        <span className="opt-ico big" style={{ "--ico": "#475569" }}>
          <TransferIcon />
        </span>
        <span className="tx-main">
          <strong>{t("transfer.title", { from: accountName(from) || "—", to: accountName(to) || "—" })}</strong>
          {details && <small>{details}</small>}
        </span>
        <span className="tx-amount">
          <span className="sr-only">{t("types.transfer")} </span>
          {formatINR(transfer.amount)}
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
