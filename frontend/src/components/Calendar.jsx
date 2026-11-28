import { useEffect, useRef, useState } from "react";
import ChevronLeftIcon from "../assets/svgs/chevron-left.svg?react";
import ChevronRightIcon from "../assets/svgs/chevron-right.svg?react";
import { addDays, formatDateLong, formatMonth, fromISO, toISO, todayISO } from "../utils/date.js";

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

// The month grid shared by DatePicker and RangeCalendar.
//   initial    the day that has keyboard focus when it opens (also picks the month shown)
//   max        days after it can't be chosen
//   onPick     called with the "YYYY-MM-DD" of the day pressed
//   dayClass   extra class names for a day ("selected", "in-range", ...)
//   isPressed  whether a day counts as chosen, for screen readers
//   children   shown under the grid (hints, shortcut buttons)
// Keys: arrows move by a day or a week, Enter or Space choose.
export default function Calendar({ label, initial, max, onPick, dayClass = () => "", isPressed = () => false, children }) {
  const [focused, setFocused] = useState(initial);
  const calRef = useRef(null);
  const gridRef = useRef(null);
  const moveFocus = useRef(true); // true when the focused day should take keyboard focus

  // on a short screen the calendar can open below the fold: bring it into view
  useEffect(() => {
    calRef.current?.scrollIntoView({ block: "nearest" });
  }, []);

  useEffect(() => {
    if (moveFocus.current) {
      gridRef.current?.querySelector(`[data-date="${focused}"]`)?.focus();
      moveFocus.current = false;
    }
  }, [focused]);

  const today = todayISO();
  const view = fromISO(focused);
  const year = view.getFullYear();
  const month = view.getMonth();
  const canGoNext = !max || toISO(new Date(year, month + 1, 1)) <= max;

  function clamp(iso) {
    return max && iso > max ? max : iso;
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
    <div className="cal" ref={calRef} role="dialog" aria-label={label}>
      <div className="cal-head">
        <button type="button" className="cal-nav" aria-label="Previous month" onClick={() => stepMonth(-1)}>
          <ChevronLeftIcon />
        </button>
        <strong aria-live="polite">{formatMonth(year, month)}</strong>
        <button type="button" className="cal-nav" aria-label="Next month" disabled={!canGoNext} onClick={() => stepMonth(1)}>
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
              className={`cal-day${iso === today ? " today" : ""} ${dayClass(iso)}`}
              aria-label={formatDateLong(iso)}
              aria-pressed={isPressed(iso)}
              disabled={Boolean(max) && iso > max}
              tabIndex={iso === focused ? 0 : -1}
              onClick={() => onPick(iso)}
            >
              {Number(iso.slice(8))}
            </button>
          ) : (
            <span key={`blank-${index}`} />
          )
        )}
      </div>

      {children}
    </div>
  );
}
