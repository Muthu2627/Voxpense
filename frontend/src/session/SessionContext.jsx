import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import {
  getMe,
  logout,
  onUnauthorized,
  updateProfile,
  updateSettings as saveSettings,
} from "../api/index.js";
import i18n from "../i18n/index.js";
import { getAutoListen, getBookId, getReadAloud, setAutoListen, setBookId, setReadAloud } from "../utils/prefs.js";

// Who is signed in, which book is open, and what they may do in it.
//
//   status     "loading" | "anon" (show the login screen) | "ready" | "error" (server unreachable)
//   user       { id, phone, email, name, lang }  one of phone / email is what they sign in with; lang: the app language, the same in every book
//   books      [{ id, name, role, member_count, settings }]  the books this person is in
//   book       the open one; its id goes to the server with every call (X-Book-Id)
//   role       "OWNER" | "MEMBER" | "VIEWER" in the open book
//   can        { write, manage, edit(entry) }  what the role allows
//   settings   this person's settings in the open book: { auto_listen, read_aloud }
//   invites    invitations addressed to this person's mobile number or email
//
// Settings belong to the person in the book and live on the server. When a book
// opens they are applied here (the copies in utils/prefs.js that the voice code
// reads). The language is the person's own and is applied when they are loaded.

const SessionContext = createContext(null);

export function useSession() {
  return useContext(SessionContext);
}

/** The device's current choices, sent when a book is created or joined so it starts the same way. */
export function deviceSettings() {
  return { lang: i18n.language === "ta" ? "ta" : "en", auto_listen: getAutoListen(), read_aloud: getReadAloud() };
}

function applySettings(settings) {
  if (!settings) return;
  setAutoListen(Boolean(settings.auto_listen));
  setReadAloud(settings.read_aloud !== false);
}

function applyLanguage(lang) {
  if (lang && i18n.language !== lang) i18n.changeLanguage(lang);
}

function pickBook(books, wantedId) {
  return books.find((b) => b.id === wantedId) ?? books[0] ?? null;
}

export function SessionProvider({ children }) {
  const [status, setStatus] = useState("loading");
  const [me, setMe] = useState(null);
  const [bookId, setOpenBook] = useState(getBookId);
  const loaded = useRef(false);
  const latest = useRef(null); // the newest "me", for changes made faster than React re-renders
  const saving = useRef(Promise.resolve()); // settings are saved one after another, in order

  // Take a fresh "me" from the server (after sign-in, a new book, a role change...).
  const accept = useCallback((data, openId) => {
    const book = pickBook(data.books, openId ?? getBookId());
    setBookId(book?.id ?? null); // before the screens render: their calls carry this id
    setOpenBook(book?.id ?? null);
    applySettings(book?.settings);
    applyLanguage(data.user?.lang);
    latest.current = data;
    setMe(data);
    setStatus("ready");
    return book;
  }, []);

  const load = useCallback(() => {
    setStatus((s) => (s === "ready" ? s : "loading"));
    return getMe()
      .then((data) => accept(data))
      .catch((error) => {
        setMe(null);
        setStatus(error.status === 401 ? "anon" : "error");
      });
  }, [accept]);

  useEffect(() => {
    if (loaded.current) return; // once, even when React mounts twice in development
    loaded.current = true;
    onUnauthorized(() => {
      setMe(null);
      setStatus("anon");
    });
    load();
  }, [load]);

  const book = useMemo(() => (me ? pickBook(me.books, bookId) : null), [me, bookId]);

  const value = useMemo(() => {
    const role = book?.role ?? null;
    const userId = me?.user.id;
    return {
      status,
      user: me?.user ?? null,
      books: me?.books ?? [],
      invites: me?.invites ?? [],
      maxBooks: me?.max_books ?? 3,
      book,
      role,
      settings: book?.settings ?? null,
      can: {
        write: role === "OWNER" || role === "MEMBER", // add entries
        manage: role === "OWNER", // accounts, sharing, sample data
        // an Owner changes any entry; a Member only the ones they added
        edit: (entry) => role === "OWNER" || (role === "MEMBER" && entry?.created_by?.id === userId),
      },
      shared: (book?.member_count ?? 1) > 1,
      retry: load,
      refresh: load,
      /** Use the "me" a call returned (create / rename / delete book, join, leave...), optionally opening a book. */
      accept,
      switchBook(id) {
        if (me) accept(me, id);
      },
      /** Change my app language, in every book: shown at once, then saved on the server. */
      setLanguage(lang) {
        const now = latest.current;
        if (!now) return Promise.resolve();
        applyLanguage(lang);
        latest.current = { ...now, user: { ...now.user, lang } };
        setMe(latest.current);
        // not saved (offline?): the choice still holds on this device until the next load
        saving.current = saving.current.then(() => updateProfile({ lang })).catch(() => {});
        return saving.current;
      },
      /** Change my settings in the open book: shown at once, then saved on the server. */
      updateSettings(patch) {
        const now = latest.current;
        const current = now?.books.find((b) => b.id === book?.id);
        if (!current) return Promise.resolve();
        const next = { ...current.settings, ...patch };
        applySettings(next);
        latest.current = { ...now, books: now.books.map((b) => (b.id === current.id ? { ...b, settings: next } : b)) };
        setMe(latest.current);
        // not saved (offline?): the choice still holds on this device until the next load
        saving.current = saving.current.then(() => saveSettings(patch)).catch(() => {});
        return saving.current;
      },
      async signOut() {
        try {
          await logout();
        } catch {
          // even if the server didn't hear it, this browser forgets the session
        }
        setBookId(null);
        setMe(null);
        setStatus("anon");
      },
    };
  }, [status, me, book, load, accept]);

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}
