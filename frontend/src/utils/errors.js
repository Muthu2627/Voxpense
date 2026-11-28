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
};

export function errorMessage(error, fallbackKey) {
  if (error?.code === "account_in_use") {
    const count = error.data?.entry_count ?? 0;
    return count === 1 ? i18n.t("accountForm.inUseOne") : i18n.t("accountForm.inUseMany", { count });
  }
  const key = KNOWN[error?.code];
  return i18n.t(key ?? fallbackKey);
}
