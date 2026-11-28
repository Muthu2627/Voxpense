// Money helpers shared by the forms and lists.

const inr = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  trailingZeroDisplay: "stripIfInteger", // ₹6,200 but ₹125.50
});

// 150000 -> "₹1,50,000"
export function formatINR(amount) {
  return inr.format(amount);
}

// Keep only digits and one decimal point with at most two decimals.
// With allowNegative, one minus sign at the start is kept too.
export function cleanAmount(text, { allowNegative = false } = {}) {
  const sign = allowNegative && text.trim().startsWith("-") ? "-" : "";
  const [whole, ...rest] = text.replace(/[^\d.]/g, "").split(".");
  return sign + (rest.length ? `${whole}.${rest.join("").slice(0, 2)}` : whole);
}
