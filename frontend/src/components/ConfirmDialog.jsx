import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";

// "Are you sure?" modal for actions that can't be undone.
//
// Built on the browser's <dialog>, opened with showModal(): the page behind is
// dimmed and can't be used, keyboard focus stays inside the modal, and Escape
// closes it. Focus starts on Cancel, so pressing Enter by accident is safe.
//
// While `busy` is true (the action is running) the modal can't be closed.
export default function ConfirmDialog({
  open,
  title,
  children,
  confirmLabel,
  busyLabel,
  cancelLabel,
  busy = false,
  tone = "danger", // "danger" (red, for deleting) or "primary" (blue)
  error = "", // shown above the buttons when the action failed
  onConfirm,
  onCancel,
}) {
  const { t } = useTranslation();
  const dialogRef = useRef(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  function cancel() {
    if (!busy) onCancel();
  }

  return (
    <dialog
      ref={dialogRef}
      className="modal"
      aria-labelledby="confirm-title"
      aria-describedby="confirm-text"
      // Escape key: close through our own state, not the browser's default
      onCancel={(event) => {
        event.preventDefault();
        cancel();
      }}
      // a press on the dimmed area lands on the <dialog> itself, not on its content
      onClick={(event) => {
        if (event.target === dialogRef.current) cancel();
      }}
    >
      <div className="modal-body">
        <h2 id="confirm-title">{title}</h2>
        <p id="confirm-text">{children}</p>
        {error && (
          <p className="err" role="alert">
            {error}
          </p>
        )}
        <div className="btn-row">
          <button type="button" className="btn btn-ghost" disabled={busy} onClick={cancel}>
            {cancelLabel ?? t("common.cancel")}
          </button>
          <button type="button" className={tone === "primary" ? "btn btn-primary" : "btn btn-danger-solid"} disabled={busy} onClick={onConfirm}>
            {busy ? (busyLabel ?? t("common.deleting")) : (confirmLabel ?? t("common.delete"))}
          </button>
        </div>
      </div>
    </dialog>
  );
}
