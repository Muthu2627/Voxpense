import i18n from "../i18n/index.js";

// "2% a month" / "12% a year"; "" when the loan has no interest
export function rateText(loan) {
  if (!loan.rate) return "";
  return i18n.t(loan.rate_period === "YEAR" ? "loans.ratePerYear" : "loans.ratePerMonth", { rate: loan.rate });
}

// Lent money is to come back (green); borrowed money is to be given back (red).
export const isLent = (loan) => loan.direction === "LENT";
