import { forwardRef, useCallback, useEffect, useRef, useState } from "react";
import ChevronDownIcon from "../assets/svgs/chevron-down.svg?react";
import CheckIcon from "../assets/svgs/check.svg?react";
import { useTranslation } from "react-i18next";
import useClickOutside from "../hooks/useClickOutside.js";

// Custom dropdown with an icon per option. Replaces the browser's <select>.
//
// Follows the "select-only combobox" accessibility pattern: focus stays on the
// button, and the highlighted option is announced through aria-activedescendant.
// Keys: Up/Down/Home/End move, Enter or Space choose, Escape closes, and typing
// a letter jumps to the next option starting with it.
//
// options: [{ value, label, Icon, color, disabled, badge, group }]
//   disabled options are shown but can't be chosen; badge is a small note such as "Coming soon";
//   group puts a small heading ("Expense", "Income") above the first option of each group;
//   selectedLabel, if given, is shown in the field instead of label once the option is chosen
// Choosing the option that is already chosen calls onChange again, so a parent can
// react to it (the Entries period uses this to reopen its calendar).   labelId: id of the field's <label>
const Dropdown = forwardRef(function Dropdown(
  { id, labelId, value, onChange, options, placeholder, disabled = false, required = false, invalid = false },
  ref
) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1); // index of the highlighted option
  const wrapRef = useRef(null);
  const listRef = useRef(null);

  const selectedIndex = options.findIndex((o) => o.value === value);
  const selected = options[selectedIndex];

  const close = useCallback(() => setOpen(false), []);
  useClickOutside(wrapRef, open, close);

  // on a short screen the list can open below the fold: bring it into view
  useEffect(() => {
    if (open) listRef.current?.scrollIntoView({ block: "nearest" });
  }, [open]);

  // keep the highlighted option visible while moving with the keyboard
  useEffect(() => {
    if (open && active >= 0) document.getElementById(`${id}-opt-${active}`)?.scrollIntoView({ block: "nearest" });
  }, [open, active, id]);

  function openList() {
    if (disabled || !options.length) return;
    setActive(selectedIndex >= 0 ? selectedIndex : 0);
    setOpen(true);
  }

  function choose(index) {
    if (!options[index] || options[index].disabled) return;
    onChange(options[index].value);
    setOpen(false);
  }

  function handleKeyDown(event) {
    const { key } = event;

    if (!open) {
      if (["ArrowDown", "ArrowUp", "Enter", " "].includes(key)) {
        event.preventDefault();
        openList();
      }
      return;
    }

    const last = options.length - 1;
    if (key === "ArrowDown") setActive((i) => Math.min(i + 1, last));
    else if (key === "ArrowUp") setActive((i) => Math.max(i - 1, 0));
    else if (key === "Home") setActive(0);
    else if (key === "End") setActive(last);
    else if (key === "Enter" || key === " ") choose(active);
    else if (key === "Escape") setOpen(false);
    else if (key === "Tab") {
      setOpen(false);
      return; // let focus move on
    } else if (key.length === 1) {
      const letter = key.toLowerCase();
      const order = [...options.keys()].map((i) => (active + 1 + i) % options.length);
      const match = order.find((i) => options[i].label.toLowerCase().startsWith(letter));
      if (match !== undefined) setActive(match);
    } else return;

    event.preventDefault();
  }

  return (
    <div className="dropdown" ref={wrapRef}>
      <button
        type="button"
        id={id}
        ref={ref}
        className="dropdown-btn"
        role="combobox"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={`${id}-list`}
        aria-labelledby={`${labelId} ${id}-value`}
        aria-required={required}
        aria-invalid={invalid}
        aria-activedescendant={open && active >= 0 ? `${id}-opt-${active}` : undefined}
        disabled={disabled}
        onClick={() => (open ? setOpen(false) : openList())}
        onKeyDown={handleKeyDown}
      >
        {selected?.Icon && (
          <span className="opt-ico" style={{ "--ico": selected.color }}>
            <selected.Icon />
          </span>
        )}
        <span id={`${id}-value`} className={selected ? "dropdown-value" : "dropdown-value placeholder"}>
          {selected ? (selected.selectedLabel ?? selected.label) : (placeholder ?? t("common.choose"))}
        </span>
        <span className="dropdown-arrow">
          <ChevronDownIcon />
        </span>
      </button>

      {open && (
        <ul id={`${id}-list`} ref={listRef} className="dropdown-list" role="listbox" aria-labelledby={labelId}>
          {options.map((option, index) => [
            option.group && option.group !== options[index - 1]?.group && (
              <li key={`group-${option.group}`} className="dropdown-group" role="presentation" aria-hidden="true">
                {option.group}
              </li>
            ),
            <li
              key={option.value}
              id={`${id}-opt-${index}`}
              role="option"
              aria-selected={option.value === value}
              aria-disabled={option.disabled || undefined}
              className={`dropdown-opt${index === active ? " active" : ""}${option.disabled ? " disabled" : ""}`}
              // keep keyboard focus on the button while clicking an option
              onPointerDown={(e) => e.preventDefault()}
              onPointerMove={() => setActive(index)}
              onClick={() => choose(index)}
            >
              {option.Icon && (
                <span className="opt-ico" style={{ "--ico": option.color }}>
                  <option.Icon />
                </span>
              )}
              <span className="dropdown-value">{option.label}</span>
              {option.badge && <span className="badge">{option.badge}</span>}
              {option.value === value && (
                <span className="dropdown-check">
                  <CheckIcon />
                </span>
              )}
            </li>,
          ])}
        </ul>
      )}
    </div>
  );
});

export default Dropdown;
