import { useEffect, useState } from "react";
import { Trans, useTranslation } from "react-i18next";
import { Link, useNavigate, useParams } from "react-router-dom";
import { acceptCode, previewInvite } from "../api/index.js";
import Logo from "../assets/svgs/logo.svg?react";
import Alert from "../components/Alert.jsx";
import PageLoader from "../components/PageLoader.jsx";
import { deviceSettings, useSession } from "../session/SessionContext.jsx";
import { errorMessage } from "../utils/errors.js";

// /join/CODE — the link an owner shares. Shows which book and role the code
// leads to, and joins on "Join". (Someone not signed in is sent to the login
// screen first and comes back here.)
export default function JoinBook() {
  const { t } = useTranslation();
  const { code } = useParams();
  const navigate = useNavigate();
  const session = useSession();
  const [invite, setInvite] = useState(null);
  const [failure, setFailure] = useState("");
  const [busy, setBusy] = useState(false);
  const full = session.books.length >= session.maxBooks;

  useEffect(() => {
    previewInvite(code)
      .then(setInvite)
      .catch((error) => setFailure(errorMessage(error, "join.invalid")));
  }, [code]);

  async function join() {
    setBusy(true);
    setFailure("");
    try {
      const me = await acceptCode(code, deviceSettings());
      const added = me.books.find((b) => !session.books.some((old) => old.id === b.id));
      session.accept(me, added?.id);
      navigate("/", { replace: true, state: { message: t("books.joined", { name: added?.name ?? invite.book_name }) } });
    } catch (error) {
      setFailure(errorMessage(error, "join.failed"));
      setBusy(false);
    }
  }

  return (
    <div className="auth">
      <div className="auth-card">
        <div className="auth-brand">
          <Logo className="auth-logo" aria-hidden="true" />
          <span className="brand-name">
            Vox<span>pense</span>
          </span>
        </div>
        <h1>{t("join.title")}</h1>
        {failure && <Alert kind="error">{failure}</Alert>}
        {!invite && !failure && <PageLoader />}
        {invite && (
          <>
            <p>
              <Trans i18nKey="join.text" values={{ name: invite.invited_by, book: invite.book_name, role: t(`roles.${invite.role}`) }}
                components={{ b: <strong /> }} />
            </p>
            <p className="muted small">{t(`roles.${invite.role}_help`)}</p>
            {invite.already_member && <p className="callout">{t("join.already")}</p>}
            {!invite.already_member && full && <p className="callout">{t("books.fullToJoin", { count: session.maxBooks })}</p>}
            {!invite.already_member && !full && (
              <button type="button" className="btn btn-primary" disabled={busy} onClick={join}>
                {busy ? t("books.joining") : t("join.join")}
              </button>
            )}
          </>
        )}
        <Link to="/" className="btn btn-ghost">
          {t("join.home")}
        </Link>
      </div>
    </div>
  );
}
