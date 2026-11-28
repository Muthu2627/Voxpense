import { useState } from "react";
import { useTranslation } from "react-i18next";
import { addDays, todayISO } from "../utils/date.js";
import Calendar from "./Calendar.jsx";

// Quick ranges offered under the calendar, counted back from today.
const SHORTCUT_DAYS = [7, 30, 90];

// A calendar for choosing a date range: the user taps the first day and then
// the last day, and the range is applied on the second tap.
//   from, to   the current range, "YYYY-MM-DD", shaded until a new one is started;
//              null when there is none yet (the calendar then opens on this month)
//   onApply    called with { from, to }, always in order
// It has no field of its own: the parent decides where it opens and when it closes.
export default function RangeCalendar({ from, to, max, onApply }) {
  const { t } = useTranslation();
  const [start, setStart] = useState(null); // first day tapped, while waiting for the last

  function apply(a, b) {
    onApply(a <= b ? { from: a, to: b } : { from: b, to: a });
  }

  function pick(iso) {
    if (!start) setStart(iso);
    else apply(start, iso);
  }

  // While picking, only the first day is marked; otherwise the current range is.
  function dayClass(iso) {
    if (start) return iso === start ? "selected" : "";
    if (!from || !to) return "";
    if (iso === from && iso === to) return "selected";
    if (iso === from) return "selected range-start";
    if (iso === to) return "selected range-end";
    if (iso > from && iso < to) return "in-range";
    return "";
  }

  const today = todayISO();

  return (
    <Calendar
      label={t("calendar.chooseRange")}
      initial={to ?? max ?? today}
      max={max}
      onPick={pick}
      dayClass={dayClass}
      isPressed={(iso) => (start ? iso === start : Boolean(from && to) && iso >= from && iso <= to)}
    >
      <p className="cal-hint" aria-live="polite">
        {start ? t("calendar.hintLast") : t("calendar.hintFirst")}
      </p>
      <div className="cal-shortcuts">
        {SHORTCUT_DAYS.map((days) => (
          <button key={days} type="button" className="chip" onClick={() => apply(addDays(today, -(days - 1)), today)}>
            {t("calendar.lastDays", { count: days })}
          </button>
        ))}
      </div>
    </Calendar>
  );
}
