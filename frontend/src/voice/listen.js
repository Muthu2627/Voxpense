// Speech to text with the browser's own recogniser (Web Speech API).
// Chrome and Edge have it (Android and desktop); Firefox and some in-app
// browsers don't, and then the panel works by typing or Wispr Flow.
// It needs HTTPS or localhost.
//
// The recogniser's own end-of-speech is quick (under a second of quiet), which
// cuts people off mid-sentence. So it runs in continuous mode and we decide when
// the sentence is over: PAUSE_MS of quiet after the last word.

const Recognition = typeof window !== "undefined" ? window.SpeechRecognition || window.webkitSpeechRecognition : null;

const PAUSE_MS = 2500; // quiet after speech that ends the sentence
const NOTHING_MS = 8000; // nothing said at all: give up

let active = null; // the one recogniser running; a new listen() replaces it

export function canListen() {
  return Boolean(Recognition);
}

/**
 * Listen for one sentence.
 *   lang      "ta" or "en": the app language. Tamil is listened for as ta-IN,
 *             which also catches everyday English words (lunch, cash, bank).
 *   onText    (text) for every partial result, to show it in the text box
 *   onEnd     (finalText) once, when listening stops ("" if nothing was heard)
 *   onError   (code) "not-allowed" (mic blocked), "audio-capture" (no mic),
 *             "network" (speech service unreachable), ...
 * Returns stop(), which ends listening and delivers what was heard so far.
 */
export function listen({ lang, onText, onEnd, onError }) {
  if (active) active.abort(); // never two at once: Chrome refuses to start a second one

  const rec = new Recognition();
  rec.lang = lang === "ta" ? "ta-IN" : "en-IN";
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
    if (event.error !== "no-speech" && event.error !== "aborted") onError?.(event.error);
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
