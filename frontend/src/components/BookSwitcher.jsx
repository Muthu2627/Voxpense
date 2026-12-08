import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import { useSession } from "../session/SessionContext.jsx";
import Dropdown from "./Dropdown.jsx";

const MANAGE = "__manage";

// Which book is open, and a way to open another. Every screen shows the open
// book's data, so changing it here rebuilds the screen behind.
//   compact  the small version in the phone's top bar
export default function BookSwitcher({ id, compact = false }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { books, book, switchBook } = useSession();

  const options = [
    ...books.map((b) => ({
      value: String(b.id),
      label: b.name,
      badge: b.role === "OWNER" ? undefined : t(`roles.${b.role}`),
    })),
    { value: MANAGE, label: t("books.manage") },
  ];

  function choose(value) {
    if (value === MANAGE) navigate("/settings/books");
    else switchBook(Number(value));
  }

  return (
    <div className={compact ? "book-switch compact" : "book-switch"}>
      <span id={`${id}-label`} className={compact ? "sr-only" : "book-switch-label"}>
        {t("books.book")}
      </span>
      <Dropdown id={id} labelId={`${id}-label`} value={String(book.id)} options={options} onChange={choose} />
    </div>
  );
}
