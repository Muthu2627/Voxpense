import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Navigate, useLocation } from "react-router-dom";
import { getAuthMethods, requestOtp, verifyOtp } from "../api/index.js";
import Logo from "../assets/svgs/logo.svg?react";
import Alert from "../components/Alert.jsx";
import Required from "../components/Required.jsx";
import { LANGUAGES } from "../i18n/index.js";
import { deviceSettings, useSession } from "../session/SessionContext.jsx";
import { errorMessage } from "../utils/errors.js";
import { cleanPhone, formatPhone, typedPhone } from "../utils/phone.js";

// Sign up and sign in are one flow, in two steps:
//   1. mobile number (the default) or email  -> the server texts / emails a 6-digit code
//   2. code (+ name the first time)  -> signed in, and it stays signed in
// GET /api/auth/methods says which of the two this server can send; a way it can't is
// not offered. When it can send neither, the code is handed back and shown here, so a
// fresh copy of the app still works.
const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

export default function Login() {
  const { t, i18n } = useTranslation();
  const session = useSession();
  const location = useLocation();

  const [step, setStep] = useState("who"); // "who" (number or email) | "code"
  const [method, setMethod] = useState("phone"); // "phone" | "email": which box is shown
  const [methods, setMethods] = useState(null); // from the server: what each way does, or "off"
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [sent, setSent] = useState(null); // { delivery, is_new, code? } from the server
  const [errors, setErrors] = useState({});
  const [failure, setFailure] = useState("");
  const [busy, setBusy] = useState(false);
  // Seconds until another code can be asked for THE SAME login (the server says how
  // long: 60 s by SMS, 30 s otherwise). Only the second screen shows it, on "Send a new code".
  const [wait, setWait] = useState(0);
  // Where the last code went: { phone: "+91..." } or { email }, as the server wants it back.
  const [sentTo, setSentTo] = useState(null);

  const phoneRef = useRef(null);
  const emailRef = useRef(null);
  const codeRef = useRef(null);
  const nameRef = useRef(null);

  useEffect(() => {
    let gone = false;
    getAuthMethods()
      .then((data) => {
        if (gone) return;
        setMethods(data);
        setMethod(data.default);
      })
      .catch(() => {}); // unreachable: the number box stays, and sending will say so
    return () => {
      gone = true;
    };
  }, []);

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

  const errorList = [errors.phone, errors.email, errors.name, errors.code, failure].filter(Boolean);
  const clear = (field) => {
    setFailure("");
    setErrors((current) => (current[field] ? { ...current, [field]: undefined } : current));
  };

  const other = method === "phone" ? "email" : "phone";
  const canSwitch = methods && methods[other] !== "off";
  const sentLabel = sentTo?.phone ? formatPhone(sentTo.phone) : sentTo?.email || "";

  /** { phone } or { email } from the box that is shown, or null after marking the error. */
  function whoTyped() {
    if (method === "phone") {
      const number = cleanPhone(phone);
      if (number) return { phone: number };
      setErrors({ phone: t("auth.needPhone") });
      phoneRef.current?.focus();
      return null;
    }
    const address = email.trim().toLowerCase();
    if (EMAIL.test(address)) return { email: address };
    setErrors({ email: t("auth.needEmail") });
    emailRef.current?.focus();
    return null;
  }

  async function sendCode(event) {
    event?.preventDefault();
    setFailure("");
    const who = step === "who" ? whoTyped() : sentTo; // "Send a new code" goes to the same place
    if (!who) return;
    setErrors({});
    // Back from "Change number" with the same login, and its code is still fresh:
    // no new code is needed, the one already sent still works.
    if (step === "who" && sent && sentTo && who.phone === sentTo.phone && who.email === sentTo.email && wait > 0) {
      setStep("code");
      return;
    }
    setBusy(true);
    try {
      const result = await requestOtp(who);
      setSent(result);
      setSentTo(who);
      setCode("");
      setStep("code");
      setWait(result.resend_in ?? 30);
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
      const me = await verifyOtp({ who: sentTo, code: code.trim(), name: name.trim(), settings: deviceSettings() });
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

        <h1>{step === "who" ? t("auth.title") : t("auth.codeTitle")}</h1>
        <p className="muted">
          {step === "who"
            ? t(method === "phone" ? "auth.intro" : "auth.introEmail")
            : t(
                sent?.delivery === "screen" ? "auth.codeIntroScreen" : sent?.delivery === "email" ? "auth.codeIntroEmail" : "auth.codeIntro",
                { to: sentLabel }
              )}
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

        {step === "who" ? (
          <form className="form" noValidate onSubmit={sendCode}>
            {method === "phone" ? (
              <div className="field">
                <label htmlFor="l-phone">
                  {t("auth.phone")} <Required />
                </label>
                {/* +91 is shown, not typed: the ten digits are all an elder has to key in */}
                <div className={errors.phone ? "tel-field invalid" : "tel-field"}>
                  <span className="tel-prefix" aria-hidden="true">
                    +91
                  </span>
                  <input
                    id="l-phone"
                    ref={phoneRef}
                    className="text-in tel-in"
                    type="tel"
                    inputMode="numeric"
                    autoComplete="tel-national"
                    autoFocus
                    placeholder="98765 43210"
                    maxLength={16}
                    value={phone}
                    aria-required="true"
                    aria-invalid={Boolean(errors.phone)}
                    aria-describedby="l-phone-hint"
                    onChange={(e) => {
                      setPhone(typedPhone(e.target.value));
                      clear("phone");
                    }}
                  />
                </div>
                <small id="l-phone-hint">{t("auth.phoneHint")}</small>
              </div>
            ) : (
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
            )}
            {/* never blocked by the wait: that is about the previous login, and is shown on the next screen */}
            <button type="submit" className="btn btn-primary" disabled={busy}>
              {busy ? t("auth.sending") : t("auth.sendCode")}
            </button>
            {canSwitch && (
              <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => { setMethod(other); setErrors({}); setFailure(""); }}>
                {t(other === "email" ? "auth.useEmail" : "auth.usePhone")}
              </button>
            )}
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
              <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => { setStep("who"); setErrors({}); setFailure(""); }}>
                {t(sentTo?.email ? "auth.changeEmail" : "auth.changePhone")}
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
