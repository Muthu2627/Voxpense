// Dates travel as "YYYY-MM-DD" strings, always in the user's own time zone
// (Date.toISOString would shift them to UTC).

const pad = (n) => String(n).padStart(2, "0");

export function toISO(date) {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

export function fromISO(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d);
}

export function todayISO() {
  return toISO(new Date());
}

export function addDays(iso, days) {
  const d = fromISO(iso);
  d.setDate(d.getDate() + days);
  return toISO(d);
}

// "28 Nov 2026"
export function formatDate(iso) {
  return new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric" }).format(fromISO(iso));
}

// "Saturday, 28 November 2026" — read out by screen readers for each day
export function formatDateLong(iso) {
  return new Intl.DateTimeFormat("en-IN", { weekday: "long", day: "numeric", month: "long", year: "numeric" }).format(
    fromISO(iso)
  );
}

// "November 2026"
export function formatMonth(year, month) {
  return new Intl.DateTimeFormat("en-IN", { month: "long", year: "numeric" }).format(new Date(year, month, 1));
}

// "Today · 28 Nov", "Yesterday · 27 Nov", or "Fri, 20 Nov" — headings in day-grouped lists
export function formatDayHeading(iso) {
  const short = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short" }).format(fromISO(iso));
  const today = todayISO();
  if (iso === today) return `Today · ${short}`;
  if (iso === addDays(today, -1)) return `Yesterday · ${short}`;
  return new Intl.DateTimeFormat("en-IN", { weekday: "short", day: "numeric", month: "short" }).format(fromISO(iso));
}

// "1 Nov 2026 – 28 Nov 2026", or one date when both ends are the same
export function formatRange(from, to) {
  return from === to ? formatDate(from) : `${formatDate(from)} – ${formatDate(to)}`;
}

// Weeks start on Monday.
function startOfWeek(iso) {
  return addDays(iso, -((fromISO(iso).getDay() + 6) % 7));
}

// Periods offered in the Entries filter.
export const PERIODS = [
  { value: "week", label: "This week" },
  { value: "prevWeek", label: "Previous week" },
  { value: "month", label: "This month" },
  { value: "prevMonth", label: "Previous month" },
  { value: "all", label: "All" },
  { value: "custom", label: "Custom dates" },
];

/**
 * The first and last day of a period, as { from, to }.
 * "all" has no limits (both null); "custom" uses the from/to passed in,
 * swapped if they were entered the wrong way round.
 */
export function periodRange(period, custom = {}) {
  const today = todayISO();
  const now = fromISO(today);
  switch (period) {
    case "week":
      return { from: startOfWeek(today), to: today };
    case "prevWeek": {
      const monday = startOfWeek(today);
      return { from: addDays(monday, -7), to: addDays(monday, -1) };
    }
    case "month":
      return { from: toISO(new Date(now.getFullYear(), now.getMonth(), 1)), to: today };
    case "prevMonth":
      return {
        from: toISO(new Date(now.getFullYear(), now.getMonth() - 1, 1)),
        to: toISO(new Date(now.getFullYear(), now.getMonth(), 0)),
      };
    case "custom": {
      const { from, to } = custom;
      return from <= to ? { from, to } : { from: to, to: from };
    }
    default:
      return { from: null, to: null };
  }
}
