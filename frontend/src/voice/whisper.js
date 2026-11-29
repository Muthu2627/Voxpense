// The page's side of whisper.worker.js: start the model download early, and turn one
// recorded sentence into words. See whisper.worker.js for how it works.

let worker = null;
let nextId = 1;
const waiting = new Map(); // run id -> {resolve, reject}
const listeners = new Set(); // ({lang, pct}) while downloading, ({lang, ready, device}) when done
const state = {}; // lang -> "loading" | "ready" | "failed"
const devices = {}; // lang -> "webgpu" | "wasm" once ready
const problems = {}; // lang -> why the model could not be loaded

// Firefox's WebGPU returned empty or wrong text from Whisper (29 Nov test) while the same
// recording worked on Gemini: there Whisper runs on the processor. "voxpense.whisperDevice"
// = "wasm" in localStorage forces the processor anywhere (for testing).
const IS_FIREFOX = typeof navigator !== "undefined" && /firefox|fxios/i.test(navigator.userAgent);

function gpuAllowed() {
  try {
    if (localStorage.getItem("voxpense.whisperDevice") === "wasm") return false;
  } catch {
    // no storage: use the default
  }
  return !IS_FIREFOX;
}

export function canRunWhisper() {
  return typeof Worker !== "undefined" && typeof WebAssembly !== "undefined";
}

function getWorker() {
  if (!worker) {
    worker = new Worker(new URL("./whisper.worker.js", import.meta.url), { type: "module" });
    worker.onmessage = (event) => {
      const msg = event.data;
      if (msg.type === "progress") listeners.forEach((fn) => fn({ lang: msg.lang, pct: msg.pct }));
      else if (msg.type === "ready") {
        state[msg.lang] = "ready";
        devices[msg.lang] = msg.device;
        listeners.forEach((fn) => fn({ lang: msg.lang, ready: true, device: msg.device }));
      } else if (msg.type === "load-error") {
        state[msg.lang] = "failed";
        problems[msg.lang] = msg.message;
        listeners.forEach((fn) => fn({ lang: msg.lang, failed: true }));
      } else if (msg.id && waiting.has(msg.id)) {
        const { resolve, reject } = waiting.get(msg.id);
        waiting.delete(msg.id);
        if (msg.type === "text") resolve(msg.text);
        else reject(new Error(msg.message));
      }
    };
    worker.onerror = (event) => {
      waiting.forEach(({ reject }) => reject(new Error(event.message || "whisper worker failed")));
      waiting.clear();
    };
  }
  return worker;
}

/** Follow the download: fn({lang, pct}) and fn({lang, ready|failed}). Returns an unsubscribe. */
export function onWhisperStatus(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

/** "webgpu" (graphics card, fast), "wasm" (processor) or null before the model is ready. */
export function whisperDevice(lang) {
  return devices[lang] || null;
}

/** Why Whisper could not load for `lang` (an error message), or null. */
export function whisperProblem(lang) {
  return problems[lang] || null;
}

export function whisperState(lang) {
  return state[lang] || "none";
}

/** Start downloading the model for `lang` ("ta" / "en") now, so it is ready when the user speaks. */
export function preloadWhisper(lang) {
  if (!canRunWhisper() || state[lang] === "loading" || state[lang] === "ready") return;
  state[lang] = "loading";
  getWorker().postMessage({ type: "load", lang, allowGpu: gpuAllowed() });
}

/** 16 kHz mono samples -> the words said. */
export function transcribeLocally(samples, lang) {
  preloadWhisper(lang);
  const id = nextId++;
  return new Promise((resolve, reject) => {
    waiting.set(id, { resolve, reject });
    getWorker().postMessage({ type: "run", id, lang, audio: samples, allowGpu: gpuAllowed() }, [samples.buffer]);
  });
}
