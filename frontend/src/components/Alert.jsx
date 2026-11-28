import CloseIcon from "../assets/svgs/close.svg?react";

// A message box: red for errors, green for success.
// Errors are announced to screen readers at once (role="alert"); success
// messages wait for a pause (role="status"). Pass onClose to show the close button.
export default function Alert({ kind = "error", onClose, children }) {
  return (
    <div className={`alert alert-${kind}`} role={kind === "error" ? "alert" : "status"}>
      <div className="alert-body">{children}</div>
      {onClose && (
        <button type="button" className="alert-close" aria-label="Close message" onClick={onClose}>
          <CloseIcon />
        </button>
      )}
    </div>
  );
}
