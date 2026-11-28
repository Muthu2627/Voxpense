// The one loading screen used across the app: a spinner in the middle of the
// page with the word "Loading…" under it, shown in place of a screen while its
// data is being fetched. It takes no props, so every screen loads the same way.
export default function PageLoader() {
  return (
    <div className="page-loader" role="status">
      <span className="spinner" aria-hidden="true" />
      <span>Loading…</span>
    </div>
  );
}
