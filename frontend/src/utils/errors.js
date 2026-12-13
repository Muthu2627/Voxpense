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
  sms_failed: "auth.smsFailed",
  email_failed: "auth.emailFailed",
  method_unavailable: "auth.methodOff",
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
  auto_entry: "loans.autoEntry",
  loan_account: "loans.loanAccount",
  two_loans: "loans.twoLoans",
  loan_closed: "loans.closed",
  direction_mismatch: "loans.directionMismatch",
  need_account: "loans.needAccount",
  use_loans: "loans.useLoans",
  not_written_off: "loans.notWrittenOff",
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
  if (error?.code === "more_than_owed") {
    const owed = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 }).format(error.data?.owed ?? 0);
    const day = error.data?.date ? new Date(error.data.date + "T00:00").toLocaleDateString(i18n.language === "ta" ? "ta-IN" : "en-IN", { day: "numeric", month: "short", year: "numeric" }) : "";
    return i18n.t("loans.moreThanOwed", { amount: "₹" + owed, date: day });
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
