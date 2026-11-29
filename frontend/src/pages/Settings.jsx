import { useState } from "react";
import { useTranslation } from "react-i18next";
import UsageLog from "../components/UsageLog.jsx";
import { LANGUAGES } from "../i18n/index.js";
import { getAutoListen, setAutoListen } from "../utils/prefs.js";

// Settings that are planned but not built yet. (Voice settings live in the voice panel itself.)
const COMING_SOON = ["settings.categories", "settings.profile"];

export default function Settings() {
  const { t, i18n } = useTranslation();
  const [autoListen, setAuto] = useState(getAutoListen);

  function toggleAutoListen(event) {
    setAuto(event.target.checked);
    setAutoListen(event.target.checked);
  }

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
