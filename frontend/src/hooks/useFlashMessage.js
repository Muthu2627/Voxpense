import { useCallback, useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import useAutoClear from "./useAutoClear.js";

// A one-off success message handed over by the page we came from, e.g.
//   navigate("/accounts", { state: { message: "Saved Cash." } })
// Returns [message, clear]. The message removes itself after a few seconds and
// is taken out of the browser history, so a reload doesn't show it again.
export default function useFlashMessage() {
  const location = useLocation();
  const navigate = useNavigate();
  const [message, setMessage] = useState(location.state?.message ?? "");
  const clear = useCallback(() => setMessage(""), []);
  useAutoClear(message, clear);

  useEffect(() => {
    if (location.state?.message) {
      navigate(location.pathname + location.search, { replace: true, state: null });
    }
  }, [location, navigate]);

  return [message, clear];
}
