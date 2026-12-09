import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Navigate, useLocation } from "react-router-dom";
import { requestOtp, verifyOtp } from "../api/index.js";
import Logo from "../assets/svgs/logo.svg?react";
import Alert from "../components/Alert.jsx";
import Required from "../components/Required.jsx";
import { LANGUAGES } from "../i18n/index.js";
import { deviceSettings, useSession } from "../session/SessionContext.jsx";
import { errorMessage } from "../utils/errors.js";

const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

// Sign up and sign in are one flow, in two steps:
//   1. email            -> the server sends a 6-digit code to it
//   2. code (+ name the first time)  -> signed in, and it stays signed in
// When the server has no email set up, the code can't be sent: the server hands
// it back and it is shown here, so a fresh copy of the app still works.
export default function Login() {
  const { t, i18n } = useTranslation();
  const session = useSession();
  const location = useLocation();

  const [step, setStep] = useState("email");
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [sent, setSent] = useState(null); // { delivery, is_new, code? } from the server
  const [errors, setErrors] = useState({});
  const [failure, setFailure] = useState("");
  const [busy, setBusy] = useState(false);
  // Seconds until another code can be asked for THE SAME email (the server allows one
  // every 30 s per address). Only the second screen shows it, on "Send a new code".
  const [wait, setWait] = useState(0);
  const [sentTo, setSentTo] = useState(""); // the address the last code went to

  const emailRef = useRef(null);
  const codeRef = useRef(null);
  const nameRef = useRef(null);

  useEffect(() => {
    if (wait <= 0) return undefined;
    const timer = setTimeout(() => setWait((s) => s - 1), 1000);
    return () => clearTimeout(timer);
  }, [wait]);

  useEffect(() => {
    if (step === "code") (sent?.is_new ? nameRef : codeRef).current?.focus();
  }, [step, sent]);

  if (session.status === "ready") {
    // back to where they were going, keeping that screen's own state (e.g. the voice panel)
    const from = location.state?.from;
    return <Navigate to={from ? { pathname: from.pathname, search: from.search } : "/"} state={from?.state ?? null} replace />;
  }

  const errorList = [errors.email, errors.name, errors.code, failure].filter(Boolean);
  const clear = (field) => {
    setFailure("");
    setErrors((current) => (current[field] ? { ...current, [field]: undefined } : current));
  };

  async function sendCode(event) {
    event?.preventDefault();
    setFailure("");
    const address = email.trim();
    if (!EMAIL.test(address)) {
      setErrors({ email: t("auth.needEmail") });
      emailRef.current?.focus();
      return;
    }
    setErrors({});
    // Back from "Change email" with the same address, and its code is still fresh:
    // no new code is needed, the one already sent still works.
    if (step === "email" && sent && address.toLowerCase() === sentTo && wait > 0) {
      setStep("code");
      return;
    }
    setBusy(true);
    try {
      const result = await requestOtp(address);
      setSent(result);
      setSentTo(address.toLowerCase());
      setCode("");
      setStep("code");
      setWait(30);
    } catch (error) {
      if (error.code === "otp_wait") setWait(error.data?.wait ?? 30);
      setFailure(errorMessage(error, "auth.sendFailed"));
    } finally {
      setBusy(false);
    }
  }

  async function signIn(event) {
    event.preventDefault();
    setFailure("");
    const found = {};
    if (sent?.is_new && !name.trim()) found.name = t("auth.needName");
    if (!/^\d{6}$/.test(code.trim())) found.code = t("auth.needCode");
    setErrors(found);
    if (found.name) nameRef.current?.focus();
    else if (found.code) codeRef.current?.focus();
    if (Object.keys(found).length) return;

    setBusy(true);
    try {
      const me = await verifyOtp({ email: email.trim(), code: code.trim(), name: name.trim(), settings: deviceSettings() });
      session.accept(me); // the guard above then leaves this screen
    } catch (error) {
      if (error.code === "name_required") {
        setSent((s) => ({ ...s, is_new: true }));
        setErrors({ name: t("auth.needName") });
      } else if (error.field === "code" || error.code?.startsWith("otp_")) {
        setErrors({ code: errorMessage(error, "auth.codeWrong") });
        codeRef.current?.focus();
      } else {
        setFailure(errorMessage(error, "auth.signInFailed"));
      }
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

        <h1>{step === "email" ? t("auth.title") : t("auth.codeTitle")}</h1>
        <p className="muted">
          {step === "email"
            ? t("auth.intro")
            : t(sent?.delivery === "screen" ? "auth.codeIntroScreen" : "auth.codeIntro", { email: email.trim() })}
        </p>

        {errorList.length > 0 && (
          <Alert kind="error" onClose={() => { setErrors({}); setFailure(""); }}>
            <ul>
              {errorList.map((message) => (
                <li key={message}>{message}</li>
              ))}
            </ul>
          </Alert>
        )}

        {step === "email" ? (
          <form className="form" noValidate onSubmit={sendCode}>
            <div className="field">
              <label htmlFor="l-email">
                {t("auth.email")} <Required />
              </label>
              <input
                id="l-email"
                ref={emailRef}
                className={errors.email ? "text-in invalid" : "text-in"}
                type="email"
                inputMode="email"
                autoComplete="email"
                autoFocus
                placeholder="name@example.com"
                value={email}
                aria-required="true"
                aria-invalid={Boolean(errors.email)}
                onChange={(e) => {
                  setEmail(e.target.value);
                  clear("email");
                }}
              />
            </div>
            {/* never blocked by the wait: that is about the previous address, and is shown on the next screen */}
            <button type="submit" className="btn btn-primary" disabled={busy}>
              {busy ? t("auth.sending") : t("auth.sendCode")}
            </button>
          </form>
        ) : (
          <form className="form" noValidate onSubmit={signIn}>
            {sent?.delivery === "screen" && (
              <div className="callout" role="status">
                <strong className="otp-code">{sent.code}</strong>
                <span>{t("auth.onScreen")}</span>
              </div>
            )}

            {sent?.is_new && (
              <div className="field">
                <label htmlFor="l-name">
                  {t("auth.name")} <Required />
                </label>
                <input
                  id="l-name"
                  ref={nameRef}
                  className={errors.name ? "text-in invalid" : "text-in"}
                  type="text"
                  autoComplete="name"
                  maxLength={60}
                  value={name}
                  aria-required="true"
                  aria-invalid={Boolean(errors.name)}
                  aria-describedby="l-name-hint"
                  onChange={(e) => {
                    setName(e.target.value);
                    clear("name");
                  }}
                />
                <small id="l-name-hint">{t("auth.nameHint")}</small>
              </div>
            )}

            <div className="field">
              <label htmlFor="l-code">
                {t("auth.code")} <Required />
              </label>
              <input
                id="l-code"
                ref={codeRef}
                className={errors.code ? "text-in otp-in invalid" : "text-in otp-in"}
                type="text"
                inputMode="numeric"
                autoComplete="one-time-code"
                maxLength={6}
                value={code}
                aria-required="true"
                aria-invalid={Boolean(errors.code)}
                onChange={(e) => {
                  setCode(e.target.value.replace(/\D/g, ""));
                  clear("code");
                }}
              />
            </div>

            <button type="submit" className="btn btn-primary" disabled={busy}>
              {busy ? t("auth.signingIn") : sent?.is_new ? t("auth.createAccount") : t("auth.signIn")}
            </button>
            <div className="btn-row">
              <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => { setStep("email"); setErrors({}); setFailure(""); }}>
                {t("auth.changeEmail")}
              </button>
              <button type="button" className="btn btn-ghost" disabled={busy || wait > 0} onClick={() => sendCode()}>
                {wait > 0 ? t("auth.resendIn", { seconds: wait }) : t("auth.resend")}
              </button>
            </div>
          </form>
        )}

        <div className="seg seg-small auth-lang" role="group" aria-label={t("settings.language")}>
          {LANGUAGES.map(({ code: lang, label }) => (
            <button key={lang} type="button" lang={lang} aria-pressed={i18n.language === lang} onClick={() => i18n.changeLanguage(lang)}>
              {label}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
