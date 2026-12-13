import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { getMeta, updateProfile } from "../api/index.js";
import ChevronRightIcon from "../assets/svgs/chevron-right.svg?react";
import Alert from "../components/Alert.jsx";
import Required from "../components/Required.jsx";
import UsageLog from "../components/UsageLog.jsx";
import { LANGUAGES } from "../i18n/index.js";
import useAutoClear from "../hooks/useAutoClear.js";
import { useSession } from "../session/SessionContext.jsx";
import { errorMessage } from "../utils/errors.js";
import { formatPhone } from "../utils/phone.js";
import {
  needsRecording,
  setServerStt,
  setSttPreference,
  sttPreference,
  whisperFallbackReason,
} from "../voice/listen.js";
import { getLastRecording } from "../voice/record.js";

// Settings that are planned but not built yet.
const COMING_SOON = ["settings.categories"];

// Settings has two kinds of things:
//   - about the person: their name, the app language, signing out, their books and sharing;
//   - their settings in the OPEN book (voice): saved on the server for this person in
//     this book, so another book, or another person in this one, has its own.

export default function Settings() {
  const { t, i18n } = useTranslation();
  const session = useSession();
  const { user, book, books, settings } = session;
  const autoListen = Boolean(settings?.auto_listen);
  const [name, setName] = useState(user.name);
  const [nameError, setNameError] = useState("");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const nameRef = useRef(null);
  const clearMessage = useCallback(() => setMessage(""), []);
  useAutoClear(message, clearMessage);

  async function saveName(event) {
    event.preventDefault();
    const wanted = name.trim();
    if (!wanted) {
      setNameError(t("auth.needName"));
      nameRef.current?.focus();
      return;
    }
    setSaving(true);
    try {
      session.accept(await updateProfile({ name: wanted }));
      setMessage(t("profile.saved"));
    } catch (error) {
      setNameError(errorMessage(error, "profile.saveFailed"));
    } finally {
      setSaving(false);
    }
  }
  const [stt, setStt] = useState(sttPreference);
  const [serverOk, setServerOk] = useState(false);
  const [lastInfo, setLastInfo] = useState(null);

  useEffect(() => {
    getMeta()
      .then((m) => {
        setServerStt(m.stt_available);
        setServerOk(Boolean(m.stt_available));
      })
      .catch(() => {});
  }, []);

  function toggleAutoListen(event) {
    session.updateSettings({ auto_listen: event.target.checked });
  }

  // Play back exactly what Vox recorded last, to tell a microphone problem from a recognition one.
  function playLast() {
    const rec = getLastRecording();
    if (!rec) {
      setLastInfo(t("settings.noRecording"));
      return;
    }
    const Ctx = window.AudioContext || window.webkitAudioContext;
    const ctx = new Ctx();
    const buffer = ctx.createBuffer(1, rec.samples.length, 16000);
    buffer.copyToChannel(rec.samples, 0);
    const src = ctx.createBufferSource();
    src.buffer = buffer;
    src.connect(ctx.destination);
    src.onended = () => ctx.close();
    src.start();
    setLastInfo(t("settings.recordingInfo", {
      seconds: (rec.samples.length / 16000).toFixed(1),
      level: Math.round(rec.peak * 100),
    }));
  }

  function chooseStt(value) {
    setSttPreference(value);
    setStt(value);
  }

  const lang = i18n.language === "ta" ? "ta" : "en";
  const fellBack = whisperFallbackReason(lang) || whisperFallbackReason("en");

  return (
    <div className="page">
      {message && (
        <Alert kind="success" onClose={clearMessage}>
          {message}
        </Alert>
      )}
      {nameError && (
        <Alert kind="error" onClose={() => setNameError("")}>
          {nameError}
        </Alert>
      )}

      <form className="card form" noValidate onSubmit={saveName} aria-labelledby="profile-title">
        <h2 id="profile-title">{t("profile.title")}</h2>
        <div className="field">
          <label htmlFor="p-name">
            {t("auth.name")} <Required />
          </label>
          <input id="p-name" ref={nameRef} className={nameError ? "text-in invalid" : "text-in"} type="text" maxLength={60}
            autoComplete="name" value={name} aria-required="true" aria-invalid={Boolean(nameError)} aria-describedby="p-name-hint"
            onChange={(e) => { setName(e.target.value); setNameError(""); }} />
          <small id="p-name-hint">{t("profile.signedInAs", { to: user.phone ? formatPhone(user.phone) : user.email })}</small>
        </div>
        {/* the app language is the person's own: the same in every book, on every device */}
        <div className="field">
          <span id="lang-title" className="field-label">
            {t("settings.language")}
          </span>
          <div className="seg" role="group" aria-labelledby="lang-title" aria-describedby="lang-help">
            {LANGUAGES.map(({ code, label }) => (
              <button
                key={code}
                type="button"
                lang={code} // each name is read out in its own language
                aria-pressed={i18n.language === code}
                onClick={() => session.setLanguage(code)}
              >
                {label}
              </button>
            ))}
            <button type="button" lang="hi" disabled>
              {t("settings.hindi")} <span className="badge">{t("common.comingSoon")}</span>
            </button>
          </div>
          <small id="lang-help">{t("settings.languageHelp")}</small>
        </div>
        <div className="btn-row">
          <button type="button" className="btn btn-ghost" onClick={session.signOut}>
            {t("auth.signOut")}
          </button>
          <button type="submit" className="btn btn-primary" disabled={saving || name.trim() === user.name}>
            {saving ? t("common.saving") : t("common.saveChanges")}
          </button>
        </div>
      </form>

      <section className="section" aria-labelledby="books-title">
        <h2 id="books-title">{t("settings.booksTitle")}</h2>
        <ul className="acc-list">
          <li>
            <Link to="/settings/books" className="acc-row">
              <span className="acc-text">
                <span className="acc-name">{t("nav.books")}</span>
                <span className="acc-type">{t("books.count", { count: books.length, max: session.maxBooks })}</span>
              </span>
              <span className="acc-arrow">
                <ChevronRightIcon />
              </span>
            </Link>
          </li>
          <li>
            <Link to="/settings/family" className="acc-row">
              <span className="acc-text">
                <span className="acc-name">{t("nav.family")}</span>
                <span className="acc-type">{t("family.summary", { book: book.name, count: book.member_count })}</span>
              </span>
              <span className="acc-arrow">
                <ChevronRightIcon />
              </span>
            </Link>
          </li>
        </ul>
      </section>

      <p className="callout">{t("settings.forBook", { book: book.name })}</p>

      <section className="card" aria-labelledby="voice-title">
        <h2 id="voice-title">{t("settings.voice")}</h2>
        <label className="check">
          <input type="checkbox" checked={autoListen} onChange={toggleAutoListen} aria-describedby="auto-listen-help" />
          {t("settings.autoListen")}
        </label>
        <p id="auto-listen-help" className="muted small">
          {t("settings.autoListenHelp")}
        </p>
      </section>

      {/* Only in browsers whose own speech recognition is skipped or broken (Firefox + Tamil, Brave). */}
      {needsRecording(lang) && (
        <section className="card" aria-labelledby="stt-title">
          <h2 id="stt-title">{t("settings.listening")}</h2>
          <p className="muted small">{t("settings.listeningHelp")}</p>
          <div className="seg" role="group" aria-labelledby="stt-title">
            <button type="button" aria-pressed={stt === "auto"} onClick={() => chooseStt("auto")}>
              {t("settings.sttAuto")}
            </button>
            <button type="button" aria-pressed={stt === "local"} onClick={() => chooseStt("local")}>
              {t("settings.sttLocal")}
            </button>
            <button type="button" aria-pressed={stt === "server"} disabled={!serverOk} onClick={() => chooseStt("server")}>
              {t("settings.sttServer")}
            </button>
          </div>
          <p className="muted small">
            {t(stt === "server" ? "settings.sttServerHelp" : stt === "local" ? "settings.sttLocalHelp" : "settings.sttAutoHelp")}
          </p>
          {stt === "local" && fellBack && (
            <p className="small vcard-warn">{t("settings.whisperFellBack", { reason: fellBack })}</p>
          )}
          <p>
            <button type="button" className="chip" onClick={playLast}>
              {t("settings.playLast")}
            </button>{" "}
            {lastInfo && <span className="muted small">{lastInfo}</span>}
          </p>
        </section>
      )}

      <section className="card" aria-labelledby="usage-title">
        <h2 id="usage-title">{t("settings.usageLog")}</h2>
        <p className="muted small">{t("usage.help")}</p>
        <UsageLog />
      </section>

      <section className="section" aria-labelledby="more-title">
        <h2 id="more-title">{t("settings.more")}</h2>
        <ul className="acc-list">
          {COMING_SOON.map((key) => (
            <li key={key} className="acc-row soon">
              <span className="acc-text">
                <span className="acc-name">{t(key)}</span>
              </span>
              <span className="badge">{t("common.comingSoon")}</span>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
