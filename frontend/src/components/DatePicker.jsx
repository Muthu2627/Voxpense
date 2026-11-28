import { useCallback, useEffect, useRef, useState } from "react";
import CalendarIcon from "../assets/svgs/calendar.svg?react";
import ChevronDownIcon from "../assets/svgs/chevron-down.svg?react";
import ChevronLeftIcon from "../assets/svgs/chevron-left.svg?react";
import ChevronRightIcon from "../assets/svgs/chevron-right.svg?react";
import useClickOutside from "../hooks/useClickOutside.js";
import { addDays, formatDate, formatDateLong, formatMonth, fromISO, toISO, todayISO } from "../utils/date.js";

const WEEKDAYS = [
  ["S", "Sunday"],
  ["M", "Monday"],
  ["T", "Tuesday"],
  ["W", "Wednesday"],
  ["T", "Thursday"],
  ["F", "Friday"],
  ["S", "Saturday"],
];

// All the day cells for one month, with empty cells before the 1st so the
// first day lands under its weekday.
function monthCells(year, month) {
  const lead = new Date(year, month, 1).getDay();
  const days = new Date(year, month + 1, 0).getDate();
  return [
    ...Array(lead).fill(null),
    ...Array.from({ length: days }, (_, i) => toISO(new Date(year, month, i + 1))),
  ];
}

// Custom date picker. Replaces the browser's <input type="date">.
// value and max are "YYYY-MM-DD"; days after max can't be chosen.
// Keys in the calendar: arrows move by a day or a week, Enter or Space choose,
// Escape closes.
export default function DatePicker({ id, labelId, value, onChange, max }) {
  const [open, setOpen] = useState(false);
  const [focused, setFocused] = useState(value); // the day the keyboard is on; also decides the month shown
  const wrapRef = useRef(null);
  const buttonRef = useRef(null);
  const calRef = useRef(null);
  const gridRef = useRef(null);
  const moveFocus = useRef(false); // true when the focused day should take keyboard focus

  const close = useCallback(() => setOpen(false), []);
  useClickOutside(wrapRef, open, close);

  // on a short screen the calendar can open below the fold: bring it into view
  useEffect(() => {
    if (open) calRef.current?.scrollIntoView({ block: "nearest" });
  }, [open]);

  useEffect(() => {
    if (open && moveFocus.current) {
      gridRef.current?.querySelector(`[data-date="${focused}"]`)?.focus();
      moveFocus.current = false;
    }
  }, [open, focused]);

  const today = todayISO();
  const view = fromISO(focused);
  const year = view.getFullYear();
  const month = view.getMonth();
  const nextMonthStart = toISO(new Date(year, month + 1, 1));
  const canGoNext = !max || nextMonthStart <= max;

  function clamp(iso) {
    return max && iso > max ? max : iso;
  }

  function toggle() {
    if (open) return setOpen(false);
    setFocused(value);
    moveFocus.current = true;
    setOpen(true);
  }

  function closeAndReturn() {
    setOpen(false);
    buttonRef.current?.focus();
  }

  function choose(iso) {
    onChange(iso);
    closeAndReturn();
  }

  // Step a whole month, keeping the day number where the month has it.
  function stepMonth(step) {
    const lastDay = new Date(year, month + step + 1, 0).getDate();
    setFocused(clamp(toISO(new Date(year, month + step, Math.min(view.getDate(), lastDay)))));
  }

  function handleGridKeyDown(event) {
    const steps = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };
    if (event.key in steps) {
      event.preventDefault();
      moveFocus.current = true;
      setFocused(clamp(addDays(focused, steps[event.key])));
    }
  }

  return (
    <div
      className="dropdown"
      ref={wrapRef}
      onKeyDown={(e) => {
        if (open && e.key === "Escape") closeAndReturn();
      }}
    >
      <button
        type="button"
        id={id}
        ref={buttonRef}
        className="dropdown-btn"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-labelledby={`${labelId} ${id}-value`}
        onClick={toggle}
      >
        <span className="opt-ico">
          <CalendarIcon />
        </span>
        <span id={`${id}-value`} className="dropdown-value">
          {value === today ? `Today, ${formatDate(value)}` : formatDate(value)}
        </span>
        <span className="dropdown-arrow">
          <ChevronDownIcon />
        </span>
      </button>

      {open && (
        <div className="cal" ref={calRef} role="dialog" aria-label="Choose a date">
          <div className="cal-head">
            <button type="button" className="cal-nav" aria-label="Previous month" onClick={() => stepMonth(-1)}>
              <ChevronLeftIcon />
            </button>
            <strong aria-live="polite">{formatMonth(year, month)}</strong>
            <button
              type="button"
              className="cal-nav"
              aria-label="Next month"
              disabled={!canGoNext}
              onClick={() => stepMonth(1)}
            >
              <ChevronRightIcon />
            </button>
          </div>

          <div className="cal-grid cal-week" aria-hidden="true">
            {WEEKDAYS.map(([short, full]) => (
              <span key={full}>{short}</span>
            ))}
          </div>

          <div className="cal-grid" ref={gridRef} onKeyDown={handleGridKeyDown}>
            {monthCells(year, month).map((iso, index) =>
              iso ? (
                <button
                  key={iso}
                  type="button"
                  data-date={iso}
                  className={`cal-day${iso === value ? " selected" : ""}${iso === today ? " today" : ""}`}
                  aria-label={formatDateLong(iso)}
                  aria-pressed={iso === value}
                  disabled={Boolean(max) && iso > max}
                  tabIndex={iso === focused ? 0 : -1}
                  onClick={() => choose(iso)}
                >
                  {Number(iso.slice(8))}
                </button>
              ) : (
                <span key={`blank-${index}`} />
              )
            )}
          </div>

          {value !== today && (
            <button type="button" className="cal-today" onClick={() => choose(today)}>
              Today
            </button>
          )}
        </div>
      )}
    </div>
  );
}
