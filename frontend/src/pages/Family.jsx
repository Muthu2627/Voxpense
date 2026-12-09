import { useCallback, useEffect, useState } from "react";
import { Trans, useTranslation } from "react-i18next";
import { cancelInvite, changeRole, createInvite, getInvites, getMembers, removeMember } from "../api/index.js";
import Alert from "../components/Alert.jsx";
import ConfirmDialog from "../components/ConfirmDialog.jsx";
import Dropdown from "../components/Dropdown.jsx";
import PageLoader from "../components/PageLoader.jsx";
import Required from "../components/Required.jsx";
import useAutoClear from "../hooks/useAutoClear.js";
import { useSession } from "../session/SessionContext.jsx";
import { formatDate } from "../utils/date.js";
import { errorMessage } from "../utils/errors.js";

const ROLES = ["MEMBER", "VIEWER", "OWNER"];
const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

// Settings › Family sharing, for the open book, in three separate parts:
//   1. Invite by email: one person, who accepts in the app.
//   2. Family codes: codes several people can use, listed with copy and cancel.
//   3. People: who is in the book ("Active") and who has been invited by email
//      but has not answered yet ("Invited").
// Inviting comes first, the lists below it. Parts 1 and 2 are for an Owner. They are kept apart, each with its own role
// choice, because they are two different ways to let someone in.
//   Owner   everything           Member  adds entries, changes only their own
//   Viewer  only looks
export default function Family() {
  const { t } = useTranslation();
  const session = useSession();
  const { book, can } = session;

  const [members, setMembers] = useState(null);
  const [invites, setInvites] = useState([]);
  const [loadFailed, setLoadFailed] = useState(false);
  const [emailRole, setEmailRole] = useState("MEMBER"); // role for the email invitation
  const [codeRole, setCodeRole] = useState("MEMBER"); // role for the next family code
  const [email, setEmail] = useState("");
  const [errors, setErrors] = useState({});
  const [failure, setFailure] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState("");
  const [copied, setCopied] = useState("");
  const [confirm, setConfirm] = useState(null); // the member to remove
  const clearMessage = useCallback(() => setMessage(""), []);
  useAutoClear(message, clearMessage);

  const load = useCallback(() => {
    Promise.all([getMembers(book.id), can.manage ? getInvites(book.id) : []])
      .then(([people, open]) => {
        setMembers(people);
        setInvites(open);
      })
      .catch(() => setLoadFailed(true));
  }, [book.id, can.manage]);
  useEffect(load, [load]);

  const reset = () => {
    setErrors({});
    setFailure("");
  };

  async function invite(byEmail) {
    reset();
    const address = email.trim();
    if (byEmail && !EMAIL.test(address)) {
      setErrors({ email: t("family.needEmail") });
      return;
    }
    setBusy(byEmail ? "email" : "code");
    try {
      const made = await createInvite(book.id, byEmail ? emailRole : codeRole, byEmail ? address : null);
      setInvites((list) => [made, ...list.filter((i) => i.id !== made.id && !(byEmail && i.email === made.email))]);
      setEmail("");
      setMessage(byEmail ? t("family.invited", { email: made.email }) : t("family.codeReady"));
    } catch (error) {
      if (error.field === "email") setErrors({ email: errorMessage(error, "family.failed") });
      else setFailure(errorMessage(error, "family.failed"));
    } finally {
      setBusy("");
    }
  }

  async function setMemberRole(member, next) {
    reset();
    try {
      setMembers(await changeRole(book.id, member.user_id, next));
      if (member.is_you) session.refresh(); // my own role changed: what I may do changed too
    } catch (error) {
      setFailure(errorMessage(error, "family.failed"));
    }
  }

  async function remove() {
    setBusy("remove");
    try {
      await removeMember(book.id, confirm.user_id);
      setMessage(t("family.removed", { name: confirm.name }));
      setConfirm(null);
      load();
      session.refresh();
    } catch (error) {
      setConfirm({ ...confirm, error: errorMessage(error, "family.failed") });
    } finally {
      setBusy("");
    }
  }

  async function cancel(inviteRow) {
    reset();
    try {
      await cancelInvite(book.id, inviteRow.id);
      setInvites((list) => list.filter((i) => i.id !== inviteRow.id));
    } catch (error) {
      setFailure(errorMessage(error, "family.failed"));
    }
  }

  async function copy(text, key) {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(key);
      setTimeout(() => setCopied(""), 2000);
    } catch {
      setFailure(t("family.copyFailed"));
    }
  }

  if (loadFailed) return <Alert kind="error">{t("family.loadFailed")}</Alert>;
  if (!members) return <PageLoader />;

  const errorList = [errors.email, failure].filter(Boolean);
  const roleOptions = ROLES.map((value) => ({ value, label: t(`roles.${value}`) }));
  const emailInvites = invites.filter((i) => i.email); // people invited, not joined yet
  const codes = invites.filter((i) => !i.email); // family codes

  // "They join as": the role for an invitation, with what that role may do.
  function rolePicker(id, value, onChange) {
    return (
      <div className="field">
        <span className="field-label" id={id}>
          {t("family.role")}
        </span>
        <div className="seg" role="group" aria-labelledby={id}>
          {ROLES.map((r) => (
            <button key={r} type="button" aria-pressed={value === r} onClick={() => onChange(r)}>
              {t(`roles.${r}`)}
            </button>
          ))}
        </div>
        <small>{t(`roles.${value}_help`)}</small>
      </div>
    );
  }

  return (
    <div className="with-aside">
    <div className="page">
      {message && (
        <Alert kind="success" onClose={clearMessage}>
          {message}
        </Alert>
      )}
      {errorList.length > 0 && (
        <Alert kind="error" onClose={reset}>
          <ul>
            {errorList.map((m) => (
              <li key={m}>{m}</li>
            ))}
          </ul>
        </Alert>
      )}

      {can.manage ? (
        <>
          {/* ---------- 1. invite one person by email ---------- */}
          <form className="card form" noValidate aria-labelledby="invite-title" onSubmit={(e) => { e.preventDefault(); invite(true); }}>
            <div>
              <h2 id="invite-title">{t("family.emailTitle")}</h2>
              <p className="muted small">{t("family.emailIntro")}</p>
            </div>
            <div className="field">
              <label htmlFor="f-email">
                {t("family.email")} <Required />
              </label>
              <input id="f-email" className={errors.email ? "text-in invalid" : "text-in"} type="email" inputMode="email"
                placeholder="name@example.com" value={email} aria-required="true" aria-invalid={Boolean(errors.email)}
                onChange={(e) => { setEmail(e.target.value); reset(); }} />
            </div>
            {rolePicker("email-role", emailRole, setEmailRole)}
            <button type="submit" className="btn btn-primary" disabled={Boolean(busy)}>
              {busy === "email" ? t("family.inviting") : t("family.inviteByEmail")}
            </button>
          </form>

          {/* ---------- 2. family codes ---------- */}
          <section className="card form" aria-labelledby="codes-title">
            <div>
              <h2 id="codes-title">{t("family.codesTitle")}</h2>
              <p className="muted small">{t("family.codeHint")}</p>
            </div>
            {rolePicker("code-role", codeRole, setCodeRole)}
            <button type="button" className="btn btn-primary" disabled={Boolean(busy)} onClick={() => invite(false)}>
              {busy === "code" ? t("common.loading") : t("family.getCode")}
            </button>

            <h3 className="group-head" id="codes-list-title">
              {t("family.yourCodes")} <span className="badge">{codes.length}</span>
            </h3>
            {codes.length === 0 ? (
              <p className="empty">{t("family.noCodes")}</p>
            ) : (
              <ul className="acc-list" aria-labelledby="codes-list-title">
                {codes.map((i) => (
                  <li key={i.id} className="acc-row plain invite-row">
                    <span className="acc-text">
                      <span className="acc-name">
                        <code className="invite-code">{i.code}</code> <span className={`badge role-${i.role}`}>{t(`roles.${i.role}`)}</span>
                      </span>
                      <span className="acc-type">
                        {t("family.used", { count: i.uses })} · {t("family.until", { date: formatDate(i.expires_at.slice(0, 10)) })}
                      </span>
                    </span>
                    <span className="row-actions">
                      <button type="button" className="btn btn-small btn-ghost" onClick={() => copy(i.code, `c${i.id}`)}>
                        {copied === `c${i.id}` ? t("family.copied") : t("family.copyCode")}
                      </button>
                      <button type="button" className="btn btn-small btn-ghost"
                        onClick={() => copy(`${window.location.origin}/join/${i.code}`, `l${i.id}`)}>
                        {copied === `l${i.id}` ? t("family.copied") : t("family.copyLink")}
                      </button>
                      <button type="button" className="btn btn-small btn-danger" onClick={() => cancel(i)}>
                        {t("family.cancelInvite")}
                      </button>
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      ) : (
        <p className="callout">{t("family.ownersOnly")}</p>
      )}

      {/* ---------- 3. people: who is in, and who was invited ---------- */}
      <section className="section" aria-labelledby="members-title">
        <div className="section-head">
          <h2 id="members-title">
            {t("family.members")} <small>{book.name}</small>
          </h2>
        </div>

        <h3 className="group-head" id="active-title">
          {t("family.active")} <span className="badge">{members.length}</span>
        </h3>
        <ul className="acc-list" aria-labelledby="active-title">
          {members.map((m) => (
            <li key={m.user_id} className="acc-row plain member-row">
              <span className="avatar" aria-hidden="true">
                {m.name.trim().charAt(0).toUpperCase()}
              </span>
              <span className="acc-text">
                <span className="acc-name">
                  {m.name} {m.is_you && <span className="badge">{t("family.you")}</span>}
                </span>
                <span className="acc-type">{m.email}</span>
              </span>
              <span className="row-actions">
                {can.manage ? (
                  <>
                    <span id={`role-label-${m.user_id}`} className="sr-only">
                      {t("family.roleOf", { name: m.name })}
                    </span>
                    <Dropdown id={`role-${m.user_id}`} labelId={`role-label-${m.user_id}`} value={m.role} options={roleOptions}
                      onChange={(next) => next !== m.role && setMemberRole(m, next)} />
                    {!m.is_you && (
                      <button type="button" className="btn btn-small btn-danger" onClick={() => setConfirm(m)}>
                        {t("family.remove")}
                      </button>
                    )}
                  </>
                ) : (
                  <span className={`badge role-${m.role}`}>{t(`roles.${m.role}`)}</span>
                )}
              </span>
            </li>
          ))}
        </ul>

        {can.manage && (
          <>
            <h3 className="group-head" id="invited-title">
              {t("family.invitedGroup")} <span className="badge">{emailInvites.length}</span>
            </h3>
            {emailInvites.length === 0 ? (
              <p className="empty">{t("family.noInvited")}</p>
            ) : (
              <ul className="acc-list" aria-labelledby="invited-title">
                {emailInvites.map((i) => (
                  <li key={i.id} className="acc-row plain invite-row">
                    <span className="avatar pending" aria-hidden="true">
                      {i.email.charAt(0).toUpperCase()}
                    </span>
                    <span className="acc-text">
                      <span className="acc-name">{i.email}</span>
                      <span className="acc-type">{t("family.waiting", { date: formatDate(i.expires_at.slice(0, 10)) })}</span>
                    </span>
                    <span className="row-actions">
                      <span className={`badge role-${i.role}`}>{t(`roles.${i.role}`)}</span>
                      <button type="button" className="btn btn-small btn-danger" onClick={() => cancel(i)}>
                        {t("family.cancelInvite")}
                      </button>
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </section>

      <ConfirmDialog open={Boolean(confirm)} title={t("family.removeTitle")} confirmLabel={t("family.remove")}
        busyLabel={t("family.removing")} busy={busy === "remove"} error={confirm?.error} onConfirm={remove} onCancel={() => setConfirm(null)}>
        {confirm && <Trans i18nKey="family.removeText" values={{ name: confirm.name, book: book.name }} components={{ b: <strong /> }} />}
      </ConfirmDialog>
    </div>

    {/* what each role may do: beside the page on a wide screen, under it on a phone */}
    <aside className="card side-note" aria-labelledby="roles-title">
      <h2 id="roles-title">{t("family.rolesTitle")}</h2>
      <dl className="role-help">
        {ROLES.map((r) => (
          <div key={r}>
            <dt>
              <span className={`badge role-${r}`}>{t(`roles.${r}`)}</span>
            </dt>
            <dd>{t(`roles.${r}_help`)}</dd>
          </div>
        ))}
      </dl>
    </aside>

    </div>
  );
}
