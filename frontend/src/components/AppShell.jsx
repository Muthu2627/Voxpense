import { matchPath, NavLink, Outlet, useLocation } from "react-router-dom";
import { ROUTES, SETTINGS, SIDE_NAV, SPEAK, SUB_ROUTES, TAB_BAR } from "../routes.jsx";

// The frame around every screen. CSS decides which navigation shows:
// under 900px a top bar + bottom tab bar, from 900px a left sidebar.
export default function AppShell() {
  const { pathname } = useLocation();
  const current = [...ROUTES, ...SUB_ROUTES].find((r) => matchPath(r.path, pathname));

  return (
    <div className="shell">
      <aside className="side">
        <div className="brand">
          Vox<span>pense</span>
        </div>

        <NavLink to={SPEAK.path} className="side-speak">
          <span className="mic">
            <SPEAK.Icon />
          </span>
          <strong>{SPEAK.label}</strong>
        </NavLink>

        <nav className="side-nav" aria-label="Main">
          {SIDE_NAV.map(({ id, path, title, Icon }) => (
            <NavLink key={id} to={path} end={path === "/"}>
              <Icon />
              {title}
            </NavLink>
          ))}
        </nav>
      </aside>

      <div className="content">
        <header className="topbar">
          <h1>{current ? current.title : "Voxpense"}</h1>
          <NavLink to={SETTINGS.path} className="topbar-btn" aria-label={SETTINGS.label}>
            <SETTINGS.Icon />
          </NavLink>
        </header>

        <main>
          <Outlet />
        </main>
      </div>

      <nav className="tabbar" aria-label="Main">
        {TAB_BAR.map(({ id, path, label, Icon }) =>
          id === "speak" ? (
            <NavLink key={id} to={path} className="tab tab-speak">
              <span className="orb">
                <Icon />
              </span>
              {label}
            </NavLink>
          ) : (
            <NavLink key={id} to={path} end={path === "/"} className="tab">
              <span className="tab-ico">
                <Icon />
              </span>
              {label}
            </NavLink>
          )
        )}
      </nav>
    </div>
  );
}
