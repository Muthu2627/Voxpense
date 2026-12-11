import i18n from "../i18n/index.js";

// Account types, in the order they are offered in the account form.
//   owed        the balance is money the user owes (stored as a negative number)
//   comingSoon  listed but not available yet
//   loanFields  the account form shows the loan's own fields (pages/LoanForm.jsx) for it
export const ACCOUNT_TYPES = [
  { value: "CASH", label: "Cash" },
  { value: "BANK", label: "Bank" },
  { value: "DEBIT_CARD", label: "Debit card" },
  { value: "UPI", label: "UPI" },
  { value: "CREDIT_CARD", label: "Credit card", owed: true },
  { value: "OTHER", label: "Other" },
  { value: "LOAN", label: "Loan", owed: true, loanFields: true },
  { value: "INVESTMENT", label: "Investment", comingSoon: true },
];

const byValue = Object.fromEntries(ACCOUNT_TYPES.map((t) => [t.value, t]));

// The type's name in the app language, e.g. "Bank" or "வங்கி"
export function accountTypeName(type) {
  return i18n.t(`accountTypes.${type}`, { defaultValue: byValue[type]?.label ?? type });
}

// true for credit cards and loans, whose balance is shown as money due
export function isOwedType(type) {
  return Boolean(byValue[type]?.owed);
}

// An account's name, exactly as the user typed it (any language).
export function accountName(account) {
  return account?.name ?? "";
}

// "Canara Bank · Bank"; just "Cash" when the name and the type are the same
// (the name the user typed is kept as typed; the type is in the app language)

export function accountLabel(account) {
  const { type } = account;
  const name = accountName(account);
  const typeName = accountTypeName(type);
  const sameAsType = [typeName, byValue[type]?.label].includes(name);
  return sameAsType ? name : `${name} · ${typeName}`;
}

// Loans are accounts too (type LOAN). Their money moves only through the loan's own
// page or a transfer; the app adds their interest. Closed accounts (a settled or
// written-off loan) keep their history but are not offered as choices.
export const isLoanAccount = (account) => account?.type === "LOAN";
export const forEntries = (account) => !account.closed && !isLoanAccount(account); // entry form, voice
export const forTransfers = (account) => !account.closed;
