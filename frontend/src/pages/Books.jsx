import { useCallback, useState } from "react";
import { Trans, useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { acceptCode, answerInvite, createBook, deleteBook, removeMember, renameBook } from "../api/index.js";
import Alert from "../components/Alert.jsx";
import ConfirmDialog from "../components/ConfirmDialog.jsx";
import Required from "../components/Required.jsx";
import useAutoClear from "../hooks/useAutoClear.js";
import { deviceSettings, useSession } from "../session/SessionContext.jsx";
import { errorMessage } from "../utils/errors.js";

// Settings › Books: the books this person is in (at most three, created or
// joined), opening one, creating, renaming, deleting or leaving, and joining
// another family's book with an invitation or a code.
export default function Books() {
  const { t } = useTranslation();
  const session = useSession();
  const { books, book: open, invites, maxBooks, user } = session;
  const full = books.length >= maxBooks;

  const [name, setName] = useState("");
  const [code, setCode] = useState("");
  const [errors, setErrors] = useState({});
  const [failure, setFailure] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState("");
  const [renaming, setRenaming] = useState(null); // { id, name }
  const [confirm, setConfirm] = useState(null); // { kind: "delete" | "leave", book }
  const clearMessage = useCallback(() => setMessage(""), []);
  useAutoClear(message, clearMessage);

  const errorList = [errors.name, errors.code, errors.rename, failure].filter(Boolean);
  const reset = () => {
    setErrors({});
    setFailure("");
  };

  // Run a call that returns the fresh list of books; show what went wrong otherwise.
  async function run(key, call, done) {
    reset();
    setBusy(key);
    try {
      const me = await call();
      done?.(me);
    } catch (error) {
      setFailure(errorMessage(error, "books.failed"));
    } finally {
      setBusy("");
    }
  }

  function create(event) {
    event.preventDefault();
    const wanted = name.trim();
    if (!wanted) {
      setErrors({ name: t("books.needName") });
      return;
    }
    run("create", () => createBook(wanted, deviceSettings()), (me) => {
      const made = me.books.find((b) => !books.some((old) => old.id === b.id));
      session.accept(me, made?.id); // open the new book
      setName("");
      setMessage(t("books.created", { name: wanted }));
    });
  }

  function saveName(event) {
    event.preventDefault();
    const wanted = renaming.name.trim();
    if (!wanted) {
      setErrors({ rename: t("books.needName") });
      return;
    }
    run("rename", () => renameBook(renaming.id, wanted), (me) => {
      session.accept(me);
      setRenaming(null);
      setMessage(t("books.renamed", { name: wanted }));
    });
  }

  function join(event) {
    event.preventDefault();
    const wanted = code.trim();
    if (wanted.length < 4) {
      setErrors({ code: t("books.needCode") });
      return;
    }
    run("join", () => acceptCode(wanted, deviceSettings()), (me) => joined(me));
  }

  function joined(me) {
    const added = me.books.find((b) => !books.some((old) => old.id === b.id));
    session.accept(me, added?.id);
    setCode("");
    if (added) setMessage(t("books.joined", { name: added.name }));
  }

  async function confirmed() {
    const { kind, book } = confirm;
    setBusy(kind);
    try {
      const me = kind === "delete" ? await deleteBook(book.id) : await removeMember(book.id, user.id);
      session.accept(me);
      setMessage(t(kind === "delete" ? "books.deleted" : "books.left", { name: book.name }));
      setConfirm(null);
    } catch (error) {
      setConfirm({ ...confirm, error: errorMessage(error, "books.failed") });
    } finally {
      setBusy("");
    }
  }

  return (
    <div className="page">
      {message && (
        <Alert kind="success" onClose={() => setMessage("")}>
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

      {invites.length > 0 && (
        <section className="card" aria-labelledby="inv-title">
          <h2 id="inv-title">{t("books.invitations")}</h2>
          <ul className="acc-list">
            {invites.map((invite) => (
              <li key={invite.id} className="acc-row plain">
                <span className="acc-text">
                  <span className="acc-name">{invite.book_name}</span>
                  <span className="acc-type">{t("books.invitedBy", { name: invite.invited_by, role: t(`roles.${invite.role}`) })}</span>
                </span>
                <span className="row-actions">
                  <button type="button" className="btn btn-small btn-primary" disabled={Boolean(busy) || full}
                    onClick={() => run(`a${invite.id}`, () => answerInvite(invite.id, true, deviceSettings()), joined)}>
                    {t("books.accept")}
                  </button>
                  <button type="button" className="btn btn-small btn-ghost" disabled={Boolean(busy)}
                    onClick={() => run(`d${invite.id}`, () => answerInvite(invite.id, false), (me) => session.accept(me))}>
                    {t("books.decline")}
                  </button>
                </span>
              </li>
            ))}
          </ul>
          {full && <p className="muted small">{t("books.fullToJoin", { count: maxBooks })}</p>}
        </section>
      )}

      <section className="section" aria-labelledby="books-title">
        <div className="section-head">
          <h2 id="books-title">
            {t("books.yours")} <small>{t("books.count", { count: books.length, max: maxBooks })}</small>
          </h2>
        </div>
        <ul className="acc-list">
          {books.map((b) => {
            const owner = b.role === "OWNER";
            const current = b.id === open?.id;
            return (
              <li key={b.id} className="acc-row plain book-row">
                <span className="acc-text">
                  <span className="acc-name">
                    {b.name} {current && <span className="badge badge-accent">{t("books.open")}</span>}
                  </span>
                  <span className="acc-type">
                    <span className={`badge role-${b.role}`}>{t(`roles.${b.role}`)}</span>{" "}
                    {t("books.people", { count: b.member_count })}
                  </span>
                </span>
                <span className="row-actions">
                  {!current && (
                    <button type="button" className="btn btn-small btn-primary" onClick={() => session.switchBook(b.id)}>
                      {t("books.openIt")}
                    </button>
                  )}
                  {owner && (
                    <button type="button" className="btn btn-small btn-ghost" onClick={() => { reset(); setRenaming({ id: b.id, name: b.name }); }}>
                      {t("books.rename")}
                    </button>
                  )}
                  {owner && books.length > 1 && (
                    <button type="button" className="btn btn-small btn-danger" onClick={() => setConfirm({ kind: "delete", book: b })}>
                      {t("common.delete")}
                    </button>
                  )}
                  {!owner && books.length > 1 && (
                    <button type="button" className="btn btn-small btn-danger" onClick={() => setConfirm({ kind: "leave", book: b })}>
                      {t("books.leave")}
                    </button>
                  )}
                </span>
              </li>
            );
          })}
        </ul>
        <p className="muted small">
          <Trans i18nKey="books.shareHint" components={{ a: <Link to="/settings/family" className="link" /> }} />
        </p>
      </section>

      {renaming && (
        <form className="card form" noValidate onSubmit={saveName}>
          <div className="field">
            <label htmlFor="b-rename">
              {t("books.newName")} <Required />
            </label>
            <input id="b-rename" className={errors.rename ? "text-in invalid" : "text-in"} type="text" maxLength={60} autoFocus
              value={renaming.name} aria-required="true" aria-invalid={Boolean(errors.rename)}
              onChange={(e) => { setRenaming({ ...renaming, name: e.target.value }); reset(); }} />
          </div>
          <div className="btn-row">
            <button type="button" className="btn btn-ghost" onClick={() => setRenaming(null)}>
              {t("common.cancel")}
            </button>
            <button type="submit" className="btn btn-primary" disabled={Boolean(busy)}>
              {busy === "rename" ? t("common.saving") : t("common.saveChanges")}
            </button>
          </div>
        </form>
      )}

      <form className="card form" noValidate onSubmit={create} aria-labelledby="new-book-title">
        <h2 id="new-book-title">{t("books.createTitle")}</h2>
        {full ? (
          <p className="muted">{t("books.full", { count: maxBooks })}</p>
        ) : (
          <>
            <div className="field">
              <label htmlFor="b-name">
                {t("books.name")} <Required />
              </label>
              <input id="b-name" className={errors.name ? "text-in invalid" : "text-in"} type="text" maxLength={60}
                placeholder={t("books.namePlaceholder")} value={name} aria-required="true" aria-invalid={Boolean(errors.name)}
                aria-describedby="b-name-hint" onChange={(e) => { setName(e.target.value); reset(); }} />
              <small id="b-name-hint">{t("books.createHint")}</small>
            </div>
            <button type="submit" className="btn btn-primary" disabled={Boolean(busy)}>
              {busy === "create" ? t("common.saving") : t("books.create")}
            </button>
          </>
        )}
      </form>

      <form className="card form" noValidate onSubmit={join} aria-labelledby="join-title">
        <h2 id="join-title">{t("books.joinTitle")}</h2>
        {full ? (
          <p className="muted">{t("books.fullToJoin", { count: maxBooks })}</p>
        ) : (
          <>
            <div className="field">
              <label htmlFor="b-code">
                {t("books.code")} <Required />
              </label>
              <input id="b-code" className={errors.code ? "text-in code-in invalid" : "text-in code-in"} type="text" maxLength={16}
                autoCapitalize="characters" autoComplete="off" value={code} aria-required="true" aria-invalid={Boolean(errors.code)}
                aria-describedby="b-code-hint" onChange={(e) => { setCode(e.target.value.toUpperCase()); reset(); }} />
              <small id="b-code-hint">{t("books.codeHint")}</small>
            </div>
            <button type="submit" className="btn btn-primary" disabled={Boolean(busy)}>
              {busy === "join" ? t("books.joining") : t("books.join")}
            </button>
          </>
        )}
      </form>

      <ConfirmDialog
        open={Boolean(confirm)}
        title={confirm?.kind === "delete" ? t("books.deleteTitle") : t("books.leaveTitle")}
        confirmLabel={confirm?.kind === "delete" ? t("common.delete") : t("books.leave")}
        busyLabel={confirm?.kind === "delete" ? t("common.deleting") : t("books.leaving")}
        busy={busy === "delete" || busy === "leave"}
        error={confirm?.error}
        onConfirm={confirmed}
        onCancel={() => setConfirm(null)}
      >
        {confirm && (
          <Trans i18nKey={confirm.kind === "delete" ? "books.deleteText" : "books.leaveText"} values={{ name: confirm.book.name }}
            components={{ b: <strong /> }} />
        )}
      </ConfirmDialog>
    </div>
  );
}
