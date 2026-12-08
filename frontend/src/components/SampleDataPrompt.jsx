import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { getMeta, getTransactions, loadSampleData } from "../api/index.js";
import { errorMessage } from "../utils/errors.js";
import ConfirmDialog from "./ConfirmDialog.jsx";

// Offers the server's sample data while the book has nothing the user added.
// A new book always has the server's default Cash account and categories, so
// "nothing added" means no transactions and no account besides that one.
// Once the user adds an account or a transaction, it is never asked again.
// "Start empty" just closes it for now.
//   canLoad    false for someone who is not an Owner of the book: never asked
//   onLoaded   called after the sample data is in, so the screen can reload
//   onSettled  called once the prompt is out of the way: it was not needed,
//              or the user answered it
export default function SampleDataPrompt({ canLoad = true, onLoaded, onSettled }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    if (!canLoad) {
      onSettled?.(); // not this person's to decide: nothing to ask
      return undefined;
    }
    Promise.all([getMeta(), getTransactions({ period: "all", limit: 1 })])
      .then(([meta, { count }]) => {
        if (cancelled) return;
        if (count === 0 && meta.accounts.length <= 1) setOpen(true);
        else onSettled?.();
      })
      .catch(() => !cancelled && onSettled?.()); // the screen itself reports a server that can't be reached
    return () => {
      cancelled = true;
    };
  }, []);

  async function load() {
    setBusy(true);
    setError("");
    try {
      await loadSampleData();
      setOpen(false);
      onLoaded();
      onSettled?.();
    } catch (err) {
      setError(errorMessage(err, "sample.failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <ConfirmDialog
      open={open}
      title={t("sample.title")}
      tone="primary"
      confirmLabel={t("sample.load")}
      busyLabel={t("sample.loading")}
      cancelLabel={t("sample.empty")}
      busy={busy}
      error={error}
      onConfirm={load}
      onCancel={() => {
        setOpen(false);
        onSettled?.();
      }}
    >
      {t("sample.text")}
    </ConfirmDialog>
  );
}
