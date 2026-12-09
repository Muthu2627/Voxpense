import i18n from "../i18n/index.js";

// The message to show for a failed API call. Codes the app knows get its own
// wording (in the app language); anything else falls back to `fallbackKey`.
// A server that can't be reached always says so, whatever the screen.
const KNOWN = {
  network_error: "errors.offline",
  duplicate_name: "accountForm.nameTaken",
  default_required: "accountForm.defaultLocked",
  last_account: "accountForm.keepOne",
  reset_disabled: "sample.disabled",
  // signing in
  auth_required: "errors.signedOut",
  otp_invalid: "auth.codeWrong",
  otp_expired: "auth.codeExpired",
  otp_too_many: "auth.tooMany",
  email_failed: "auth.emailFailed",
  // books, roles and sharing
  forbidden: "errors.forbidden",
  not_your_entry: "entry.notYours",
  not_member: "errors.notMember",
  book_limit: "books.limit",
  last_book: "books.lastBook",
  already_member: "books.already",
  invite_invalid: "join.invalid",
  invite_expired: "join.expired",
  last_owner: "family.lastOwner",
  // transfers and loans
  same_account: "transfer.sameAccount",
  loan_interest: "loans.interestEntry",
  loan_has_repayments: "loans.fixed",
  not_latest: "loans.notLatest",
  future_date: "loans.futureDate",
  due_before_start: "loans.dueBeforeStart",
  date_too_early: "loans.dateTooEarly",
};

export function errorMessage(error, fallbackKey) {
  // An entry that would take cash / bank below zero, or a credit card above zero.
  if (error?.code === "not_enough_balance" || error?.code === "more_than_due") {
    const amount = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 }).format(Math.abs(error.data?.balance ?? 0));
    return error.code === "not_enough_balance"
      ? i18n.t("entry.notEnough", { balance: error.data?.balance > 0 ? amount : "0" })
      : i18n.t("entry.moreThanDue", { due: amount });
  }
  if (error?.code === "more_than_outstanding") {
    const due = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 }).format(error.data?.total_due ?? 0);
    return i18n.t("loans.moreThanOwed", { amount: due });
  }
  if (error?.code === "otp_wait") return i18n.t("auth.wait", { seconds: error.data?.wait ?? 30 });
  if (error?.code === "otp_limit") return i18n.t("auth.codeLimit", { count: error.data?.minutes ?? 60 });
  if (error?.code === "account_in_use") {
    const count = error.data?.entry_count ?? 0;
    return count === 1 ? i18n.t("accountForm.inUseOne") : i18n.t("accountForm.inUseMany", { count });
  }
  const key = KNOWN[error?.code];
  return i18n.t(key ?? fallbackKey);
}
