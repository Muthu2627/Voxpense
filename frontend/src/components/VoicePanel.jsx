import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import {
  askAi,
  closeAiRequest,
  createTransaction,
  deleteTransactionByVoice,
  getMeta,
  undoTransaction,
  updateTransaction,
} from "../api/index.js";
import CloseIcon from "../assets/svgs/close.svg?react";
import MicIcon from "../assets/svgs/mic.svg?react";
import "./VoicePanel.css";
import { accountName } from "../utils/accounts.js";
import { categoryName } from "../utils/categories.js";
import { formatDate } from "../utils/date.js";
import { formatINR } from "../utils/money.js";
import { canListen, listen } from "../voice/listen.js";
import { speak, stopSpeaking } from "../voice/speak.js";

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
  yes: ["yes", "yeah", "yep", "ok", "okay", "save", "save it", "confirm", "correct", "sure", "சரி", "ஆமா", "ஆமாம்",
    "ஆம்", "சேமி", "சேமிங்க", "சேவ்", "ஓகே", "போடு", "போடுங்க", "sari", "seri", "aama", "aamaa", "podu", "haan"],
  no: ["no", "nope", "cancel", "don't", "வேண்டாம்", "வேணாம்", "இல்லை", "இல்ல", "ரத்து", "venam", "vendam",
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
  const [mode, setMode] = useState(() => (readStored("voxpense.voiceMode", "speech") === "text" ? "text" : "speech"));
  const [readAloud, setReadAloud] = useState(() => readStored("voxpense.readAloud", "1") !== "0");
  const [now, setNow] = useState(Date.now());

  // Conversation state lives in refs: async handlers always see the latest.
  const conv = useRef(freshConversation());
  const undoRef = useRef(null); // { op, ids, original, source, until } of the last voice save, change or delete
  const lastHeardRef = useRef(Date.now()); // the last time anything was said, typed or replied
  const micOffRef = useRef(false); // the user tapped the mic off: don't reopen it by itself
  const busy = useRef(false);
  const stopListenRef = useRef(null);
  const autoSendRef = useRef(null);
  const heardRef = useRef(false); // the user said or typed something since opening
  const textOnlyShown = useRef(false);
  const mounted = useRef(true);
  const modeRef = useRef(mode);
  const readAloudRef = useRef(readAloud);
  const logRef = useRef(null);
  const inputRef = useRef(null);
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

  const startListening = useCallback(() => {
    if (!canListen() || busy.current || !mounted.current) return;
    stopSpeaking();
    // A recogniser left over from before (it can die silently) is replaced, never waited for.
    stopListenRef.current = null;
    setStatus("listening");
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
        setStatus((s) => (s === "listening" ? "ready" : s));
        if (finalText) {
          sendRef.current(finalText, "speech");
          return;
        }
        // The recogniser gave up on silence: open it again until a minute of quiet.
        if (modeRef.current === "speech" && !micOffRef.current && !busy.current &&
            Date.now() - lastHeardRef.current < KEEP_LISTENING_MS) {
          setTimeout(() => {
            if (mounted.current && !stopListenRef.current && !busy.current && !micOffRef.current) {
              startListeningRef.current();
            }
          }, 250);
        }
      },
      onError: (code) => {
        if (!mounted.current) return;
        if (code === "not-allowed" || code === "service-not-allowed") {
          add({ from: "bot", kind: "info", text: t("voice.micBlocked") });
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
        const used = await speak(text, inLang, {
          onProgress: (pct) => mounted.current && setVoicePct(pct < 100 ? pct : null),
        });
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
    const { requestId, op, targetId, original, source } = conv.current;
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
      onDataChanged?.();
      // The undo time starts once "Saved… say undo" has been read out.
      const done = { op, ids, original, source, until: Date.now() + 20 * UNDO_MS };
      undoRef.current = done;
      setNow(Date.now());
      const savedText = t(op === "edit" ? "voice.savedEdit" : op === "delete" ? "voice.savedDelete" : "voice.saved");
      add({ from: "bot", kind: "saved", text: savedText, txnIds: ids });
      busy.current = false;
      await say(savedText, { listenAfter: false });
      if (undoRef.current === done) undoRef.current = { ...done, until: Date.now() + UNDO_MS };
      setNow(Date.now());
      if (mounted.current && modeRef.current === "speech" && !micOffRef.current) startListening();
    } catch {
      busy.current = false;
      if (ids.length) onDataChanged?.(); // some were saved before the failure
      add({ from: "bot", kind: "error", text: t("voice.saveFailed") });
      say(t("voice.saveFailed"));
    }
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
      if (last.op === "edit") await updateTransaction(last.ids[0], bodyOf(last.original, last.source));
      else if (last.op === "delete") await createTransaction(bodyOf(last.original, last.source));
      else for (const id of last.ids) await undoTransaction(id);
      onDataChanged?.();
      const undoneText = t(last.op === "edit" ? "voice.undoneEdit" : last.op === "delete" ? "voice.undoneDelete" : "voice.undone");
      add({ from: "bot", kind: "info", text: undoneText });
      say(undoneText);
    } catch {
      add({ from: "bot", kind: "error", text: t("voice.offline") });
    }
  }

  async function close() {
    const { requestId, awaitingConfirm, pending, items } = conv.current;
    if (requestId && (awaitingConfirm || pending || items)) closeAiRequest(requestId, "CANCELLED").catch(() => {});
    await say(t("voice.closing"), { listenAfter: false });
    onClose();
  }

  function handleReply(out) {
    if (out.engine !== "tap") setEngine(out.engine); // a tapped button used no engine; keep the last one
    const c = conv.current;
    if (out.speak_text) c.history.push({ role: "assistant", text: out.speak_text });
    const many = out.cards?.length > 1;

    if (out.action === "control") {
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
        i18n.changeLanguage(out.target);
        add({ from: "bot", kind: "info", text: out.speak_text });
        say(out.speak_text, { inLang: out.target });
        return;
      }
      if (out.intent === "confirm" && c.awaitingConfirm) save();
      else if (out.intent === "cancel" && (c.awaitingConfirm || c.pending || c.items)) cancel();
      else if (out.intent === "undo") undo();
      else if (out.intent === "close") close();
      else say(t(c.awaitingConfirm ? "voice.confirmAgain" : "voice.hello"));
      return;
    }

    if (out.action === "ask") {
      c.requestId = out.request_id;
      c.pending = many ? null : out.card;
      c.items = many ? out.cards : null;
      c.itemIndex = many ? out.item_index : null;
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
      add({ from: "bot", kind: "answer", text: out.speak_text, answer: out.answer });
      say(out.speak_text);
    } else if (out.error_code === "not_understood" && c.awaitingConfirm) {
      // A card is waiting: keep it and ask the yes/no again, however many times.
      c.requestId = out.request_id;
      add({ from: "bot", kind: "error", text: t("voice.confirmAgain") });
      say(t("voice.confirmAgain"));
    } else if (out.error_code === "not_understood" && (c.fails < 1 || c.pending || c.items)) {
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

  async function send(raw, how, pick) {
    const text = (raw ?? "").trim();
    if (!text || busy.current) return;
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
      if (conv.current.awaitingConfirm && said(text, WORDS.yes)) return save();
      if (conv.current.awaitingConfirm && said(text, WORDS.no)) return cancel();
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
        op: c.op !== "create" ? c.op : undefined,
        target_id: c.op !== "create" ? c.targetId : undefined,
        original: c.op !== "create" ? c.original : undefined,
        history: c.history.slice(-6),
        pick,
      });
      c.history.push({ role: "user", text });
      busy.current = false;
      if (mounted.current) handleReply(out);
    } catch {
      busy.current = false;
      if (!mounted.current) return;
      add({ from: "bot", kind: "error", text: t("voice.offline") });
      say(t("voice.offline"));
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
        setMeta(data);
        setEngine((e) => e ?? data.ai_engine);
      })
      .catch(() => {});

    // Deferred so React's development double-mount doesn't greet twice.
    const greet = setTimeout(() => {
      add({ from: "bot", kind: "info", text: t("voice.hello") });
      if (modeRef.current === "speech") say(t("voice.speakNow"));
      inputRef.current?.focus(); // Wispr Flow types into whatever box has focus
    }, 0);
    const silence = setTimeout(() => {
      if (!heardRef.current && !busy.current && mounted.current) {
        add({ from: "bot", kind: "info", text: t("voice.noSpeech") });
        say(t("voice.noSpeech"));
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
    };
    // opened once per visit; language changes don't restart the conversation
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Escape closes; the page behind doesn't scroll while the panel is open
  useEffect(() => {
    const onKey = (event) => event.key === "Escape" && onClose();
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
    store("voxpense.readAloud", next ? "1" : "0");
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
  const listening = status === "listening";
  const examples = t("voice.examples", { returnObjects: true });

  return (
    <div className="vp-root">
      <div className="vp-backdrop" onClick={onClose} aria-hidden="true" />
      <section className="vp" role="dialog" aria-modal="true" aria-labelledby="vp-title">
        <header className="vp-head">
          <div className="vp-title-row">
            <span className="vp-mic" aria-hidden="true">
              <MicIcon />
            </span>
            <h2 id="vp-title">{t("voice.title")}</h2>
            <button type="button" className="vp-close" onClick={onClose} aria-label={t("voice.close")}>
              <CloseIcon />
            </button>
          </div>
          <div className="vp-sub">
            <span className={`voice-status is-${status}`} role="status">
              <span className="dot" aria-hidden="true" />
              {voicePct != null ? t("voice.status.voiceDownload", { pct: voicePct }) : t(`voice.status.${status}`)}
            </span>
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
                    busy={status === "thinking"}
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
                  <button key={ex} type="button" className="vp-chip" onClick={() => send(ex, "text")}>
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
          <div className="composer-row">
            {canListen() && (
              <button
                type="button"
                className={`mic-btn${listening ? " on" : ""}`}
                aria-label={t(listening ? "voice.stopListening" : "voice.listen")}
                aria-pressed={listening}
                onClick={() => {
                  if (listening) {
                    micOffRef.current = true; // stays off until tapped again
                    stopListening();
                  } else {
                    micOffRef.current = false;
                    lastHeardRef.current = Date.now();
                    startListening();
                  }
                }}
                disabled={status === "thinking"}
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
            />
            <button type="submit" className="btn btn-primary send-btn" disabled={!input.trim() || status === "thinking"}>
              {t("voice.send")}
            </button>
          </div>
          {status === "waiting" && <div className="autosend" key={input} aria-hidden="true" />}
          <div className="composer-foot">
            <div className="seg seg-small" role="group" aria-label={`${t("voice.modeSpeak")} / ${t("voice.modeType")}`}>
              <button type="button" aria-pressed={mode === "speech"} onClick={() => changeMode("speech")}>
                {t("voice.modeSpeak")}
              </button>
              <button type="button" aria-pressed={mode === "text"} onClick={() => changeMode("text")}>
                {t("voice.modeType")}
              </button>
            </div>
            {!canListen() && <p className="muted small">{t("voice.noMic")}</p>}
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
};

function AnswerBody({ a, t, accounts, categories }) {
  const catName = (id) => categoryName(categories[id]);
  const accName = (id) => accountName(accounts[id]);
  let label = t(ANSWER_LABEL[a.metric] ?? "voice.spent");
  if (a.metric === "balance") label = `${t(a.amount < 0 ? "voice.owed" : "voice.balance")} · ${accName(a.account_id)}`;
  if (["top_category", "lowest_category", "largest_expense", "smallest_expense"].includes(a.metric) && a.category_id) {
    label += ` · ${catName(a.category_id)}`;
  }
  const big =
    a.metric === "count" ? String(a.count ?? 0) : formatINR(a.metric === "balance" ? Math.abs(a.amount) : a.amount);
  return (
    <>
      <span className="muted small">
        {label}
        {a.range?.from ? ` · ${formatDate(a.range.from)} – ${formatDate(a.range.to)}` : ""}
      </span>
      <strong className="vcard-amount">{big}</strong>
      {(a.metric === "largest_expense" || a.metric === "smallest_expense") && a.date && (
        <span className="muted small">
          {formatDate(a.date)}
          {a.note ? ` · ${a.note}` : ""}
          {a.account_id ? ` · ${accName(a.account_id)}` : ""}
        </span>
      )}
      {a.breakdown?.length > 0 && <Bars rows={a.breakdown} nameOf={a.metric === "total_balance" ? accName : catName} />}
    </>
  );
}

function BotMessage({ m, t, accounts, categories, undoLeft, latest, onPick, onConfirm, onCancel, onUndo, onForm, busy }) {
  if (m.kind === "confirm") {
    const many = m.cards.length > 1;
    return (
      <div className={`vcard${m.live ? "" : " old"}`}>
        <p className="bubble">{m.text}</p>
        <div className="vcard-body">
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
                {many
                  ? t("voice.confirmAll", { count: m.cards.length })
                  : t(m.op === "delete" ? "voice.confirmDelete" : m.op === "edit" ? "voice.confirmEdit" : "voice.confirm")}
              </button>
              <button type="button" className="btn btn-ghost" onClick={onCancel} disabled={busy}>
                {t("voice.cancel")}
              </button>
            </div>
          )}
        </div>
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
      {m.offerForm && (
        <button type="button" className="btn btn-primary" onClick={onForm}>
          {t("voice.useForm")}
        </button>
      )}
    </div>
  );
}
