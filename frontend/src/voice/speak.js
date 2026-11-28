// Reading replies aloud, in this order:
//   1. the device's own voice for the language (speechSynthesis, free, instant)
//   2. Tamil only: a bundled Tamil voice (Meta MMS-TTS, run in the browser with
//      Transformers.js). Downloaded once, about 38 MB, on the first Tamil reply
//      on a device without a Tamil voice; the browser caches it after that.
//      Licence CC-BY-NC: fine for the hackathon, replace before selling.
//   3. text only: the reply stays on screen.
//
// The server writes amounts in words ("இருநூறு ரூபாய்"), so every voice reads
// them right; the bundled voice cannot read digits or English letters.

const TAMIL_MODEL = "payam1394/traxlate-mms-tts-tam";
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
  return (
    voices.find((v) => norm(v) === tag.toLowerCase()) ||
    voices.find((v) => norm(v).startsWith(lang)) ||
    null
  );
}

/** Which voice a reply in `lang` will use: "device", "bundled" or "none". */
export async function voiceFor(lang) {
  await voicesReady();
  if (deviceVoice(lang)) return "device";
  return lang === "ta" ? "bundled" : "none";
}

// ---------- bundled Tamil voice ----------

let tamilTts = null; // Promise of the Transformers.js pipeline, created once
let audioCtx = null;
let playing = null; // the AudioBufferSourceNode being played
// Bumped by stopSpeaking(): a reply still being prepared by the bundled voice
// (it takes a few seconds) is dropped instead of playing over the mic.
let generation = 0;

function loadTamilVoice(onProgress) {
  if (!tamilTts) {
    tamilTts = import("@huggingface/transformers")
      .then(({ pipeline, env }) => {
        env.allowLocalModels = false; // always from the Hugging Face hub, cached by the browser
        const seen = {};
        return pipeline("text-to-speech", TAMIL_MODEL, {
          dtype: "q8",
          progress_callback: (p) => {
            if (p.status !== "progress" || !p.total) return;
            seen[p.file] = [p.loaded, p.total];
            const [loaded, total] = Object.values(seen).reduce(([a, b], [l, t]) => [a + l, b + t], [0, 0]);
            onProgress?.(Math.round((loaded / total) * 100));
          },
        });
      })
      .catch((error) => {
        tamilTts = null; // try again next time
        throw error;
      });
  }
  return tamilTts;
}

async function speakBundled(text, onProgress) {
  const mine = generation;
  const tts = await loadTamilVoice(onProgress);
  // Only Tamil letters can be voiced; drop the rest so it doesn't stumble.
  const tamilOnly = text.replace(/[^஀-௿\s,.?!]/g, " ").replace(/\s+/g, " ").trim();
  if (!tamilOnly) return;
  const out = await tts(tamilOnly);
  if (mine !== generation) return; // stopped while it was being prepared
  audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
  if (audioCtx.state === "suspended") await audioCtx.resume();
  const buffer = audioCtx.createBuffer(1, out.audio.length, out.sampling_rate);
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
}

// ---------- device voice ----------

function speakDevice(text, lang, rate) {
  return new Promise((resolve) => {
    const u = new SpeechSynthesisUtterance(text);
    u.lang = lang === "ta" ? "ta-IN" : "en-IN";
    u.rate = rate;
    const voice = deviceVoice(lang);
    if (voice) u.voice = voice;
    u.onend = resolve;
    u.onerror = resolve;
    synth.speak(u);
  });
}

/** Stop whatever is being read out. */
export function stopSpeaking() {
  generation += 1;
  synth?.cancel();
  try {
    playing?.stop();
  } catch {
    // already finished
  }
  playing = null;
}

/**
 * Read `text` aloud in `lang` ("ta" or "en"). Resolves when it has finished,
 * with the voice used: "device", "bundled" or "none" (text only).
 *   onProgress(percent) while the bundled Tamil voice downloads the first time.
 */
export async function speak(text, lang, { rate = 0.95, onProgress } = {}) {
  stopSpeaking();
  if (!text) return "none";
  const mine = generation;
  const kind = await voiceFor(lang);
  if (mine !== generation) return "none"; // stopped meanwhile
  if (kind === "device") {
    await speakDevice(text, lang, rate);
    return "device";
  }
  if (kind === "bundled") {
    try {
      await speakBundled(text, onProgress);
      return "bundled";
    } catch (error) {
      console.warn("Bundled Tamil voice failed; showing text only.", error);
    }
  }
  return "none";
}
