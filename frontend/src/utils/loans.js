import i18n from "../i18n/index.js";

// "2% a month · simple" / "12% a year · compound"; "No interest" when there is none
export function rateText(loan, { withKind = true } = {}) {
  if (!loan.rate) return i18n.t("loans.noInterest");
  const rate = i18n.t(loan.rate_period === "YEAR" ? "loans.ratePerYear" : "loans.ratePerMonth", { rate: loan.rate });
  if (!withKind) return rate;
  return `${rate} · ${i18n.t(loan.interest_kind === "COMPOUND" ? "loans.compound" : "loans.simple")}`;
}

// Lent money is to come back (green); borrowed money is to be given back (red).
export const isLent = (loan) => loan.direction === "LENT";

// "Settled" / "Written off" for a closed loan
export function closedText(loan) {
  return i18n.t(loan.close_kind === "WRITTEN_OFF" ? "loans.writtenOff" : "loans.settled");
}
