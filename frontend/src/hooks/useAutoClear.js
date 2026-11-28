import { useEffect } from "react";

// Clears a message by itself after `ms` (used for success messages).
// `clear` must be a stable function, e.g. from useCallback or a state setter wrapper.
export default function useAutoClear(message, clear, ms = 5000) {
  useEffect(() => {
    if (!message) return undefined;
    const timer = setTimeout(clear, ms);
    return () => clearTimeout(timer);
  }, [message, clear, ms]);
}
