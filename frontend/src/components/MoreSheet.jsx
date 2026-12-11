import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";
import { NavLink, useLocation } from "react-router-dom";
import CloseIcon from "../assets/svgs/close.svg?react";

// Phone only: the sheet behind the "More" tab. It rises from the bottom with the
// money screens that have no tab of their own (Accounts, Loans).
//
// A <dialog> opened with showModal(): the page behind is dimmed, focus stays
// inside, Escape or a tap on the dimmed area closes it. Picking a screen
// navigates, and AppShell closes the sheet on the page change.
export default function MoreSheet({ open, items, onClose }) {
  const { t } = useTranslation();
  const ref = useRef(null);
  const { pathname } = useLocation();

  useEffect(() => {
    const dialog = ref.current;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  // Loans live under /accounts, so Accounts is lit only on its own pages.
  const isCurrent = (path) =>
    path === "/accounts"
      ? pathname === "/accounts" || /^\/accounts\/(new|\d+)/.test(pathname)
      : pathname === path || pathname.startsWith(`${path}/`);

  return (
    <dialog
      ref={ref}
      className="sheet"
      aria-labelledby="more-title"
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onClick={(event) => {
        if (event.target === ref.current) onClose();
      }}
    >
      <div className="sheet-body">
        <div className="sheet-head">
          <h2 id="more-title">{t("nav.moreTitle")}</h2>
          <button type="button" className="vp-close" onClick={onClose} aria-label={t("voice.close")}>
            <CloseIcon />
          </button>
        </div>
        <ul className="sheet-list">
          {items.map(({ id, path, label, title, hint, Icon }) => (
            <li key={id}>
              <NavLink
                to={path}
                className={`sheet-item${isCurrent(path) ? " current" : ""}`}
                aria-current={isCurrent(path) ? "page" : undefined}
                onClick={() => isCurrent(path) && onClose()}
              >
                <span className="sheet-ico">{Icon && <Icon />}</span>
                <span className="sheet-text">
                  <strong>{t(label ?? title)}</strong>
                  {hint && <small>{t(hint)}</small>}
                </span>
              </NavLink>
            </li>
          ))}
        </ul>
      </div>
    </dialog>
  );
}
