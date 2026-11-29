import { Navigate } from "react-router-dom";

// /speak is not a screen of its own any more: the voice panel opens over Home.
// Kept so old links and bookmarks still work.
export default function Speak() {
  return <Navigate to="/" replace state={{ voice: true }} />;
}
