// Mobile numbers, the way the server keeps them: "+919876543210".
// People type them every which way ("98765 43210", "098765-43210", "+91 98765 43210");
// cleanPhone() turns all of those into one form, and formatPhone() shows it readably.
// Indian numbers only for now (the server refuses other country codes too).

const COUNTRY = "91";

/** "+919876543210" for any usual way of writing an Indian mobile, or null when it isn't one. */
export function cleanPhone(raw) {
  let digits = String(raw ?? "").replace(/[\s().-]/g, "");
  if (digits.startsWith("00")) digits = `+${digits.slice(2)}`;
  if (digits.startsWith("+")) {
    if (!digits.startsWith(`+${COUNTRY}`)) return null;
    digits = digits.slice(COUNTRY.length + 1);
  } else if (/^\d+$/.test(digits)) {
    digits = digits.replace(/^0+/, "");
    if (digits.length === 12 && digits.startsWith(COUNTRY)) digits = digits.slice(COUNTRY.length);
  }
  return /^[6-9]\d{9}$/.test(digits) ? `+${COUNTRY}${digits}` : null;
}

/** "+919876543210" -> "+91 98765 43210". Anything else is shown as it is. */
export function formatPhone(phone) {
  if (!phone) return "";
  if (phone.startsWith(`+${COUNTRY}`) && phone.length === 13) return `+${COUNTRY} ${phone.slice(3, 8)} ${phone.slice(8)}`;
  return phone;
}

/** What a number box may contain while typing: digits, spaces and a leading +. */
export function typedPhone(value) {
  return value.replace(/[^\d\s+]/g, "").replace(/(?!^)\+/g, "");
}
