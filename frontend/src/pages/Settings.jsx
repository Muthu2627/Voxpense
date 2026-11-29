import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { getMeta } from "../api/index.js";
import UsageLog from "../components/UsageLog.jsx";
import { LANGUAGES } from "../i18n/index.js";
import { getAutoListen, setAutoListen } from "../utils/prefs.js";
import {
  needsRecording,
  setServerStt,
  setSttPreference,
  sttPreference,
  whisperFallbackReason,
} from "../voice/listen.js";
import { getLastRecording } from "../voice/record.js";

// Settings that are planned but not built yet. (Voice settings live in the voice panel itself.)
const COMING_SOON = ["settings.categories", "settings.profile"];

export default function Settings() {
  const { t, i18n } = useTranslation();
  const [autoListen, setAuto] = useState(getAutoListen);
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
    setAuto(event.target.checked);
    setAutoListen(event.target.checked);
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
      <section className="card" aria-labelledby="lang-title">
        <h2 id="lang-title">{t("settings.language")}</h2>
        <div className="seg" role="group" aria-labelledby="lang-title">
          {LANGUAGES.map(({ code, label }) => (
            <button
              key={code}
              type="button"
              lang={code} // each name is read out in its own language
              aria-pressed={i18n.language === code}
              onClick={() => i18n.changeLanguage(code)}
            >
              {label}
            </button>
          ))}
          <button type="button" lang="hi" disabled>
            {t("settings.hindi")} <span className="badge">{t("common.comingSoon")}</span>
          </button>
        </div>
        <p className="muted small">{t("settings.languageHelp")}</p>
      </section>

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
