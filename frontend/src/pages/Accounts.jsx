import { useCallback, useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { getAccounts } from "../api/index.js";
import ChevronRightIcon from "../assets/svgs/chevron-right.svg?react";
import PlusIcon from "../assets/svgs/plus.svg?react";
import Alert from "../components/Alert.jsx";
import PageLoader from "../components/PageLoader.jsx";
import useAutoClear from "../hooks/useAutoClear.js";
import { ACCOUNT_TYPES, accountTypeName, isOwedType } from "../utils/accounts.js";
import { accountIcon } from "../utils/icons.js";
import { formatINR } from "../utils/money.js";

// Account types that are listed but not available yet (loans, investments).
const COMING_SOON = ACCOUNT_TYPES.filter((t) => t.comingSoon);

// Credit cards show what is owed ("₹6,400 due"); other accounts show the balance.
function Balance({ account }) {
  if (isOwedType(account.type)) {
    const due = Math.max(0, -account.balance);
    return <span className={due > 0 ? "acc-amount owed" : "acc-amount"}>{formatINR(due)} due</span>;
  }
  return <span className={account.balance < 0 ? "acc-amount owed" : "acc-amount"}>{formatINR(account.balance)}</span>;
}

export default function Accounts() {
  const [accounts, setAccounts] = useState(null); // null while loading
  const [loadFailed, setLoadFailed] = useState(false);

  // "Saved" / "Deleted" message handed over by the account form
  const location = useLocation();
  const navigate = useNavigate();
  const [message, setMessage] = useState(location.state?.message ?? "");
  const clearMessage = useCallback(() => setMessage(""), []);
  useAutoClear(message, clearMessage);

  useEffect(() => {
    // drop the message from the browser history, so a reload doesn't show it again
    if (location.state?.message) navigate(location.pathname, { replace: true, state: null });
  }, [location, navigate]);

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
    return <Alert kind="error">Couldn't load your accounts. Please reload the page.</Alert>;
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

      {accounts.length === 0 && <p className="muted">No accounts yet. Add your first one.</p>}

      {accounts.length > 0 && (
        <ul className="acc-list">
          {accounts.map((account) => {
            const { Icon, color } = accountIcon(account);
            return (
              <li key={account.id}>
                <Link to={`/accounts/${account.id}/edit`} className="acc-row">
                  <span className="opt-ico big" style={{ "--ico": color }}>
                    <Icon />
                  </span>
                  <span className="acc-text">
                    <span className="acc-name">
                      {account.name}
                      {account.is_default && <span className="badge badge-accent">Default</span>}
                    </span>
                    <span className="acc-type">{accountTypeName(account.type)}</span>
                  </span>
                  <Balance account={account} />
                  <span className="acc-arrow">
                    <ChevronRightIcon />
                  </span>
                </Link>
              </li>
            );
          })}
        </ul>
      )}

      <Link to="/accounts/new" className="btn btn-primary">
        <PlusIcon />
        Add account
      </Link>

      <section className="section" aria-labelledby="soon-title">
        <h2 id="soon-title">More account types</h2>
        <ul className="acc-list">
          {COMING_SOON.map((type) => {
            const { Icon, color } = accountIcon({ type: type.value });
            return (
              <li key={type.value} className="acc-row soon">
                <span className="opt-ico big" style={{ "--ico": color }}>
                  <Icon />
                </span>
                <span className="acc-text">
                  <span className="acc-name">{type.label}</span>
                </span>
                <span className="badge">Coming soon</span>
              </li>
            );
          })}
        </ul>
      </section>
    </div>
  );
}
