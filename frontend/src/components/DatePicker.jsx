import { useCallback, useRef, useState } from "react";
import CalendarIcon from "../assets/svgs/calendar.svg?react";
import ChevronDownIcon from "../assets/svgs/chevron-down.svg?react";
import useClickOutside from "../hooks/useClickOutside.js";
import { formatDate, todayISO } from "../utils/date.js";
import Calendar from "./Calendar.jsx";

// Custom date picker. Replaces the browser's <input type="date">.
// value and max are "YYYY-MM-DD"; days after max can't be chosen.
// Escape closes the calendar.
export default function DatePicker({ id, labelId, value, onChange, max }) {
  const [open, setOpen] = useState(false);
  const wrapRef = useRef(null);
  const buttonRef = useRef(null);

  const close = useCallback(() => setOpen(false), []);
  useClickOutside(wrapRef, open, close);

  const today = todayISO();

  function closeAndReturn() {
    setOpen(false);
    buttonRef.current?.focus();
  }

  function choose(iso) {
    onChange(iso);
    closeAndReturn();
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
        onClick={() => setOpen((o) => !o)}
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
        <Calendar
          label="Choose a date"
          initial={value}
          max={max}
          onPick={choose}
          dayClass={(iso) => (iso === value ? "selected" : "")}
          isPressed={(iso) => iso === value}
        >
          {value !== today && (
            <button type="button" className="cal-today" onClick={() => choose(today)}>
              Today
            </button>
          )}
        </Calendar>
      )}
    </div>
  );
}
