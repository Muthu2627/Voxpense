import { useEffect, useState } from "react";

// Skeleton home page: proves the React build is served by FastAPI and the API answers.
// Replace with the real screens (see docs/voxpense-prototype.html for the target UI).
export default function App() {
  const [health, setHealth] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    fetch("/api/health")
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json();
      })
      .then(setHealth)
      .catch(() => setError("The server is not answering. Check that the backend is running."));
  }, []);

  return (
    <main className="page">
      <h1>
        Vox<span>pense</span>
      </h1>
      <p className="lead">Voice-first household money notebook. The skeleton is running.</p>

      <section className="card" aria-live="polite">
        <h2>Server status</h2>
        {!health && !error && <p>Checking…</p>}
        {health && (
          <ul>
            <li>API: {health.status}</li>
            <li>
              Understanding engine:{" "}
              {health.gemini_key_set ? "Gemini (key set)" : "Simple parser (Gemini key not set)"}
            </li>
          </ul>
        )}
        {error && <p role="alert">{error}</p>}
      </section>

      <p className="hint">
        Target UI: open <code>docs/voxpense-prototype.html</code> in Chrome. Plan and API contract:{" "}
        <code>docs/Voxpense_Planning_Notes.md</code>.
      </p>
    </main>
  );
}
