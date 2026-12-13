import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import {
  askAi,
  closeAiRequest,
  createAccount,
  createTransaction,
  deleteAccount,
  deleteTransactionByVoice,
  getMeta,
  undoTransaction,
  updateTransaction,
  voiceCall,
} from "../api/index.js";
import CloseIcon from "../assets/svgs/close.svg?react";
import MicIcon from "../assets/svgs/mic.svg?react";
import "./VoicePanel.css";
import { accountName } from "../utils/accounts.js";
import { categoryName } from "../utils/categories.js";
import { formatDate } from "../utils/date.js";
import { useSession } from "../session/SessionContext.jsx";
import { errorMessage } from "../utils/errors.js";
import { formatINR } from "../utils/money.js";
import {
  acceptFirefoxSetup,
  canListen,
  engineLabel,
  firefoxNeedsSetupNote,
  listen,
  listenEngine,
  releaseMic,
  setServerStt,
} from "../voice/listen.js";
import { onWhisperStatus, preloadWhisper, whisperState } from "../voice/whisper.js";
import { setServerTts, speak, stopSpeaking } from "../voice/speak.js";

// The voice panel: one conversation with the assistant, opened over any screen.
// Desktop (900px+): a drawer on the right, the page dimmed behind it.
// Phone: a chat popup that slides up from the bottom.
// AppShell opens and closes it; the browser's Back button closes it too.
//
//   speak or type ─► POST /api/ai ─► ask | confirm | answer | control | error
//                                      │
//   "yes" / Confirm ─► POST /api/transactions (with ai_request_id) ─► "Saved…" + 10 s undo
//   "no" / Cancel   ─► PATCH /api/ai-requests/{id} CANCELLED
//   anything else on a card ("make it 250") ─► POST /api/ai again with the card as `pending`
//
// The server decides what is missing and writes every reply (speak_text) from
// fixed templates. This screen keeps the conversation (request_id, pending card
// or cards, history), reads replies aloud and, in Speak mode, listens again after
// every reply. Common yes / no / undo / close words are caught here for speed;
// anything else goes to the server, whose AI also recognises them ("control").
// A card waiting for "yes" is never dropped because a reply wasn't understood.
//
// In Speak mode the mic stays on: after every reply, and again whenever the
// browser's recogniser stops by itself, until a whole minute passes with nothing
// said (or the user taps the mic off).
//
// A confirm card can also change (op "edit": PUT) or delete (op "delete") an entry
// already saved ("delete the last entry", "change yesterday's lunch to 250").

const AUTO_SEND_MS = 3000; // speak mode: typed text (Wispr Flow) is sent once it stops changing
const SILENCE_MS = 12000; // nothing said or typed after opening -> "I didn't hear anything"
const UNDO_MS = 30000;
const KEEP_LISTENING_MS = 60000; // mic stays on until this long with nothing said

const WORDS = {
  yes: ["yes", "yeah", "yep", "yup", "ok", "okay", "save", "save it", "confirm", "correct", "sure", "done", "go ahead",
    "add it", "please save", "save pannu", "save pannunga", "சரி", "ஆமா", "ஆமாம்", "ஆம்", "சேமி", "சேமிங்க", "சேமிச்சிடு",
    "சேமிச்சுடு", "சேமித்துவிடு", "சேமிக்கவும்", "சேவ்", "சேவ் பண்ணு", "சேவ் பண்ணுங்க", "ஓகே", "ஓக்கே", "எஸ்", "யெஸ்",
    "போடு", "போடுங்க", "sari", "seri", "aama", "aamaa", "podu", "haan",
    // What speech-to-text writes when it mishears a lone "save" or "save it". These are only
    // looked at while a card is waiting for yes or no, so they can't be taken for anything else.
    "saved", "saves", "saving", "safe", "safe it", "saved it", "saves it", "say it", "sev", "seve", "saif", "shave",
    "savit", "save its", "save in", "save eat", "சேவு", "ஸேவ்", "சேஃப்", "சேவிட்", "சேவ் இட்", "சேவ் இட்டு"],
  no: ["no", "nope", "cancel", "don't", "dont", "do not", "வேண்டாம்", "வேணாம்", "இல்லை", "இல்ல", "ரத்து", "venam", "vendam",
    "venaam", "illa", "illai"],
  undo: ["undo", "remove", "remove it", "delete it", "take it back", "அழி", "அழிச்சிடு", "அழிச்சுடு", "அழிங்க",
    "நீக்கு", "நீக்கிடு", "நீக்குங்க", "azhi", "azhichidu"],
  close: ["close", "exit", "மூடு", "moodu"],
};

function norm(text) {
  return text.toLowerCase().replace(/[^\p{L}\p{M}\p{N}\s']/gu, " ").replace(/\s+/g, " ").trim();
}

// A short command on its own ("yes", "ok save it", "சரி சரி"), not a correction
// that happens to start with one ("no, make it 250").
function said(text, list) {
  const s = norm(text);
  if (!s || /\d/.test(s) || s.split(" ").length > 4) return false;
  return list.some((w) => s === w || s.startsWith(`${w} `) || s.endsWith(` ${w}`));
}

// "not correct", "wait, not done": a yes word with a "not" beside it goes to the server instead.
const NOT_A_YES = /(^| )(not|never|wrong|wait)( |$)/;

function readStored(key, fallback) {
  try {
    return localStorage.getItem(key) ?? fallback;
  } catch {
    return fallback;
  }
}

function store(key, value) {
  try {
    localStorage.setItem(key, value);
  } catch {
    // not remembered; fine for this visit
  }
}

const freshConversation = () => ({
  requestId: null,
  pending: null, // one card being built or confirmed
  items: null, // several cards from one sentence
  itemIndex: null, // which of them the current question is about
  awaitingConfirm: false,
  op: "create", // what "yes" does: create, or edit / delete an entry already saved
  targetId: null, // the saved entry being edited or deleted
  original: null, // that entry as it was, to show the change and to undo
  source: null, // how that entry was first added; kept when it is edited
  newAccount: null, // an account being added by voice: { name, type, opening }
  call: null, // op "call": the API call "yes" makes (a loan, payment, transfer...)
  money: null, // a loan, payment or transfer being built by voice: sent back with each answer or correction
  fails: 0,
  history: [],
});

// Pages the assistant can open ("open the form", "show my history").
const PAGES = { add: "/add", history: "/entries", home: "/", accounts: "/accounts", settings: "/settings" };

let nextId = 1;

/**
 * onClose        close the panel (X, Escape, the backdrop, or saying "close")
 * onDataChanged  an entry was saved or undone: the screen behind reloads its data
 */
export default function VoicePanel({ onClose, onDataChanged }) {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const lang = i18n.language === "ta" ? "ta" : "en";

  const [meta, setMeta] = useState(null);
  const [engine, setEngine] = useState(null);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [status, setStatus] = useState("ready"); // ready | listening | waiting | thinking | speaking
  const [voicePct, setVoicePct] = useState(null);
  const [sttPct, setSttPct] = useState(null); // the in-browser speech model downloading (first time only)
  const [mode, setMode] = useState(() => (readStored("voxpense.voiceMode", "speech") === "text" ? "text" : "speech"));
  const session = useSession();
  const [readAloud, setReadAloud] = useState(() => session.settings?.read_aloud !== false);
  const [now, setNow] = useState(Date.now());

  // Conversation state lives in refs: async handlers always see the latest.
  const conv = useRef(freshConversation());
  const undoRef = useRef(null); // { op, ids, original, source, until } of the last voice save, change or delete
  const focusRef = useRef(null); // the entry the last answer read out: "delete it" / "change it to 300" act on it
  const lastHeardRef = useRef(Date.now()); // the last time anything was said, typed or replied
  const micOffRef = useRef(false); // the user tapped the mic off: don't reopen it by itself
  const busy = useRef(false);
  const welcomedRef = useRef(false); // the welcome has been read (or wasn't going to be)
  const speakingRef = useRef(0); // replies being read aloud right now: listening waits for them
  const queuedRef = useRef(null); // { raw, how } said or typed while a request was in flight
  const stopListenRef = useRef(null);
  const autoSendRef = useRef(null);
  const heardRef = useRef(false); // the user said or typed something since opening
  const textOnlyShown = useRef(false);
  const mounted = useRef(true);
  const modeRef = useRef(mode);
  const readAloudRef = useRef(readAloud);
  const logRef = useRef(null);
  const inputRef = useRef(null);
  const micBtnRef = useRef(null); // the server way shows the microphone level on the button
  const ffNoteShown = useRef(false); // the Firefox set-up note was shown in this panel
  modeRef.current = mode;
  readAloudRef.current = readAloud;

  const add = useCallback((msg) => {
    const full = { id: nextId++, ...msg };
    setMessages((list) => [...list, full]);
    return full.id;
  }, []);

  // A newer card replaces the older one: the old card loses its buttons.
  const retireCards = useCallback((changed) => {
    setMessages((list) =>
      list.map((m) => (m.kind === "confirm" && m.live ? { ...m, live: false, changed: changed || m.changed } : m))
    );
  }, []);

  // A new conversation, but the last few turns are kept so the AI still knows
  // what "that" and "undo it" refer to.
  const resetConversation = () => {
    conv.current = { ...freshConversation(), history: conv.current.history.slice(-6) };
  };

  // ---------- listening ----------

  const stopListening = useCallback(() => {
    const stop = stopListenRef.current;
    stopListenRef.current = null;
    stop?.();
  }, []);

  // byTap: the person tapped the microphone, which may cut a reply short. Every other
  // start waits: opening the microphone while a reply is read aloud silences or breaks
  // the voice, and say() opens it by itself once the reply has been read.
  const startListening = useCallback((byTap = false) => {
    if (!canListen(lang) || busy.current || !mounted.current) return;
    if (speakingRef.current > 0 && !byTap) return;
    if (listenEngine(lang) === "local" && whisperState(lang) === "loading") return; // reopened once it's ready
    // Firefox's own recogniser asks for a one-time set-up the first time: explain it before the
    // popup appears, and wait for the user to choose (the buttons start it, or switch to typing).
    if (firefoxNeedsSetupNote(lang)) {
      if (!ffNoteShown.current) {
        ffNoteShown.current = true;
        add({ from: "bot", kind: "ffsetup", text: t("voice.firefoxNote") });
        if (readAloudRef.current) speak(t("voice.firefoxNote"), lang); // read out, without listening after
      }
      setStatus("ready");
      return;
    }
    stopSpeaking();
    // A recogniser left over from before (it can die silently) is replaced, never waited for.
    stopListenRef.current = null;
    setStatus(listenEngine(lang) === "browser" ? "listening" : "recording");
    const stop = listen({
      lang,
      onText: (text) => {
        heardRef.current = true;
        lastHeardRef.current = Date.now();
        setInput(text);
      },
      onEnd: (finalText) => {
        if (stopListenRef.current === stop) stopListenRef.current = null;
        if (!mounted.current) return;
        setStatus((s) => (["listening", "recording", "transcribing", "thinking"].includes(s) ? "ready" : s));
        if (finalText) {
          sendRef.current(finalText, "speech");
          return;
        }
        // The recogniser gave up on silence: open it again until a minute of quiet.
        if (modeRef.current === "speech" && !micOffRef.current && !busy.current &&
            Date.now() - lastHeardRef.current < KEEP_LISTENING_MS) {
          setTimeout(() => {
            if (mounted.current && !stopListenRef.current && !busy.current && !micOffRef.current && speakingRef.current === 0) {
              startListeningRef.current();
            }
          }, 250);
        }
      },
      onBusy: () => mounted.current && setStatus("transcribing"),
      onLevel: (level) => micBtnRef.current?.style.setProperty("--level", level.toFixed(2)),
      onError: (code) => {
        if (!mounted.current) return;
        if (code === "switched") {
          // The browser's recogniser failed (Brave, Safari with Siri off): the next
          // listen records through the server. onEnd reopens the mic by itself.
          add({ from: "bot", kind: "info", text: t("voice.micSwitched") });
          return;
        }
        if (code === "not-allowed" || code === "service-not-allowed" || code === "firefox-setup") {
          add({ from: "bot", kind: "info", text: t(code === "firefox-setup" ? "voice.firefoxSetup" : "voice.micBlocked") });
          setMode("text");
          store("voxpense.voiceMode", "text");
        } else if (code === "audio-capture" || code === "network") {
          micOffRef.current = true; // don't keep retrying; the mic button tries again
          add({ from: "bot", kind: "info", text: t(code === "network" ? "voice.micNetwork" : "voice.noMic") });
        }
        // anything else ("start-failed" while another one was closing): the next tap works
        setStatus((s) => (s === "listening" ? "ready" : s));
      },
    });
    stopListenRef.current = stop;
  }, [add, lang, t]);
  const startListeningRef = useRef(startListening);
  startListeningRef.current = startListening;

  // ---------- speaking ----------

  // Read a reply aloud; in Speak mode, listen again afterwards (unless told not to).
  const say = useCallback(
    async (text, { listenAfter = true, inLang = lang } = {}) => {
      if (readAloudRef.current && text) {
        stopListening();
        setStatus("speaking");
        speakingRef.current += 1;
        let used;
        try {
          used = await speak(text, inLang, {
            onProgress: (pct) => mounted.current && setVoicePct(pct < 100 ? pct : null),
          });
        } finally {
          speakingRef.current -= 1;
        }
        if (!mounted.current) return;
        // The last word is still coming out of the speakers when the browser says it has
        // finished; opening the microphone at that instant clips it.
        await new Promise((resolve) => setTimeout(resolve, 300));
        if (!mounted.current) return;
        setVoicePct(null);
        if (used === "none" && !textOnlyShown.current) {
          textOnlyShown.current = true;
          add({ from: "bot", kind: "info", text: t("voice.textOnly") });
        }
      }
      if (!mounted.current) return;
      lastHeardRef.current = Date.now(); // the minute of quiet counts from the end of a reply
      setStatus((s) => (s === "listening" ? s : "ready"));
      if (listenAfter && modeRef.current === "speech" && !micOffRef.current && !stopListenRef.current) startListening();
    },
    [add, lang, startListening, stopListening, t]
  );

  // ---------- actions ----------

  // The form, with whatever has been said so far filled in.
  function openForm() {
    const c = conv.current;
    const card = c.pending ?? c.items?.[c.itemIndex ?? 0] ?? null;
    navigate(PAGES.add, card && c.op === "create" ? { state: { prefill: card } } : undefined);
  }

  function cardsToSave() {
    const c = conv.current;
    if (c.items?.length) return c.items;
    return c.pending ? [c.pending] : [];
  }

  const bodyOf = (card, source, requestId) => ({
    type: card.type,
    amount: card.amount,
    account_id: card.account_id,
    category_id: card.category_id,
    date: card.date,
    note: card.note ?? "",
    source,
    ai_request_id: requestId ?? undefined,
  });

  async function save() {
    const cards = cardsToSave();
    const { requestId, op, targetId, original, source, newAccount } = conv.current;
    if (op === "add_account") return saveAccount(newAccount, requestId);
    if (op === "call") return saveCall(conv.current.call, requestId);
    if (!cards.length || busy.current) return;
    busy.current = true;
    setStatus("thinking");
    const ids = [];
    try {
      if (op === "edit") {
        await updateTransaction(targetId, bodyOf(cards[0], source, requestId));
        ids.push(targetId);
      } else if (op === "delete") {
        await deleteTransactionByVoice(targetId, requestId);
        ids.push(targetId);
      }
      for (const card of op === "create" ? cards : []) {
        const row = await createTransaction({
          type: card.type,
          amount: card.amount,
          account_id: card.account_id,
          category_id: card.category_id,
          date: card.date,
          note: card.note ?? "",
          source: modeRef.current === "speech" ? "AI_SPEECH" : "AI_TEXT",
          ai_request_id: requestId,
        });
        ids.push(row.id);
      }
      retireCards(false);
      resetConversation();
      if (op !== "create") focusRef.current = null; // that entry was changed or deleted
      onDataChanged?.();
      // The undo time starts once "Saved… say undo" has been read out.
      const done = { op, ids, original, source, requestId, until: Date.now() + 20 * UNDO_MS };
      undoRef.current = done;
      setNow(Date.now());
      const savedText = t(op === "edit" ? "voice.savedEdit" : op === "delete" ? "voice.savedDelete" : "voice.saved");
      add({ from: "bot", kind: "saved", text: savedText, txnIds: ids });
      busy.current = false;
      await say(savedText, { listenAfter: false });
      if (undoRef.current === done) undoRef.current = { ...done, until: Date.now() + UNDO_MS };
      setNow(Date.now());
      // Something said while saving is answered now, after "Saved" was read out.
      if (queuedRef.current) flushQueue();
      else if (mounted.current && modeRef.current === "speech" && !micOffRef.current) startListening();
    } catch (error) {
      busy.current = false;
      flushQueue();
      if (ids.length) onDataChanged?.(); // some were saved before the failure
      const text = errorMessage(error, "voice.saveFailed");
      add({ from: "bot", kind: "error", text });
      say(text);
    }
  }

  async function saveAccount(draft, requestId) {
    if (!draft?.name || busy.current) return;
    busy.current = true;
    setStatus("thinking");
    try {
      const row = await createAccount({
        name: draft.name,
        type: draft.type,
        opening: draft.opening ?? 0,
        ai_request_id: requestId ?? undefined, // the server marks the voice request CONFIRMED
      });
      getMeta()
        .then((data) => mounted.current && setMeta(data))
        .catch(() => {});
      retireCards(false);
      resetConversation();
      onDataChanged?.();
      const done = { op: "add_account", ids: [row.id], requestId, until: Date.now() + 20 * UNDO_MS };
      undoRef.current = done;
      const text = t("voice.savedAccount", { name: row.name });
      add({ from: "bot", kind: "saved", text, txnIds: done.ids });
      busy.current = false;
      await say(text, { listenAfter: false });
      if (undoRef.current === done) undoRef.current = { ...done, until: Date.now() + UNDO_MS };
      setNow(Date.now());
      if (mounted.current && modeRef.current === "speech" && !micOffRef.current) startListening();
    } catch {
      busy.current = false;
      add({ from: "bot", kind: "error", text: t("voice.saveFailed") });
      say(t("voice.saveFailed"));
    }
  }

  // A loan, payment, transfer or loan change planned by voice: "yes" makes the call the
  // server planned. No undo here: the loan page (offered as a button) changes it.
  async function saveCall(call, requestId) {
    if (!call || busy.current) return;
    busy.current = true;
    setStatus("thinking");
    try {
      const row = await voiceCall(call.method, call.path, call.body);
      retireCards(false);
      resetConversation();
      if (requestId) closeAiRequest(requestId, "CONFIRMED").catch(() => {});
      getMeta()
        .then((data) => mounted.current && setMeta(data))
        .catch(() => {});
      onDataChanged?.();
      const to = call.open ? call.open.replace("{id}", row?.loan?.id ?? row?.id ?? "") : null;
      const links = to && !to.endsWith("/") ? [{ label: t("voice.openIt"), to }] : [];
      add({ from: "bot", kind: "info", text: call.done_text, links });
      busy.current = false;
      await say(call.done_text, { listenAfter: false });
      if (mounted.current && modeRef.current === "speech" && !micOffRef.current) startListening();
    } catch (error) {
      busy.current = false;
      const text = errorMessage(error, "voice.saveFailed");
      add({ from: "bot", kind: "error", text });
      say(text);
    }
  }

  // A button under a voice answer: open a screen, or switch to another book.
  function followLink(link) {
    if (link.book_id) {
      session.switchBook(link.book_id);
      navigate("/");
    } else if (link.to) navigate(link.to, link.prefill ? { state: { prefill: link.prefill } } : undefined);
  }

  function cancel() {
    const { requestId } = conv.current;
    retireCards(false);
    resetConversation();
    if (requestId) closeAiRequest(requestId, "CANCELLED").catch(() => {});
    add({ from: "bot", kind: "info", text: t("voice.cancelled") });
    say(t("voice.cancelled"));
  }

  async function undo() {
    const last = undoRef.current;
    if (!last || Date.now() > last.until) {
      add({ from: "bot", kind: "info", text: t("voice.undoLate") });
      say(t("voice.undoLate"));
      return;
    }
    undoRef.current = null;
    setNow(Date.now());
    try {
      if (last.op === "add_account") {
        await deleteAccount(last.ids[0]);
        if (last.requestId) closeAiRequest(last.requestId, "UNDONE").catch(() => {});
      } else if (last.op === "edit") await updateTransaction(last.ids[0], bodyOf(last.original, last.source));
      else if (last.op === "delete") await createTransaction(bodyOf(last.original, last.source));
      else for (const id of last.ids) await undoTransaction(id);
      // A new entry undone is logged by the server (?reason=undo); an undone edit or delete is reported here.
      if (last.op !== "create" && last.requestId) closeAiRequest(last.requestId, "UNDONE").catch(() => {});
      onDataChanged?.();
      const undoneText = t(
        last.op === "add_account" ? "voice.undoneAccount" : last.op === "edit" ? "voice.undoneEdit" : last.op === "delete" ? "voice.undoneDelete" : "voice.undone"
      );
      add({ from: "bot", kind: "info", text: undoneText });
      say(undoneText);
    } catch {
      add({ from: "bot", kind: "error", text: t("voice.offline") });
    }
  }

  // Leave the panel. A question or card still open is logged as cancelled, so no
  // request stays "pending" in the usage log. Used by X, Escape and the backdrop.
  function dismiss() {
    const { requestId, awaitingConfirm, pending, items, newAccount, money } = conv.current;
    if (requestId && (awaitingConfirm || pending || items || newAccount || money)) {
      closeAiRequest(requestId, "CANCELLED").catch(() => {});
    }
    onClose();
  }
  const dismissRef = useRef(dismiss);
  dismissRef.current = dismiss;

  // Said "close": the same, after saying goodbye.
  async function close() {
    await say(t("voice.closing"), { listenAfter: false });
    dismiss();
  }

  function handleReply(out) {
    if (out.engine !== "tap") setEngine(out.engine); // a tapped button used no engine; keep the last one
    const c = conv.current;
    if (out.speak_text) c.history.push({ role: "assistant", text: out.speak_text });
    const many = out.cards?.length > 1;

    if (out.action === "chat") {
      // Small talk ("how are you", "thank you"): a friendly reply; a card in progress stays as it is.
      if (!c.pending && !c.items) c.requestId = null;
      c.fails = 0;
      add({ from: "bot", kind: "info", text: out.speak_text });
      if (out.intent === "bye") {
        say(out.speak_text, { listenAfter: false }).then(() => mounted.current && dismiss());
      } else {
        say(out.speak_text);
      }
      return;
    }

    if (out.action === "info") {
      // An answer about loans, transfers, books or sharing, with buttons to open them.
      if (!c.pending && !c.items) c.requestId = null;
      c.fails = 0;
      add({ from: "bot", kind: "info", text: out.speak_text, links: out.links ?? [] });
      say(out.speak_text);
      return;
    }

    if (out.action === "control") {
      if (out.intent === "open" && out.target?.startsWith("/")) {
        // A screen the voice can't finish itself (a new book, an invite, a loan with a
        // detail missing): open it, with what was said filled in.
        resetConversation();
        add({ from: "bot", kind: "info", text: out.speak_text });
        say(out.speak_text, { listenAfter: false }).then(() => {
          if (mounted.current) navigate(out.target, out.prefill ? { state: { prefill: out.prefill } } : undefined);
        });
        return;
      }
      if (out.intent === "switch_book" && out.target_id) {
        resetConversation();
        add({ from: "bot", kind: "info", text: out.speak_text });
        say(out.speak_text, { listenAfter: false }).then(() => {
          if (!mounted.current) return;
          session.switchBook(out.target_id);
          navigate("/");
        });
        return;
      }
      if (out.intent === "open" && PAGES[out.target]) {
        add({ from: "bot", kind: "info", text: out.speak_text });
        say(out.speak_text, { listenAfter: false }).then(() => {
          if (!mounted.current) return;
          if (out.target === "add") openForm();
          else navigate(PAGES[out.target]); // leaving the page closes the panel
        });
        return;
      }
      if (out.intent === "set_language" && (out.target === "en" || out.target === "ta")) {
        session.setLanguage(out.target); // saved for this person, in every book
        add({ from: "bot", kind: "info", text: out.speak_text });
        say(out.speak_text, { inLang: out.target });
        return;
      }
      if (out.intent === "confirm" && c.awaitingConfirm) save();
      else if (out.intent === "cancel" && (c.awaitingConfirm || c.pending || c.items || c.newAccount || c.money)) cancel();
      else if (out.intent === "undo") undo();
      else if (out.intent === "close") close();
      else say(t(c.awaitingConfirm ? "voice.confirmAgain" : "voice.hello"));
      return;
    }

    if (out.action === "ask" && out.missing === "account_name") {
      c.requestId = out.request_id;
      c.newAccount = out.new_account;
      c.pending = null;
      c.items = null;
      c.money = null;
      c.awaitingConfirm = false;
      c.fails = 0;
      add({ from: "bot", kind: "ask", text: out.speak_text });
      say(out.speak_text);
    } else if (out.action === "confirm" && out.op === "call") {
      retireCards(c.awaitingConfirm);
      c.requestId = out.request_id;
      c.call = out.call;
      // the loan, payment or transfer as planned: "make it 3000" / "from bank" corrects it
      c.money = out.money ?? null;
      c.pending = null;
      c.items = null;
      c.newAccount = null;
      c.op = "call";
      c.awaitingConfirm = true;
      c.fails = 0;
      add({ from: "bot", kind: "confirm", live: true, text: out.speak_text, cards: [], op: "call" });
      say(out.speak_text);
    } else if (out.action === "confirm" && out.op === "add_account") {
      retireCards(c.awaitingConfirm);
      c.requestId = out.request_id;
      c.newAccount = out.new_account;
      c.pending = null;
      c.items = null;
      c.money = null;
      c.op = "add_account";
      c.awaitingConfirm = true;
      c.fails = 0;
      add({ from: "bot", kind: "confirm", live: true, text: out.speak_text, cards: [], account: out.new_account, op: "add_account" });
      say(out.speak_text);
    } else if (out.action === "ask") {
      // A question about an entry's card, or (out.money) about a loan, payment or transfer
      // being built: "Who is the loan with?", "Which account should the money go to?".
      if (c.awaitingConfirm && out.money) retireCards(true); // the planned loan or transfer changed
      c.requestId = out.request_id;
      c.pending = many ? null : out.card;
      c.items = many ? out.cards : null;
      c.itemIndex = many ? out.item_index : null;
      c.money = out.money ?? null;
      if (c.money) c.op = "create";
      c.awaitingConfirm = false;
      c.fails = 0;
      add({ from: "bot", kind: "ask", text: out.speak_text, missing: out.missing, options: out.options });
      say(out.speak_text);
    } else if (out.action === "confirm") {
      retireCards(c.awaitingConfirm); // a correction: the previous card is marked "Changed"
      c.requestId = out.request_id;
      c.pending = many ? null : out.card;
      c.items = many ? out.cards : null;
      c.itemIndex = null;
      c.money = null;
      c.awaitingConfirm = true;
      c.op = out.op ?? "create";
      c.targetId = out.target_id ?? null;
      c.original = out.original ?? null;
      c.source = out.source ?? null;
      c.fails = 0;
      add({ from: "bot", kind: "confirm", live: true, text: out.speak_text, cards: many ? out.cards : [out.card],
            unusual: out.unusual, usual: out.usual_amount, op: c.op, original: c.original });
      say(out.speak_text);
    } else if (out.action === "answer") {
      resetConversation();
      focusRef.current = out.focus_id ?? null;
      add({ from: "bot", kind: "answer", text: out.speak_text, answer: out.answer });
      say(out.speak_text);
    } else if (["balance", "read_only", "owner_only", "not_your_entry"].includes(out.error_code)) {
      // A change that would break the balance rule, or that this person's role in the
      // book does not allow: say why; nothing was changed, and the form is not offered.
      retireCards(false);
      resetConversation();
      add({ from: "bot", kind: "error", text: out.speak_text });
      say(out.speak_text);
    } else if (out.error_code === "not_understood" && c.awaitingConfirm) {
      // A card is waiting: keep it and ask the yes/no again, however many times.
      c.requestId = out.request_id;
      add({ from: "bot", kind: "error", text: t("voice.confirmAgain") });
      say(t("voice.confirmAgain"));
    } else if (out.error_code === "not_understood" && (c.fails < 1 || c.pending || c.items || c.money)) {
      // Not understood: say it again. A card in progress is kept.
      c.fails += 1;
      c.requestId = out.request_id;
      add({ from: "bot", kind: "error", text: out.speak_text, offerForm: c.fails >= 2 });
      say(out.speak_text);
    } else {
      // Twice in a row with nothing in progress, or the AI is busy: offer the form.
      if (out.error_code === "not_understood") closeAiRequest(out.request_id, "FAILED").catch(() => {});
      retireCards(false);
      resetConversation();
      add({ from: "bot", kind: "error", text: out.speak_text, offerForm: true });
      say(out.speak_text);
    }
  }

  // Something said while the app was busy is sent as soon as it is free, not dropped.
  function flushQueue() {
    const q = queuedRef.current;
    if (!q || busy.current || !mounted.current) return;
    queuedRef.current = null;
    send(q.raw, q.how);
  }

  async function send(raw, how, pick) {
    const text = (raw ?? "").trim();
    if (!text) return;
    if (busy.current) {
      if (!pick) queuedRef.current = { raw: text, how };
      return;
    }
    clearTimeout(autoSendRef.current);
    stopListening();
    heardRef.current = true;
    setInput("");
    lastHeardRef.current = Date.now();
    add({ from: "me", text, how });

    // Quick words handled here, without a server round trip.
    if (!pick) {
      if (said(text, WORDS.close)) return close();
      if (said(text, WORDS.undo) && undoRef.current) return undo();
      // "no" first: "sari illa" (not right) and "ok cancel" start with a yes word
      if (conv.current.awaitingConfirm && said(text, WORDS.no)) return cancel();
      if (conv.current.awaitingConfirm && said(text, WORDS.yes) && !NOT_A_YES.test(norm(text))) return save();
    }

    const c = conv.current;
    busy.current = true;
    setStatus("thinking");
    try {
      const out = await askAi({
        text,
        mode: how,
        lang,
        request_id: c.requestId ?? undefined,
        pending: c.pending ?? undefined,
        pending_items: c.items ?? undefined,
        item_index: c.itemIndex ?? undefined,
        // only a saved entry being changed; "call" / "add_account" are not ops the server takes
        op: c.op === "edit" || c.op === "delete" ? c.op : undefined,
        target_id: c.op === "edit" || c.op === "delete" ? c.targetId : undefined,
        original: c.op === "edit" || c.op === "delete" ? c.original : undefined,
        history: c.history.slice(-6),
        pick,
        new_account: c.newAccount ?? undefined,
        money: c.money ?? undefined,
        focus_id: focusRef.current ?? undefined,
      });
      c.history.push({ role: "user", text });
      busy.current = false;
      if (mounted.current) handleReply(out);
      flushQueue();
    } catch {
      busy.current = false;
      if (!mounted.current) return;
      add({ from: "bot", kind: "error", text: t("voice.offline") });
      say(t("voice.offline"));
      flushQueue();
    }
  }

  // listen() calls back into the newest send(), not the one from the first render
  const sendRef = useRef(send);
  sendRef.current = send;

  // ---------- on open ----------

  useEffect(() => {
    mounted.current = true;
    getMeta()
      .then((data) => {
        if (!mounted.current) return;
        setServerStt(data.stt_available);
        setServerTts(data.tts_available);
        setMeta(data);
        setEngine((e) => e ?? data.ai_engine);
      })
      .catch(() => {});

    // Deferred so React's development double-mount doesn't greet twice.
    const greet = setTimeout(() => {
      // "Good morning, Saroja. What shall I note down?" — shown, and spoken before listening starts
      const hour = new Date().getHours();
      const greeting = t(hour < 12 ? "voice.goodMorning" : hour < 17 ? "voice.goodAfternoon" : "voice.goodEvening", {
        name: (session.user?.name ?? "").trim().split(/\s+/)[0],
      });
      // someone who can only view the book is asked what they want to know instead
      const welcome = `${greeting} ${t(session.can.write ? "voice.noteDown" : "voice.viewerAsk")}`;
      add({ from: "bot", kind: "info", text: `${welcome} ${t(session.can.write ? "voice.hello" : "voice.viewerHello")}` });
      // The speech model is loaded after the welcome, not during it: loading it makes the
      // machine busy enough to break up the voice.
      const loadModel = () => {
        welcomedRef.current = true;
        if (mounted.current && listenEngine(lang) === "local") preloadWhisper(lang);
      };
      if (modeRef.current === "speech") say(welcome).finally(loadModel);
      else loadModel();
      inputRef.current?.focus(); // Wispr Flow types into whatever box has focus
    }, 0);
    const silence = setTimeout(() => {
      if (!heardRef.current && !busy.current && mounted.current) {
        say(t("voice.noSpeech")); // spoken only: the chat keeps just the welcome
      }
    }, SILENCE_MS);

    return () => {
      mounted.current = false;
      clearTimeout(greet);
      clearTimeout(silence);
      clearTimeout(autoSendRef.current);
      const stop = stopListenRef.current;
      stopListenRef.current = null;
      stop?.();
      stopSpeaking();
      releaseMic();
    };
    // opened once per visit; language changes don't restart the conversation
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Browsers without a working recogniser (Firefox, Brave): get the in-browser speech model
  // ready as soon as the panel opens, so the first sentence isn't kept waiting.
  useEffect(() => {
    const off = onWhisperStatus((s) => {
      if (!mounted.current || s.lang !== lang) return;
      if (s.pct != null) setSttPct(s.pct < 100 ? s.pct : null);
      if (s.ready || s.failed) {
        setSttPct(null);
        // The model is ready: start listening now if Speak mode was waiting for it. Not in
        // the middle of a reply being read (the welcome, usually): starting to listen
        // silences the voice, and say() opens the microphone itself when it has finished.
        if (modeRef.current === "speech" && !micOffRef.current && !busy.current && speakingRef.current === 0) {
          startListeningRef.current();
        }
      }
    });
    // (when the panel opens this waits for the welcome: see the greeting above)
    if (welcomedRef.current && listenEngine(lang) === "local") preloadWhisper(lang);
    return off;
  }, [lang]);

  // Escape closes; the page behind doesn't scroll while the panel is open
  useEffect(() => {
    const onKey = (event) => event.key === "Escape" && dismissRef.current();
    document.addEventListener("keydown", onKey);
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = overflow;
    };
  }, [onClose]);

  // keep the newest message in view
  useEffect(() => {
    logRef.current?.lastElementChild?.scrollIntoView({ block: "end", behavior: "smooth" });
  }, [messages]);

  // the undo button counts down
  useEffect(() => {
    if (!undoRef.current) return undefined;
    const timer = setInterval(() => {
      setNow(Date.now());
      if (undoRef.current && Date.now() > undoRef.current.until) undoRef.current = null;
    }, 500);
    return () => clearInterval(timer);
  }, [messages]);

  // ---------- input ----------

  function onType(event) {
    const value = event.target.value;
    setInput(value);
    heardRef.current = true;
    clearTimeout(autoSendRef.current);
    if (modeRef.current === "speech" && value.trim()) {
      setStatus("waiting");
      autoSendRef.current = setTimeout(() => sendRef.current(value, "speech"), AUTO_SEND_MS);
    } else if (status === "waiting") {
      setStatus("ready");
    }
  }

  function onKeyDown(event) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      send(input, mode);
    }
  }

  function changeMode(next) {
    setMode(next);
    store("voxpense.voiceMode", next);
    clearTimeout(autoSendRef.current);
    if (next === "text") stopListening();
    micOffRef.current = false;
    setStatus("ready");
    inputRef.current?.focus();
  }

  function toggleReadAloud() {
    const next = !readAloud;
    setReadAloud(next);
    session.updateSettings({ read_aloud: next }); // this person's setting in the open book
    if (!next) stopSpeaking();
  }

  // ---------- drawing ----------

  const accounts = Object.fromEntries((meta?.accounts ?? []).map((a) => [a.id, a]));
  const categories = Object.fromEntries((meta?.categories ?? []).map((c) => [c.id, c]));
  // shows 10 while "Saved…" is still being read out; the real countdown starts after it
  const undoLeft = undoRef.current ? Math.min(10, Math.max(0, Math.ceil((undoRef.current.until - now) / 1000))) : 0;
  const lastSavedIds = undoRef.current?.ids;
  const askedSomething = messages.some((m) => m.from === "me");
  // only the newest message can still be a question with buttons
  const lastBotId = [...messages].reverse().find((m) => m.from === "bot" && m.kind !== "info")?.id;
  const listening = status === "listening" || status === "recording";
  // While something is downloading or an answer is awaited, every input is locked and a
  // note says why. Never while Vox is only speaking: the user may interrupt it.
  const lockNote =
    sttPct != null
      ? t("voice.waitStt", { pct: sttPct })
      : voicePct != null
      ? t("voice.waitVoice", { pct: voicePct })
      : status === "thinking"
      ? t("voice.waitThinking")
      : status === "transcribing"
      ? t("voice.waitTranscribing")
      : null;
  const locked = lockNote != null;
  // Someone who can only view the book is shown questions to ask, not entries to add.
  const examples = t(session.can.write ? "voice.examples" : "voice.viewerExamples", { returnObjects: true });

  return (
    <div className="vp-root">
      <div className="vp-backdrop" onClick={dismiss} aria-hidden="true" />
      <section className="vp" role="dialog" aria-modal="true" aria-labelledby="vp-title">
        <header className="vp-head">
          <div className="vp-title-row">
            <span className="vp-mic" aria-hidden="true">
              <MicIcon />
            </span>
            <h2 id="vp-title">{t("voice.title")}</h2>
            <button type="button" className="vp-close" onClick={dismiss} aria-label={t("voice.close")}>
              <CloseIcon />
            </button>
          </div>
          <div className="vp-sub">
            <span className={`voice-status is-${status}`} role="status">
              <span className="dot" aria-hidden="true" />
              {sttPct != null
                ? t("voice.status.sttDownload", { pct: sttPct })
                : voicePct != null
                ? t("voice.status.voiceDownload", { pct: voicePct })
                : t(`voice.status.${status}`)}
            </span>
            {/* How this browser hears, when it isn't the browser's own recogniser (helps when testing). */}
            {engineLabel(lang) && <span className="badge" title={t("voice.engineHelp")}>{engineLabel(lang)}</span>}
            {/* Only shown when the AI is off (a clone without a key): the brief allows "key not set". */}
            {engine === "parser" && <span className="badge">{t("voice.engine.parser")}</span>}
            <label className="voice-toggle">
              <input type="checkbox" checked={readAloud} onChange={toggleReadAloud} />
              {t("voice.readAloud")}
            </label>
          </div>
        </header>

        <div className="vp-body">
          <ol className="chat" ref={logRef} role="log" aria-live={readAloud ? "off" : "polite"}>
            {messages.map((m) => (
              <li key={m.id} className={`msg msg-${m.from} msg-${m.kind ?? "text"}`}>
                {m.from === "me" ? (
                  <p className="bubble">
                    {m.how === "speech" && <MicIcon className="how" aria-hidden="true" />}
                    {m.text}
                  </p>
                ) : (
                  <BotMessage
                    m={m}
                    t={t}
                    accounts={accounts}
                    categories={categories}
                    undoLeft={m.kind === "saved" && m.txnIds === lastSavedIds ? undoLeft : 0}
                    latest={m.id === lastBotId}
                    onPick={(o) => send(o.label, mode, { field: m.missing, id: o.id })}
                    onConfirm={save}
                    onCancel={cancel}
                    onUndo={undo}
                    onForm={openForm}
                    onLink={followLink}
                    onFirefoxOk={() => {
                      acceptFirefoxSetup();
                      micOffRef.current = false;
                      lastHeardRef.current = Date.now();
                      startListening(true); // a tap: Firefox shows its set-up popup now
                    }}
                    onFirefoxType={() => changeMode("text")}
                    busy={locked}
                  />
                )}
              </li>
            ))}
          </ol>

          {!askedSomething && Array.isArray(examples) && (
            <section className="vp-try" aria-labelledby="try-title">
              <h3 id="try-title">{t("voice.trySaying")}</h3>
              <div className="vp-chips">
                {examples.map((ex) => (
                  <button key={ex} type="button" className="vp-chip" disabled={locked} onClick={() => send(ex, "text")}>
                    “{ex}”
                  </button>
                ))}
              </div>
            </section>
          )}
        </div>

        <form
          className="composer"
          onSubmit={(e) => {
            e.preventDefault();
            send(input, mode);
          }}
        >
          {locked && (
            <p className="vp-wait" role="status">
              <span className="vp-spinner" aria-hidden="true" />
              {lockNote}
            </p>
          )}
          <div className="composer-row">
            {canListen(lang) && (
              <button
                type="button"
                ref={micBtnRef}
                className={`mic-btn${listening ? " on" : ""}${status === "recording" ? " rec" : ""}`}
                aria-label={t(listening ? "voice.stopListening" : "voice.listen")}
                aria-pressed={listening}
                onClick={() => {
                  if (listening) {
                    micOffRef.current = true; // stays off until tapped again
                    stopListening();
                  } else {
                    micOffRef.current = false;
                    lastHeardRef.current = Date.now();
                    if (firefoxNeedsSetupNote(lang)) acceptFirefoxSetup(); // tapping the mic is a yes
                    startListening(true);
                  }
                }}
                disabled={locked}
              >
                <MicIcon aria-hidden="true" />
              </button>
            )}
            <textarea
              ref={inputRef}
              rows={1}
              value={input}
              onChange={onType}
              onKeyDown={onKeyDown}
              placeholder={t("voice.placeholder")}
              aria-label={t("voice.placeholder")}
              lang={lang}
              disabled={locked}
            />
            <button type="submit" className="btn btn-primary send-btn" disabled={!input.trim() || locked}>
              {t("voice.send")}
            </button>
          </div>
          {status === "waiting" && <div className="autosend" key={input} aria-hidden="true" />}
          <div className="composer-foot">
            <div className="seg seg-small" role="group" aria-label={`${t("voice.modeSpeak")} / ${t("voice.modeType")}`}>
              <button type="button" aria-pressed={mode === "speech"} disabled={locked} onClick={() => changeMode("speech")}>
                {t("voice.modeSpeak")}
              </button>
              <button type="button" aria-pressed={mode === "text"} disabled={locked} onClick={() => changeMode("text")}>
                {t("voice.modeType")}
              </button>
            </div>
            {!canListen(lang) && <p className="muted small">{t("voice.noMic")}</p>}
          </div>
        </form>
      </section>
    </div>
  );
}

function CardBody({ c, t, accounts, categories }) {
  const income = c.type === "INCOME";
  return (
    <>
      <div className="vcard-top">
        <span className={`badge ${income ? "badge-income" : "badge-expense"}`}>
          {t(income ? "voice.income" : "voice.expense")}
        </span>
        <strong className={`vcard-amount ${income ? "income" : "expense"}`}>{formatINR(c.amount)}</strong>
      </div>
      <dl>
        <dt>{t("entry.category")}</dt>
        <dd>
          {categoryName(categories[c.category_id])}
          {c.category_said && <small className="vcard-note">{t("voice.youSaid", { said: c.category_said })}</small>}
        </dd>
        <dt>{t("entry.account")}</dt>
        <dd>
          {accountName(accounts[c.account_id])}
          {c.account_default && (
            <small className="vcard-note">
              {c.account_said ? t("voice.youSaid", { said: c.account_said }) : t("voice.defaultAccount")}
            </small>
          )}
        </dd>
        <dt>{t("entry.date")}</dt>
        <dd>{c.date ? formatDate(c.date) : ""}</dd>
        {c.note && (
          <>
            <dt>{t("entry.note")}</dt>
            <dd>{c.note}</dd>
          </>
        )}
      </dl>
    </>
  );
}

function Bars({ rows, nameOf }) {
  const max = Math.max(...rows.map((r) => Math.abs(r.amount)), 1);
  return (
    <ul className="bars">
      {rows.map((row) => (
        <li key={row.id}>
          <span className="bar-name">{nameOf(row.id)}</span>
          <span className="bar-track" aria-hidden="true">
            <span className="bar-fill" style={{ width: `${Math.max(2, (Math.abs(row.amount) / max) * 100)}%` }} />
          </span>
          <span className="bar-amount">{formatINR(row.amount)}</span>
        </li>
      ))}
    </ul>
  );
}

const ANSWER_LABEL = {
  total_expense: "voice.spent",
  total_income: "voice.received",
  total_balance: "voice.allAccounts",
  left: "voice.leftOver",
  top_category: "voice.topCategory",
  largest_expense: "voice.largest",
  lowest_category: "voice.lowestCategory",
  smallest_expense: "voice.smallest",
  count: "voice.entries",
  top_income_category: "voice.topIncome",
  lowest_income_category: "voice.lowestIncome",
  largest_income: "voice.largestIncome",
  smallest_income: "voice.smallestIncome",
  entries: "voice.entriesFound",
};
const ONE_ENTRY = ["largest_expense", "smallest_expense", "largest_income", "smallest_income"];
const NAMES_CATEGORY = ["top_category", "lowest_category", "top_income_category", "lowest_income_category", ...ONE_ENTRY];

function AnswerBody({ a, t, accounts, categories }) {
  const catName = (id) => categoryName(categories[id]);
  const accName = (id) => accountName(accounts[id]);
  let label = t(ANSWER_LABEL[a.metric] ?? "voice.spent");
  if (a.metric === "balance") label = `${t(a.amount < 0 ? "voice.owed" : "voice.balance")} · ${accName(a.account_id)}`;
  if (NAMES_CATEGORY.includes(a.metric) && a.category_id) {
    label += ` · ${catName(a.category_id)}`;
  }
  if (a.metric === "entries") label = t("voice.entriesFound", { count: a.count ?? 0 });
  const big =
    a.metric === "count" ? String(a.count ?? 0) : formatINR(a.metric === "balance" ? Math.abs(a.amount) : a.amount);
  return (
    <>
      <span className="muted small">
        {label}
        {a.range?.from ? ` · ${formatDate(a.range.from)} – ${formatDate(a.range.to)}` : ""}
      </span>
      <strong className="vcard-amount">{big}</strong>
      {ONE_ENTRY.includes(a.metric) && a.date && (
        <span className="muted small">
          {formatDate(a.date)}
          {a.note ? ` · ${a.note}` : ""}
          {a.account_id ? ` · ${accName(a.account_id)}` : ""}
        </span>
      )}
      {a.metric === "entries" && a.entries?.length > 0 && (
        <ul className="vp-entries">
          {a.entries.map((e) => (
            <li key={e.id}>
              <span className="vp-entry-main">
                {catName(e.category_id)}
                <span className="muted small">
                  {" · "}
                  {formatDate(e.date)} · {accName(e.account_id)}
                  {e.note ? ` · ${e.note}` : ""}
                </span>
              </span>
              <span className={`vp-entry-amt ${e.type === "INCOME" ? "income" : "expense"}`}>{formatINR(e.amount)}</span>
            </li>
          ))}
        </ul>
      )}
      {a.breakdown?.length > 0 && <Bars rows={a.breakdown} nameOf={a.metric === "total_balance" ? accName : catName} />}
    </>
  );
}

function BotMessage({ m, t, accounts, categories, undoLeft, latest, onPick, onConfirm, onCancel, onUndo, onForm, onLink,
  onFirefoxOk, onFirefoxType, busy }) {
  if (m.kind === "confirm") {
    const many = m.cards.length > 1;
    return (
      <div className={`vcard${m.live ? "" : " old"}`}>
        <p className="bubble">{m.text}</p>
        {/* a voice call (loan, payment, transfer) has nothing below its words once answered */}
        {(m.live || m.op !== "call") && <div className="vcard-body">
          {m.changed && <span className="badge">{t("voice.changed")}</span>}
          {m.op === "delete" && <span className="badge badge-expense">{t("voice.deleteEntry")}</span>}
          {m.op === "edit" && <span className="badge badge-accent">{t("voice.editEntry")}</span>}
          {m.op === "edit" && m.original && (
            <p className="vcard-was">
              {t("voice.was", {
                amount: formatINR(m.original.amount),
                category: categoryName(categories[m.original.category_id]),
                account: accountName(accounts[m.original.account_id]),
                date: formatDate(m.original.date),
              })}
            </p>
          )}
          {m.account && (
            <div className="vcard-one">
              <div className="vcard-top">
                <span className="badge badge-accent">{t("voice.newAccount")}</span>
                <strong className="vcard-amount">{m.account.name}</strong>
              </div>
              <dl>
                <dt>{t("accountForm.type")}</dt>
                <dd>{t(`accountTypes.${m.account.type}`)}</dd>
                <dt>{t(["CREDIT_CARD", "LOAN"].includes(m.account.type) ? "voice.owedNow" : "voice.startingBalance")}</dt>
                <dd>{formatINR(m.account.opening ?? 0)}</dd>
              </dl>
            </div>
          )}
          {m.cards.map((c, i) => (
            <div key={i} className={many ? "vcard-item" : "vcard-one"}>
              <CardBody c={c} t={t} accounts={accounts} categories={categories} />
            </div>
          ))}
          {m.unusual && (
            <p className="vcard-warn">
              {m.usual != null && !many ? t("voice.unusual", { usual: formatINR(m.usual) }) : t("voice.unusualShort")}
            </p>
          )}
          {m.live && (
            <div className="btn-row">
              <button type="button" className="btn btn-primary" onClick={onConfirm} disabled={busy}>
                {m.op === "add_account"
                  ? t("voice.confirmAccount")
                  : m.op === "call"
                  ? t("voice.confirmCall")
                  : many
                  ? t("voice.confirmAll", { count: m.cards.length })
                  : t(m.op === "delete" ? "voice.confirmDelete" : m.op === "edit" ? "voice.confirmEdit" : "voice.confirm")}
              </button>
              <button type="button" className="btn btn-ghost" onClick={onCancel} disabled={busy}>
                {t("voice.cancel")}
              </button>
            </div>
          )}
        </div>}
      </div>
    );
  }

  if (m.kind === "answer" && m.answer) {
    return (
      <div className="vcard">
        <p className="bubble">{m.text}</p>
        <div className="vcard-body">
          <AnswerBody a={m.answer} t={t} accounts={accounts} categories={categories} />
        </div>
      </div>
    );
  }

  return (
    <div className="bot-text">
      <p className={`bubble${m.kind === "error" ? " bubble-error" : ""}`}>{m.text}</p>
      {m.kind === "ask" && latest && m.options?.length > 0 && (
        <div className="options">
          {m.options.map((o) => (
            <button key={o.id} type="button" className="btn btn-ghost" onClick={() => onPick(o)} disabled={busy}>
              {o.label}
            </button>
          ))}
        </div>
      )}
      {m.kind === "saved" && undoLeft > 0 && (
        <button type="button" className="btn btn-ghost undo" onClick={onUndo}>
          {t("voice.undo", { seconds: undoLeft })}
        </button>
      )}
      {m.links?.length > 0 && (
        <div className="options">
          {m.links.map((l, i) => (
            <button key={i} type="button" className="btn btn-ghost" onClick={() => onLink(l)}>
              {l.label}
            </button>
          ))}
        </div>
      )}
      {m.offerForm && (
        <button type="button" className="btn btn-primary" onClick={onForm}>
          {t("voice.useForm")}
        </button>
      )}
      {m.kind === "ffsetup" && latest && (
        <div className="btn-row">
          <button type="button" className="btn btn-primary" onClick={onFirefoxOk}>
            {t("voice.firefoxOk")}
          </button>
          <button type="button" className="btn btn-ghost" onClick={onFirefoxType}>
            {t("voice.firefoxType")}
          </button>
        </div>
      )}
    </div>
  );
}
