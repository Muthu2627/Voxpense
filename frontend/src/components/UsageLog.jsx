import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { getAiRequests } from "../api/index.js";
import { dateLocale } from "../i18n/index.js";
import "./UsageLog.css";

// Settings › Voice usage: a summary of every request to the assistant (what the
// pilot measures: accepted, accepted with changes, rejected, not understood...),
// the latest 10 requests in a small scrolling list, and "Phrases to improve":
// the exact words of every request that went wrong (not understood, unfinished,
// cancelled, corrected, undone), to copy or download and fix in the parser or prompt.

const SHOWN = 10;

const OUTCOME_TONE = {
  CONFIRMED: "good",
  ANSWERED: "good",
  EDITED: "warn",
  UNDONE: "warn",
  CANCELLED: "muted",
  PENDING: "muted",
  FAILED: "bad",
};

// Requests worth a look: the server keeps their words; ones that ended well have none.
function missed(r) {
  return Boolean(r.text) && (r.misses > 0 || ["FAILED", "PENDING", "CANCELLED", "EDITED", "UNDONE"].includes(r.outcome));
}

function download(rows) {
  const data = rows.map((r) => ({
    at: r.at, said: r.text.split("\n"), outcome: r.outcome, action: r.action, engine: r.engine, lang: r.lang,
    mode: r.mode, not_understood: r.misses, reply: r.reply,
  }));
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `voxpense-phrases-${new Date().toISOString().slice(0, 10)}.json`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function when(iso) {
  // The server sends UTC without a zone mark; read it as UTC.
  const d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : `${iso}Z`);
  return new Intl.DateTimeFormat(dateLocale(), { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }).format(d);
}

export default function UsageLog() {
  const { t } = useTranslation();
  const [rows, setRows] = useState(null);
  const [failed, setFailed] = useState(false);
  const [copied, setCopied] = useState(false);

  const load = useCallback(() => {
    setFailed(false);
    getAiRequests(500)
      .then(setRows)
      .catch(() => setFailed(true));
  }, []);

  useEffect(load, [load]);

  if (failed) return <p className="muted">{t("usage.loadFailed")}</p>;
  if (!rows) return <p className="muted">{t("common.loading")}</p>;
  if (!rows.length) return <p className="muted">{t("usage.empty")}</p>;

  const count = (outcome) => rows.filter((r) => r.outcome === outcome).length;
  const voice = rows.filter((r) => r.mode === "SPEECH").length;
  const timed = rows.filter((r) => r.latency_ms != null && r.engine !== "tap");
  const avgMs = timed.length ? Math.round(timed.reduce((sum, r) => sum + r.latency_ms, 0) / timed.length) : null;
  const pct = (n) => `${Math.round((n * 100) / rows.length)}%`;
  const misses = rows.filter(missed);

  async function copyAll() {
    const text = misses.map((r) => `${r.outcome}\t${r.engine}\t${r.text.replace(/\n/g, " → ")}`).join("\n");
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      download(misses);
    }
  }

  // Each outcome as a count and its share of all requests.
  const tiles = [
    ["CONFIRMED", "usage.accepted", "good"],
    ["EDITED", "usage.acceptedChanged", "warn"],
    ["CANCELLED", "usage.rejected", "muted"],
    ["UNDONE", "usage.undone", "warn"],
    ["ANSWERED", "usage.answered", "good"],
    ["FAILED", "usage.failed", "bad"],
    ["PENDING", "usage.unfinished", "muted"],
  ].map(([outcome, label, tone]) => ({ label: t(label), value: count(outcome), share: pct(count(outcome)), tone }));

  return (
    <div className="usage">
      <p className="usage-total">
        {t("usage.total", { count: rows.length, voice: pct(voice) })}
        {avgMs != null && ` · ${t("usage.avgReply", { s: (avgMs / 1000).toFixed(1) })}`}
      </p>
      <div className="usage-tiles">
        {tiles.map((tile) => (
          <div key={tile.label} className={`usage-tile tile-${tile.tone}`}>
            <strong>
              {tile.value} <small>{tile.share}</small>
            </strong>
            <span>{tile.label}</span>
          </div>
        ))}
      </div>

      <div className="usage-head">
        <h3>{t("usage.recent", { count: Math.min(SHOWN, rows.length) })}</h3>
        <button type="button" className="chip" onClick={load}>
          {t("usage.refresh")}
        </button>
      </div>

      <ul className="usage-list" tabIndex={0} aria-label={t("usage.recent", { count: Math.min(SHOWN, rows.length) })}>
        {rows.slice(0, SHOWN).map((r) => (
          <li key={r.id} className="usage-row">
            <div className="usage-main">
              <span className={`usage-outcome tone-${OUTCOME_TONE[r.outcome] ?? "muted"}`}>
                {t(`usage.outcome.${r.outcome}`, { defaultValue: r.outcome })}
              </span>
              <span className="usage-what">{t(`usage.action.${r.action ?? "unknown"}`, { defaultValue: r.action })}</span>
              <span className="usage-time">{when(r.at)}</span>
            </div>
            <div className="usage-meta">
              <span>{t(r.mode === "SPEECH" ? "usage.voice" : "usage.typed")}</span>
              <span>{t(`usage.lang.${r.lang}`, { defaultValue: r.lang })}</span>
              {r.followups > 0 && <span>{t("usage.followups", { count: r.followups })}</span>}
              <span>{t(`usage.engine.${r.engine}`, { defaultValue: r.engine })}</span>
              {r.latency_ms != null && r.engine !== "tap" && (
                <span>{t("usage.seconds", { s: (r.latency_ms / 1000).toFixed(1) })}</span>
              )}
            </div>
          </li>
        ))}
      </ul>

      <div className="usage-head">
        <h3>{t("usage.missedTitle", { count: misses.length })}</h3>
        {misses.length > 0 && (
          <span className="usage-actions">
            <button type="button" className="chip" onClick={copyAll}>
              {t(copied ? "usage.copied" : "usage.copy")}
            </button>
            <button type="button" className="chip" onClick={() => download(misses)}>
              {t("usage.download")}
            </button>
          </span>
        )}
      </div>
      <p className="muted small usage-help">{t("usage.missedHelp")}</p>
      {misses.length === 0 ? (
        <p className="muted">{t("usage.missedNone")}</p>
      ) : (
        <ul className="usage-list" tabIndex={0} aria-label={t("usage.missedTitle", { count: misses.length })}>
          {misses.map((r) => (
            <li key={r.id} className="usage-row">
              <div className="usage-main">
                <span className={`usage-outcome tone-${r.misses > 0 && r.outcome === "PENDING" ? "bad" : OUTCOME_TONE[r.outcome] ?? "muted"}`}>
                  {r.misses > 0 && r.outcome === "PENDING"
                    ? t("usage.notUnderstood")
                    : t(`usage.outcome.${r.outcome}`, { defaultValue: r.outcome })}
                </span>
                <span className="usage-time">{when(r.at)}</span>
              </div>
              <ol className="usage-said" lang={r.lang === "en" ? "en" : "ta"}>
                {r.text.split("\n").map((line, i) => (
                  <li key={i}>“{line}”</li>
                ))}
              </ol>
              {r.reply && <p className="usage-reply">{t("usage.voxSaid", { reply: r.reply })}</p>}
              <div className="usage-meta">
                <span>{t(r.mode === "SPEECH" ? "usage.voice" : "usage.typed")}</span>
                <span>{t(`usage.engine.${r.engine}`, { defaultValue: r.engine })}</span>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
