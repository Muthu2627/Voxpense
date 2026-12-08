import { Link } from "react-router-dom";

// A row that opens a screen when the person may use it (`to` given), and is
// plain, unclickable content when they may not (a Viewer, or someone else's entry).
export default function MaybeLink({ to, state, className, children }) {
  if (!to) return <div className={`${className} plain`}>{children}</div>;
  return (
    <Link to={to} state={state} className={className}>
      {children}
    </Link>
  );
}
