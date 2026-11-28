import { useEffect } from "react";

// Calls onOutside when the user presses anywhere outside the element in `ref`.
// Only listens while `active` is true (while a popup is open).
export default function useClickOutside(ref, active, onOutside) {
  useEffect(() => {
    if (!active) return undefined;
    const handle = (event) => {
      if (ref.current && !ref.current.contains(event.target)) onOutside();
    };
    document.addEventListener("pointerdown", handle);
    return () => document.removeEventListener("pointerdown", handle);
  }, [ref, active, onOutside]);
}
