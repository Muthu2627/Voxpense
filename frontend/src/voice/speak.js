// Reading replies aloud, in this order:
//   1. the device's own voice for the language (speechSynthesis, free, instant)
//   2. where the device has none (or it stays silent): Gemini's voice on the server
//      (POST /api/tts), when the server has the Gemini key. About 5 seconds for a new
//      sentence; repeated sentences come from the server's cache at once.
//   3. Tamil only, when the server can't: a bundled Tamil voice (Meta MMS-TTS, run in a
//      worker with Transformers.js, so the page never freezes). Downloaded once, about
//      38 MB; cached after that. Licence CC-BY-NC: fine for the hackathon, replace
//      before selling.
//   4. text only: the reply stays on screen.
//
// The server writes amounts in words ("இருநூறு ரூபாய்"), so every voice reads
// them right; the bundled voice cannot read digits or English letters.

import { textToSpeech } from "../api/index.js";
import { tamilize } from "./tamilize.js";

const synth = typeof window !== "undefined" ? window.speechSynthesis : null;

let voices = [];
function loadVoices() {
  voices = synth ? synth.getVoices() : [];
  return voices;
}
if (synth) {
  loadVoices();
  synth.addEventListener?.("voiceschanged", loadVoices);
}

// Voices arrive late on some browsers (Chrome loads them after the page).
function voicesReady() {
  if (!synth || voices.length) return Promise.resolve(voices);
  return new Promise((resolve) => {
    const done = () => resolve(loadVoices());
    synth.addEventListener?.("voiceschanged", done, { once: true });
    setTimeout(done, 1200);
  });
}

function deviceVoice(lang) {
  const tag = lang === "ta" ? "ta-IN" : "en-IN";
  const norm = (v) => v.lang.replace("_", "-").toLowerCase();
  const exact = voices.filter((v) => norm(v) === tag.toLowerCase());
  const loose = voices.filter((v) => norm(v).startsWith(lang));
  // A voice on the device before one streamed from the internet: the streamed ones
  // (Chrome's "Google ..." voices) stutter and break off when the connection or the
  // machine is busy.
  const local = (list) => list.find((v) => v.localService);
  return local(exact) || local(loose) || exact[0] || loose[0] || null;
}

/** Which voice a reply in `lang` will use: "device", "bundled" or "none". */
export async function voiceFor(lang) {
  await voicesReady();
  if (deviceVoice(lang)) return "device";
  if (lang === "ta") return "bundled";
  // English with no English voice listed (Brave hides the list): the browser's default voice.
  return synth ? "device" : "none";
}

// ---------- bundled Tamil voice (in a worker: tts.worker.js) ----------

let ttsWorker = null;
let ready = null; // Promise resolved once the model is loaded in the worker
let nextId = 1;
const waiting = new Map(); // id -> {resolve, reject}
const progressListeners = new Set();
let audioCtx = null;
let playing = null; // the AudioBufferSourceNode being played
// Bumped by stopSpeaking(): a reply still being prepared by the bundled voice
// (it takes a few seconds) is dropped instead of playing over the mic.
let generation = 0;

function worker() {
  if (!ttsWorker) {
    ttsWorker = new Worker(new URL("./tts.worker.js", import.meta.url), { type: "module" });
    ttsWorker.onmessage = (event) => {
      const msg = event.data;
      if (msg.type === "progress") progressListeners.forEach((fn) => fn(msg.pct));
      else if (msg.id && waiting.has(msg.id)) {
        const { resolve, reject } = waiting.get(msg.id);
        waiting.delete(msg.id);
        if (msg.type === "audio") resolve(msg);
        else reject(new Error(msg.message));
      }
    };
  }
  return ttsWorker;
}

function loadTamilVoice(onProgress) {
  if (onProgress) progressListeners.add(onProgress);
  if (!ready) {
    ready = new Promise((resolve, reject) => {
      const w = worker();
      const onReady = (event) => {
        if (event.data.type === "ready") {
          w.removeEventListener("message", onReady);
          resolve();
        } else if (event.data.type === "load-error") {
          w.removeEventListener("message", onReady);
          ready = null; // try again next time
          reject(new Error(event.data.message));
        }
      };
      w.addEventListener("message", onReady);
      w.postMessage({ type: "load" });
    });
  }
  return ready.finally(() => onProgress && progressListeners.delete(onProgress));
}

function synthesize(text) {
  const id = nextId++;
  return new Promise((resolve, reject) => {
    waiting.set(id, { resolve, reject });
    worker().postMessage({ type: "speak", id, text });
  });
}

async function speakBundled(text, onProgress) {
  const mine = generation;
  await loadTamilVoice(onProgress);
  // Only Tamil letters can be voiced: English words ("SBI Savings", "Cash") are first
  // written the way they sound in Tamil letters (tamilize.js), then anything else is dropped.
  const tamilOnly = tamilize(text).replace(/[^஀-௿\s,.?!]/g, " ").replace(/\s+/g, " ").trim();
  if (!tamilOnly) return;
  // Sentence by sentence: the first one plays while the next is being prepared.
  const pieces = chunks(tamilOnly).map((piece) => synthesize(piece));
  audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
  if (audioCtx.state === "suspended") await audioCtx.resume();
  for (const next of pieces) {
    const out = await next;
    if (mine !== generation) return; // stopped while it was being prepared
    const buffer = audioCtx.createBuffer(1, out.audio.length, out.rate);
    buffer.copyToChannel(out.audio, 0);
    await new Promise((resolve) => {
      const source = audioCtx.createBufferSource();
      source.buffer = buffer;
      source.connect(audioCtx.destination);
      source.onended = resolve;
      playing = source;
      source.start();
    });
    playing = null;
    if (mine !== generation) return;
  }
}

// ---------- device voice ----------
//
// Browser quirks handled here (each one made replies silent somewhere):
//   - Chrome drops an utterance that is garbage-collected before it ends, and then
//     never fires `end`: every utterance is kept in `alive` until it finishes.
//   - Chrome sometimes stays "paused" after the tab was in the background, and an
//     utterance queued right after cancel() can be lost: resume() first, and wait a
//     moment after a cancel.
//   - Chrome's online Google voices stop after about 15 seconds: long replies are read
//     sentence by sentence.
//   - If `start` or `end` never arrives (no voice, autoplay blocked, a stuck engine),
//     a timer gives up, so the mic still opens again.
//   - Brave and some Linux browsers list no voices at all: English is still spoken
//     with the browser's default voice instead of falling back to text only.

const alive = new Set();
let lastCancel = 0;
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/**
 * Split a reply into pieces of at most ~180 characters, at sentence or comma breaks.
 * Short sentences stay together in one piece: each piece is a separate utterance, and
 * the join between two is where the voice stumbles ("Good morning, Shobana." then a
 * broken "What shall I note down?").
 */
export function chunks(text, max = 180) {
  const sentences = text.match(/[^.?!।;]+[.?!।;]*\s*/g) || [text];
  const out = [];
  let piece = "";
  const flush = () => {
    if (piece) out.push(piece);
    piece = "";
  };
  for (const raw of sentences) {
    let part = raw.trim();
    if (!part) continue;
    if (piece && piece.length + 1 + part.length <= max) {
      piece += ` ${part}`;
      continue;
    }
    flush();
    while (part.length > max) {
      const cut = Math.max(part.lastIndexOf(", ", max), part.lastIndexOf(" ", max));
      const at = cut > 40 ? cut + 1 : max;
      out.push(part.slice(0, at).trim());
      part = part.slice(at).trim();
    }
    piece = part;
  }
  flush();
  return out;
}

function speakPiece(text, lang, rate, mine) {
  return new Promise((resolve) => {
    if (mine !== generation) return resolve("stopped");
    const u = new SpeechSynthesisUtterance(text);
    u.lang = lang === "ta" ? "ta-IN" : "en-IN";
    u.rate = rate;
    const voice = deviceVoice(lang);
    if (voice) {
      u.voice = voice;
      u.lang = voice.lang;
    }
    alive.add(u);
    let started = false;
    let startTimer = null;
    let endTimer = null;
    const done = (how) => {
      clearTimeout(startTimer);
      clearTimeout(endTimer);
      alive.delete(u);
      resolve(how);
    };
    u.onstart = () => {
      started = true;
      clearTimeout(startTimer);
    };
    u.onend = () => done("spoken");
    u.onerror = (event) => {
      if (event.error === "interrupted" || event.error === "canceled") done("stopped");
      else done(started ? "error" : "silent"); // "not-allowed" = no user tap yet (autoplay rule)
    };
    // No start within 4 s: the browser won't speak (blocked, or no usable voice).
    startTimer = setTimeout(() => !started && done("silent"), 4000);
    // Never wait longer than the text could possibly take.
    endTimer = setTimeout(() => done("spoken"), 4000 + text.length * 120 / rate);
    synth.resume();
    synth.speak(u);
  });
}

async function speakDevice(text, lang, rate, mine) {
  if (synth.speaking || synth.pending) {
    synth.cancel();
    lastCancel = Date.now();
  }
  const sinceCancel = Date.now() - lastCancel;
  if (sinceCancel < 120) await wait(120 - sinceCancel); // speaking right after cancel() is sometimes dropped in Chrome
  let anySpoken = false;
  for (const piece of chunks(text)) {
    const how = await speakPiece(piece, lang, rate, mine);
    if (how === "spoken") anySpoken = true;
    if (how === "stopped") return true;
    if (how === "silent" && !anySpoken) return false;
  }
  return true;
}

/** Stop whatever is being read out. */
export function stopSpeaking() {
  generation += 1;
  if (synth?.speaking || synth?.pending) {
    synth.cancel();
    lastCancel = Date.now();
  }
  try {
    playing?.stop();
  } catch {
    // already finished
  }
  playing = null;
}

// ---------- Gemini's voice on the server (POST /api/tts) ----------

let serverTts = false; // the server can read aloud (GET /api/meta: tts_available)

/** Called once /api/meta has loaded. */
export function setServerTts(available) {
  serverTts = Boolean(available);
}

async function fetchServerVoice(text, lang) {
  const out = await textToSpeech(text, lang);
  audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
  return audioCtx.decodeAudioData(out.audio.slice(0));
}

/** Read `text` with the server's voice. Throws when it can't; resolves once read (or stopped). */
async function speakServer(text, lang, mine) {
  // Long replies in pieces (the route takes up to 600 characters), all asked for at once
  // and played in order; a short reply is one piece.
  const pieces = text.length > 550 ? chunks(text, 500) : [text];
  const fetches = pieces.map((piece) => fetchServerVoice(piece, lang));
  fetches.slice(1).forEach((f) => f.catch(() => {})); // a later failure is handled in the loop
  for (let i = 0; i < fetches.length; i += 1) {
    let buffer;
    try {
      buffer = await fetches[i];
    } catch (error) {
      if (i === 0) throw error; // nothing was said yet: the next voice reads the reply
      return;
    }
    if (mine !== generation) return; // stopped while it was being fetched
    if (audioCtx.state === "suspended") await audioCtx.resume().catch(() => {});
    await new Promise((resolve) => {
      const source = audioCtx.createBufferSource();
      source.buffer = buffer;
      source.connect(audioCtx.destination);
      source.onended = resolve;
      playing = source;
      source.start();
    });
    playing = null;
    if (mine !== generation) return;
  }
}

/**
 * Read `text` aloud in `lang` ("ta" or "en"). Resolves when it has finished,
 * with the voice used: "device", "server", "bundled" or "none" (text only).
 *   onProgress(percent) while the bundled Tamil voice downloads the first time.
 *
 * Order: the device's own voice; where it has none for the language or stays silent,
 * Gemini's voice on the server (when it has the key); only then the open-source voice
 * in the browser (Tamil only); else text only.
 */
export async function speak(text, lang, { rate = 0.95, onProgress } = {}) {
  stopSpeaking();
  if (!text) return "none";
  const mine = generation;
  const kind = await voiceFor(lang);
  if (mine !== generation) return "none"; // stopped meanwhile
  if (kind === "device") {
    if (await speakDevice(text, lang, rate, mine)) return "device";
    // the browser would not speak (or its Tamil voice is listed but silent): the server next
  }
  if (serverTts) {
    try {
      await speakServer(text, lang, mine);
      return "server";
    } catch (error) {
      if (mine !== generation) return "none";
      if (error.code === "tts_unavailable") serverTts = false; // no key after all: don't ask again
      console.warn("The server voice failed; trying the voice in this browser.", error);
    }
  }
  if (lang !== "ta") return "none"; // no open-source English voice: text only
  if (kind === "bundled" || kind === "device") {
    try {
      await speakBundled(text, onProgress);
      return "bundled";
    } catch (error) {
      console.warn("Bundled Tamil voice failed; showing text only.", error);
    }
  }
  return "none";
}
