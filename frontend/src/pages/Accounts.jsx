import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { getAccounts } from "../api/index.js";
import ChevronRightIcon from "../assets/svgs/chevron-right.svg?react";
import PlusIcon from "../assets/svgs/plus.svg?react";
import Alert from "../components/Alert.jsx";
import MaybeLink from "../components/MaybeLink.jsx";
import PageLoader from "../components/PageLoader.jsx";
import useFlashMessage from "../hooks/useFlashMessage.js";
import { useSession } from "../session/SessionContext.jsx";
import { ACCOUNT_TYPES, accountName, accountTypeName } from "../utils/accounts.js";
import { accountIcon } from "../utils/icons.js";
import { formatINR } from "../utils/money.js";

// Account types that are listed but not available yet (loans, investments).
const COMING_SOON = ACCOUNT_TYPES.filter((t) => t.comingSoon);

// Credit cards show what is owed ("₹6,400 due"); other accounts show the balance.
function Balance({ account }) {
  const { t } = useTranslation();
  if (account.is_owed) {
    const due = Math.max(0, -account.balance);
    return <span className={due > 0 ? "acc-amount owed" : "acc-amount"}>{t("accounts.due", { amount: formatINR(due) })}</span>;
  }
  return <span className={account.balance < 0 ? "acc-amount owed" : "acc-amount"}>{formatINR(account.balance)}</span>;
}

export default function Accounts() {
  const [accounts, setAccounts] = useState(null); // null while loading
  const [loadFailed, setLoadFailed] = useState(false);
  const { t } = useTranslation();
  const { can } = useSession();

  // "Saved" / "Deleted" message handed over by the account form
  const [message, clearMessage] = useFlashMessage();

  useEffect(() => {
    let cancelled = false;
    getAccounts()
      .then((data) => !cancelled && setAccounts(data))
      .catch(() => !cancelled && setLoadFailed(true));
    return () => {
      cancelled = true;
    };
  }, []);

  if (loadFailed) {
    return <Alert kind="error">{t("accounts.loadFailed")}</Alert>;
  }

  if (!accounts) {
    return <PageLoader />;
  }

  return (
    <div className="page">
      {message && (
        <Alert kind="success" onClose={clearMessage}>
          {message}
        </Alert>
      )}

      {accounts.length === 0 && <p className="muted">{t("accounts.none")}</p>}

      {accounts.length > 0 && (
        <ul className="acc-list">
          {accounts.map((account) => {
            const { Icon, color } = accountIcon(account);
            return (
              <li key={account.id}>
                <MaybeLink to={can.manage ? `/accounts/${account.id}/edit` : null} className="acc-row">
                  <span className="opt-ico big" style={{ "--ico": color }}>
                    <Icon />
                  </span>
                  <span className="acc-text">
                    <span className="acc-name">
                      {accountName(account)}
                      {account.is_default && <span className="badge badge-accent">{t("accounts.default")}</span>}
                    </span>
                    <span className="acc-type">{accountTypeName(account.type)}</span>
                  </span>
                  <Balance account={account} />
                  {can.manage && (
                    <span className="acc-arrow">
                      <ChevronRightIcon />
                    </span>
                  )}
                </MaybeLink>
              </li>
            );
          })}
        </ul>
      )}

      {can.manage ? (
        <Link to="/accounts/new" className="btn btn-primary">
          <PlusIcon />
          {t("accounts.addAccount")}
        </Link>
      ) : (
        <p className="callout">{t("accounts.ownersOnly")}</p>
      )}

      <section className="section" aria-labelledby="soon-title">
        <h2 id="soon-title">{t("accounts.moreTypes")}</h2>
        <ul className="acc-list">
          {COMING_SOON.map((type) => {
            const { Icon, color } = accountIcon({ type: type.value });
            return (
              <li key={type.value} className="acc-row soon">
                <span className="opt-ico big" style={{ "--ico": color }}>
                  <Icon />
                </span>
                <span className="acc-text">
                  <span className="acc-name">{accountTypeName(type.value)}</span>
                </span>
                <span className="badge">{t("common.comingSoon")}</span>
              </li>
            );
          })}
        </ul>
      </section>
    </div>
  );
}
