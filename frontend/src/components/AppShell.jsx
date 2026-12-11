import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Logo from "../assets/svgs/logo.svg?react";
import { useTranslation } from "react-i18next";
import { Link, matchPath, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { MORE, ROUTES, SETTINGS, SIDE_NAV, SPEAK, SUB_ROUTES, TAB_BAR } from "../routes.jsx";
import { useSession } from "../session/SessionContext.jsx";
import { VoiceContext } from "../voice/VoiceContext.jsx";
import BookSwitcher from "./BookSwitcher.jsx";
import MoreSheet from "./MoreSheet.jsx";
import SampleDataPrompt from "./SampleDataPrompt.jsx";
import VoicePanel from "./VoicePanel.jsx";

// The frame around every screen. CSS decides which navigation shows:
// under 900px a top bar + bottom tab bar, from 900px a left sidebar.
//
// The voice panel opens over whatever screen is showing. Its open state is a
// browser history entry ({ voice: true }), so the phone's Back button closes
// it instead of leaving the screen, and a refresh keeps it open.
export default function AppShell() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const session = useSession();
  const { book, can, user, invites } = session;
  // tabs a Viewer has no use for (Add) are left out
  const allowed = (route) => !route.needs || can[route.needs];
  // bumped after sample data is loaded or the voice panel saved something, so the open screen fetches again
  const [dataVersion, setDataVersion] = useState(0);
  const location = useLocation();
  const { pathname, search } = location;
  const current = [...ROUTES, ...SUB_ROUTES].find((r) => matchPath(r.path, pathname));
  const onHome = current?.id === "home";

  const voiceOpen = location.state?.voice === true;
  const voiceChanged = useRef(false); // an entry was saved or undone while the panel was open

  const openVoice = useCallback(() => {
    if (!voiceOpen) navigate({ pathname, search }, { state: { voice: true } });
  }, [navigate, pathname, search, voiceOpen]);

  const closeVoice = useCallback(() => {
    if (!voiceOpen) return;
    // Opened from inside the app: step back. Opened by a link or after a refresh with
    // no earlier page: just drop the flag.
    if ((window.history.state?.idx ?? 0) > 0) navigate(-1);
    else navigate({ pathname, search }, { replace: true, state: null });
  }, [navigate, pathname, search, voiceOpen]);

  // The screen behind reloads once the panel closes (by X, Escape, Back or "close"),
  // so a half-typed form isn't wiped while the panel is still open.
  useEffect(() => {
    if (!voiceOpen && voiceChanged.current) {
      voiceChanged.current = false;
      setDataVersion((v) => v + 1);
    }
  }, [voiceOpen]);

  const voice = useMemo(() => ({ openVoice }), [openVoice]);

  // Phone: the "More" sheet (Accounts, Loans). Closes on any page change.
  const [moreOpen, setMoreOpen] = useState(false);
  useEffect(() => setMoreOpen(false), [pathname]);
  const inMore = pathname.startsWith(MORE.match);

  // "Start listening when the app opens" (Settings): once per launch, as soon
  // as the sample-data prompt is out of the way, open Talk to Vox so someone
  // who can't see the screen can just speak.
  const openVoiceRef = useRef(openVoice);
  openVoiceRef.current = openVoice;
  const autoListenDone = useRef(false);
  const autoListenOn = useRef(false); // this person's setting in the open book
  autoListenOn.current = Boolean(session.settings?.auto_listen);
  const autoListen = useCallback(() => {
    if (autoListenDone.current) return;
    autoListenDone.current = true;
    if (autoListenOn.current) openVoiceRef.current();
  }, []);

  // A different book: the panel's conversation belongs to the old one, so it closes;
  // the screen behind is rebuilt for the new book (the Outlet key below).
  const bookId = book.id;
  const lastBook = useRef(bookId);
  useEffect(() => {
    if (lastBook.current === bookId) return;
    lastBook.current = bookId;
    voiceChanged.current = false;
    if (voiceOpen) closeVoice();
  }, [bookId, voiceOpen, closeVoice]);

  return (
    <VoiceContext.Provider value={voice}>
      <div className="shell">
        <aside className="side">
          <div className="brand">
            <Logo className="brand-logo" aria-hidden="true" />
            <span className="brand-name">
              Vox<span>pense</span>
            </span>
          </div>

          <BookSwitcher id="side-book" />

          <button type="button" className={`side-speak${voiceOpen ? " active" : ""}`} onClick={openVoice}>
            <span className="mic">
              <SPEAK.Icon />
              <span className="ai-badge">{t("nav.aiBadge")}</span>
            </span>
            <strong>{t(SPEAK.label)}</strong>
          </button>

          <nav className="side-nav" aria-label={t("nav.main")}>
            {SIDE_NAV.filter(allowed).map(({ id, path, title, Icon }) => (
              // Loans sits under /accounts but has its own item: Accounts is not lit there
              <NavLink key={id} to={path} end={path === "/" || (path === "/accounts" && pathname.startsWith("/accounts/loans"))}>
                <Icon />
                {t(title)}
              </NavLink>
            ))}
          </nav>

          <div className="side-user">
            <span className="avatar" aria-hidden="true">
              {user.name.trim().charAt(0).toUpperCase()}
            </span>
            <span className="side-user-text">
              <strong>{user.name}</strong>
              <small>{t(`roles.${session.role}`)}</small>
            </span>
            <button type="button" className="link" onClick={session.signOut}>
              {t("auth.signOut")}
            </button>
          </div>
        </aside>

        <div className="content">
          <header className="topbar">
            <div className="topbar-title">
              <Logo className="topbar-logo" aria-hidden="true" />
              {/* On a phone, Home shows the open book here in place of its title; that is
                  where books are switched. Other screens show their title only. */}
              <h1 className={onHome ? "home-title" : undefined}>{current && current.id !== "speak" ? t(current.title) : "Voxpense"}</h1>
              {onHome && <BookSwitcher id="top-book" compact />}
            </div>
            <NavLink to={SETTINGS.path} className="topbar-btn" aria-label={t(SETTINGS.label)}>
              <SETTINGS.Icon />
            </NavLink>
          </header>

          <main>
            {invites.length > 0 && !pathname.startsWith("/settings/books") && (
              <Link to="/settings/books" className="callout invite-note">
                {t("books.invitedNote", { count: invites.length })}
              </Link>
            )}
            {/* a new key rebuilds the screen: after data changed elsewhere, or for another book */}
            <Outlet key={`${book.id}-${dataVersion}`} />
          </main>
        </div>

        <nav className="tabbar" aria-label={t("nav.main")}>
          {TAB_BAR.filter(allowed).map(({ id, path, label, shortLabel, Icon }) =>
            id === "speak" ? (
              <button
                key={id}
                type="button"
                className={`tab tab-speak${voiceOpen ? " active" : ""}`}
                onClick={openVoice}
                aria-expanded={voiceOpen}
              >
                <span className="orb">
                  <Icon />
                  <span className="ai-badge" aria-hidden="true">
                    {t("nav.aiBadge")}
                  </span>
                </span>
                <span aria-hidden="true">{t(shortLabel ?? label)}</span>
                <span className="sr-only">{t(label)}</span>
              </button>
            ) : id === MORE.id ? (
              <button
                key={id}
                type="button"
                className={`tab${inMore || moreOpen ? " active" : ""}`}
                onClick={() => setMoreOpen(true)}
                aria-haspopup="dialog"
                aria-expanded={moreOpen}
              >
                <span className="tab-ico">
                  <Icon />
                </span>
                {t(label)}
              </button>
            ) : (
              <NavLink key={id} to={path} end={path === "/"} className="tab">
                <span className="tab-ico">
                  <Icon />
                </span>
                {t(label)}
              </NavLink>
            )
          )}
        </nav>

        <MoreSheet open={moreOpen} items={MORE.items.filter(allowed)} onClose={() => setMoreOpen(false)} />

        {/* asked per book, and only of an Owner (it replaces what is in the book) */}
        <SampleDataPrompt key={book.id} canLoad={can.manage} onLoaded={() => setDataVersion((v) => v + 1)} onSettled={autoListen} />

        {voiceOpen && (
          <VoicePanel
            onClose={closeVoice}
            onDataChanged={() => {
              voiceChanged.current = true;
            }}
          />
        )}
      </div>
    </VoiceContext.Provider>
  );
}
