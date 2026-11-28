import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { getAiRequests } from "../api/index.js";
import { dateLocale } from "../i18n/index.js";
import "./UsageLog.css";

// Settings › Voice usage: a summary of every request to the assistant (what the
// pilot measures: accepted, accepted with changes, rejected, not understood...)
// and the latest 10 requests in a small scrolling list.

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

function when(iso) {
  // The server sends UTC without a zone mark; read it as UTC.
  const d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : `${iso}Z`);
  return new Intl.DateTimeFormat(dateLocale(), { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }).format(d);
}

export default function UsageLog() {
  const { t } = useTranslation();
  const [rows, setRows] = useState(null);
  const [failed, setFailed] = useState(false);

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
    </div>
  );
}
