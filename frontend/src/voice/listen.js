// Speech to text. Picked per browser and language, in this order:
//
//   1. The browser's own recogniser (Web Speech API): Chrome, Edge, Safari, and Firefox.
//      Shows words while you speak, needs no key.
//      - Firefox runs it on the computer. Its first use pops up "Set up speech
//        recognition?" (a one-time ~785 MB download): the panel explains this first
//        (firefoxNeedsSetupNote) so the popup is expected, not a surprise.
//      - Firefox's engine does not do Tamil (it typed English words for Tamil speech, and its
//        Tamil set-up never finished in testing), so for Tamil Firefox always goes to 2.
//   2. Where the browser can't (Brave's recogniser always fails, Firefox + Tamil, "Not
//      Now" on Firefox's set-up, Safari with Siri off): the page records the sentence
//      (record.js) and it becomes words by
//      - the server (POST /api/stt, Gemini) when the server has the key: nothing to
//        download, and better with Tamil;
//   3. - only when the server can't (no key, or it fails): Whisper inside the browser
//        (whisper.js; no key, one-time download ~77 MB English / ~250 MB Tamil; live words
//        when it can use the graphics card, slow on the processor).
//      Settings › "Listening in this browser" can force either.
//
// Without any of these the panel works by typing or Wispr Flow. All need HTTPS or localhost.
//
// The recogniser's own end-of-speech is quick (under a second of quiet), which
// cuts people off mid-sentence. So it runs in continuous mode and we decide when
// the sentence is over: PAUSE_MS of quiet after the last word.

import { speechToText } from "../api/index.js";
import { canRecord, encodeWav, record, releaseMic } from "./record.js";
import { canRunWhisper, transcribeLocally, whisperDevice, whisperProblem, whisperState } from "./whisper.js";

export { releaseMic };

const Recognition = typeof window !== "undefined" ? window.SpeechRecognition || window.webkitSpeechRecognition : null;
// Brave has the recogniser object, but Google's speech service refuses it.
const IS_BRAVE = typeof navigator !== "undefined" && Boolean(navigator.brave);
export const IS_FIREFOX = typeof navigator !== "undefined" && /firefox|fxios/i.test(navigator.userAgent);

const PAUSE_MS = 2500; // quiet after speech that ends the sentence
const NOTHING_MS = 8000; // nothing said at all: give up
// Settings › "Listening in this browser": "auto" (default), "local" (Whisper) or "server" (Gemini).
const PREF_KEY = "voxpense.sttEngine";
const FIREFOX_OK_KEY = "voxpense.firefoxSpeechOk"; // the user has seen the note and agreed to set it up

let serverStt = false; // POST /api/stt works (GET /api/meta: stt_available)
// The browser's recogniser failed. Remembered for this tab (sessionStorage), so a reload
// goes straight to recording instead of failing, and explaining, all over again.
const BROKEN_KEY = "voxpense.browserSttBroken";
function wasBroken() {
  try {
    return sessionStorage.getItem(BROKEN_KEY) === "1";
  } catch {
    return false;
  }
}
let browserBroken = IS_BRAVE || wasBroken();

/** Called once /api/meta has loaded. */
export function setServerStt(available) {
  serverStt = Boolean(available);
}

export function serverSttAvailable() {
  return serverStt;
}

export function sttPreference() {
  try {
    const value = localStorage.getItem(PREF_KEY);
    return value === "local" || value === "server" ? value : "auto";
  } catch {
    return "auto";
  }
}

export function setSttPreference(value) {
  try {
    localStorage.setItem(PREF_KEY, value === "local" || value === "server" ? value : "auto");
  } catch {
    // remembered for this visit only
  }
}

const tag = (lang) => (lang === "ta" ? "ta-IN" : "en-IN");

/** Can the browser's own recogniser be used for `lang`? */
function useBrowser(lang) {
  if (!Recognition || browserBroken) return false;
  // Firefox and Tamil: its engine typed English for Tamil speech, and although Firefox says Tamil
  // is available, its set-up popup came back every time without finishing (Muthu, 30 Nov). Never.
  if (IS_FIREFOX && lang === "ta") return false;
  return true;
}

/** "local", "server" or "none": how a recorded sentence becomes words. */
function recordWay(lang) {
  if (!canRecord()) return "none";
  const local = canRunWhisper() && whisperState(lang) !== "failed" && !(tooSlow[lang] && serverStt);
  const pref = sttPreference();
  if (pref === "local" && local) return "local";
  if (pref === "server" && serverStt) return "server";
  // auto: Gemini on the server when it has the key; Whisper only when it hasn't
  // (the browser's own recogniser comes before both: see useBrowser)
  if (serverStt) return "server";
  return local ? "local" : "none";
}

/** True when this browser records and transcribes instead of using its own recogniser. */
export function needsRecording(lang = "en") {
  return !useBrowser(lang);
}

export function canListen(lang = "en") {
  return useBrowser(lang) || recordWay(lang) !== "none";
}

/** "browser", "local", "server" or "none": how the next listen() will hear. */
export function listenEngine(lang = "en") {
  return useBrowser(lang) ? "browser" : recordWay(lang);
}

/**
 * Firefox's own recogniser will be used and the user hasn't been told about its one-time
 * set-up yet: the panel shows a note first (Set it up / Type instead).
 */
export function firefoxNeedsSetupNote(lang = "en") {
  if (!IS_FIREFOX || listenEngine(lang) !== "browser") return false;
  try {
    return localStorage.getItem(FIREFOX_OK_KEY) !== "1";
  } catch {
    return true;
  }
}

export function acceptFirefoxSetup() {
  try {
    localStorage.setItem(FIREFOX_OK_KEY, "1");
  } catch {
    // asked again next visit
  }
}

/** Stop using the browser's recogniser for this visit (e.g. "Not Now" on Firefox's set-up). */
export function skipBrowserRecogniser() {
  browserBroken = true;
}

/** A short label for the panel: how this browser hears ("Whisper · GPU", "Gemini", or "" for the browser's own). */
export function engineLabel(lang = "en") {
  const way = listenEngine(lang);
  if (way === "local") {
    const device = whisperDevice(lang);
    return device === "webgpu" ? "Whisper · GPU" : device === "wasm" ? "Whisper · CPU" : "Whisper";
  }
  if (way === "server") return whisperFallbackReason(lang) ? "Gemini (backup)" : "Gemini";
  return IS_FIREFOX ? "Firefox" : "";
}

/**
 * Why the server is used although Whisper was chosen: "too slow", the load error, ...
 * null when it wasn't a fallback.
 */
export function whisperFallbackReason(lang = "en") {
  if (sttPreference() !== "local" || listenEngine(lang) !== "server") return null;
  if (!canRunWhisper()) return "this browser cannot run Whisper";
  return tooSlow[lang] || whisperProblem(lang) || null;
}

const LOCAL_LIMIT_MS = 25000; // a sentence Whisper hasn't finished by then: use the server instead
const tooSlow = {}; // lang -> why Whisper was given up for this visit (too slow, or an error)

// Whisper writes "." or "Thank you." for near-silence: no letters means nothing was heard.
const hasWords = (text) => /[\p{L}\p{N}]/u.test(text || "");

function withinTime(promise, ms) {
  return Promise.race([promise, new Promise((_, reject) => setTimeout(() => reject(new Error("too slow")), ms))]);
}

async function transcribe(samples, lang) {
  if (recordWay(lang) === "local") {
    try {
      const run = transcribeLocally(samples.slice(), lang);
      // the time limit only applies once the model is ready (the first download can take minutes)
      const limit = whisperDevice(lang) === "wasm" ? LOCAL_LIMIT_MS * 2 : LOCAL_LIMIT_MS;
      const text = whisperState(lang) === "ready" ? await withinTime(run, limit) : await run;
      return hasWords(text) ? text : "";
    } catch (error) {
      tooSlow[lang] = String(error?.message || error);
      if (!serverStt) throw error;
      console.warn("Whisper failed or was too slow; using the server.", error);
    }
  }
  try {
    const text = await speechToText(encodeWav(samples), lang);
    return hasWords(text) ? text : "";
  } catch (error) {
    // The server couldn't (busy, over its limit, unreachable): Whisper in the browser is the
    // last resort, for this sentence. Not after Whisper itself already failed in this visit.
    if (!canRunWhisper() || whisperState(lang) === "failed" || tooSlow[lang]) throw error;
    console.warn("The server could not transcribe; using Whisper in the browser.", error);
    const text = await transcribeLocally(samples.slice(), lang);
    return hasWords(text) ? text : "";
  }
}

let active = null; // the one recogniser running; a new listen() replaces it

/**
 * Listen for one sentence.
 *   lang      "ta" or "en": the app language. Tamil is listened for as ta-IN,
 *             which also catches everyday English words (lunch, cash, bank).
 *   onText    (text) for every partial result, to show it in the text box
 *   onEnd     (finalText) once, when listening stops ("" if nothing was heard)
 *   onError   (code) "not-allowed" (mic blocked), "audio-capture" (no mic),
 *             "network" (speech service unreachable), "switched" (the browser's
 *             recogniser failed or was declined; the next listen() records instead), ...
 *   onBusy    () recording way only: recording is over, the words are being worked out
 *   onLevel   (0..1) recording way only: how loud the microphone is, for a level meter
 * Returns stop(), which ends listening and delivers what was heard so far.
 */
export function listen({ lang, onText, onEnd, onError, onBusy, onLevel, onSpeech }) {
  if (active) active.abort(); // never two at once: Chrome refuses to start a second one
  if (!useBrowser(lang)) {
    if (recordWay(lang) !== "none") {
      // Words while you speak: only when Whisper runs on the graphics card (fast enough to repeat).
      const preview = recordWay(lang) === "local" && whisperDevice(lang) === "webgpu" ? transcribeLocally : null;
      return record({ lang, onEnd, onError, onBusy, onLevel, onText, onSpeech, transcribe, preview });
    }
    onError?.("unsupported");
    onEnd?.("");
    return () => {};
  }

  const rec = new Recognition();
  rec.lang = tag(lang);
  rec.interimResults = true;
  rec.continuous = true;
  rec.maxAlternatives = 1;

  let finals = "";
  let interim = "";
  let ended = false;
  let timer = null;
  const heard = () => `${finals} ${interim}`.replace(/\s+/g, " ").trim();

  const wait = (ms) => {
    clearTimeout(timer);
    timer = setTimeout(() => rec.stop(), ms);
  };

  const finish = () => {
    if (ended) return;
    ended = true;
    clearTimeout(timer);
    if (active === handle) active = null;
    onEnd?.(heard());
  };

  rec.onresult = (event) => {
    finals = "";
    interim = "";
    for (let i = 0; i < event.results.length; i += 1) {
      if (event.results[i].isFinal) finals += ` ${event.results[i][0].transcript}`;
      else interim += ` ${event.results[i][0].transcript}`;
    }
    onText?.(heard());
    wait(PAUSE_MS); // the sentence ends after a pause, not at the first breath
  };
  rec.onerror = (event) => {
    // "no-speech" and "aborted" are normal endings, not problems to show
    if (event.error === "no-speech" || event.error === "aborted") return;
    // The browser's speech service is unreachable, switched off or declined (Brave,
    // Safari with Siri off, "Not Now" on Firefox's set-up): record instead from now on.
    const declined = ["network", "service-not-allowed", "language-not-supported"].includes(event.error) ||
      (IS_FIREFOX && event.error === "not-allowed");
    if (declined && recordWay(lang) !== "none") {
      // Said once: a second recogniser that was closing can report the same failure.
      const first = !browserBroken;
      browserBroken = true;
      try {
        sessionStorage.setItem(BROKEN_KEY, "1");
      } catch {
        // remembered for this page only
      }
      if (first) onError?.("switched");
      return;
    }
    if (IS_FIREFOX && declined) {
      onError?.("firefox-setup");
      return;
    }
    onError?.(event.error);
  };
  rec.onend = finish;

  const handle = {
    abort() {
      ended = true; // replaced by a newer listen(): don't deliver anything
      clearTimeout(timer);
      try {
        rec.abort();
      } catch {
        // already stopped
      }
    },
  };
  active = handle;

  try {
    rec.start();
    wait(NOTHING_MS);
  } catch {
    ended = true;
    active = null;
    onError?.("start-failed");
    onEnd?.("");
  }

  return () => {
    clearTimeout(timer);
    try {
      rec.stop(); // onend follows and delivers what was heard
    } catch {
      finish();
    }
  };
}
