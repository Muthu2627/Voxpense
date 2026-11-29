// Recording one sentence, for browsers whose own recogniser is missing or fails
// (Firefox, Brave, Safari with Siri off). The words are then worked out by Whisper in
// the browser (whisper.js) or, as a backup, by the server (POST /api/stt).
//
// The microphone is recorded with the Web Audio API, which every modern browser
// has (Chrome, Edge, Firefox, Safari, Brave): nothing to install, only the usual
// "allow microphone" prompt. A simple loudness check finds the end of the
// sentence (PAUSE_MS of quiet after speech); the sound is handed over as 16 kHz samples.

const TARGET_RATE = 16000;
const PAUSE_MS = 2200; // quiet after speech that ends the sentence (Tamil speakers pause mid-sentence)
const NOTHING_MS = 8000; // nothing said at all: give up
const MAX_MS = 15000; // one sentence is never longer than this
const FRAME_MS = 50;
const PREVIEW_MS = 1500; // live words: transcribe what has been said so far this often

export function canRecord() {
  return Boolean(
    typeof window !== "undefined" &&
      navigator.mediaDevices?.getUserMedia &&
      (window.AudioContext || window.webkitAudioContext)
  );
}

/** Float32 chunks at `rate` -> one Float32Array at 16 kHz (each output sample averages the
 *  input samples it covers: a simple low-pass). Whisper takes this directly. */
export function toSamples16k(chunks, rate) {
  const total = chunks.reduce((n, c) => n + c.length, 0);
  const ratio = rate / TARGET_RATE;
  const outLen = Math.floor(total / ratio);
  const out = new Float32Array(outLen);
  let chunkIndex = 0;
  let offset = 0;
  let read = 0;
  const next = () => {
    while (chunkIndex < chunks.length && offset >= chunks[chunkIndex].length) {
      chunkIndex += 1;
      offset = 0;
    }
    read += 1;
    if (chunkIndex >= chunks.length) return 0;
    return chunks[chunkIndex][offset++];
  };
  for (let i = 0; i < outLen; i += 1) {
    const end = Math.floor((i + 1) * ratio);
    let sum = 0;
    let n = 0;
    while (read < end) {
      sum += next();
      n += 1;
    }
    out[i] = Math.max(-1, Math.min(1, n ? sum / n : 0));
  }
  return out;
}

/** 16 kHz samples -> 16 kHz mono 16-bit WAV bytes (for POST /api/stt). */
export function encodeWav(samples) {
  const pcm = new Int16Array(samples.length);
  for (let i = 0; i < samples.length; i += 1) pcm[i] = samples[i] < 0 ? samples[i] * 0x8000 : samples[i] * 0x7fff;
  const buffer = new ArrayBuffer(44 + pcm.length * 2);
  const view = new DataView(buffer);
  const text = (pos, str) => [...str].forEach((ch, k) => view.setUint8(pos + k, ch.charCodeAt(0)));
  text(0, "RIFF");
  view.setUint32(4, 36 + pcm.length * 2, true);
  text(8, "WAVE");
  text(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true); // PCM
  view.setUint16(22, 1, true); // mono
  view.setUint32(24, TARGET_RATE, true);
  view.setUint32(28, TARGET_RATE * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  text(36, "data");
  view.setUint32(40, pcm.length * 2, true);
  new Int16Array(buffer, 44).set(pcm);
  return new Uint8Array(buffer);
}

// ---------- when has the person stopped speaking? ----------

/**
 * Tells speech from the room's background by loudness, frame by frame.
 * The background level is learned all the time: it follows quiet moments fast and loud
 * ones very slowly, so a fan, traffic or a noisy microphone is soon treated as silence
 * even while the person talks (the first version learned it only before speech started,
 * so on a noisy microphone the background counted as speech and the sentence never ended).
 * Speech must start clearly above the background (3x) and counts as over when the level
 * drops back near it (1.8x) - two thresholds, so a breath mid-sentence doesn't end it.
 *   push(rms, ms) -> { spoke, quietMs, level }
 */
export function createVad() {
  let floor = null;
  let loudRun = 0;
  let spoke = false;
  let quietMs = 0;
  let speechMs = 0;
  return {
    push(rms, ms) {
      if (floor === null) floor = rms;
      floor = rms < floor ? floor * 0.6 + rms * 0.4 : floor * 0.997 + rms * 0.003;
      const start = Math.max(0.012, floor * 3);
      const stay = Math.max(0.008, floor * 1.8);
      const loud = rms > (spoke ? stay : start);
      if (loud) {
        loudRun += 1;
        quietMs = 0;
        if (loudRun >= 3) spoke = true; // a click or a cough is not speech
        if (spoke) speechMs += ms;
      } else {
        loudRun = 0;
        quietMs += ms;
      }
      return { spoke, quietMs, speechMs, level: Math.min(1, rms / Math.max(0.04, start * 3)) };
    },
    seed(samples) {
      // the moment before recording (the microphone is already open): a first guess at the background
      for (const frame of samples) {
        const rms = rmsOf(frame);
        floor = floor === null ? rms : Math.min(floor, rms);
      }
    },
  };
}

// The last sentence recorded, kept so Settings can play it back ("is the microphone fine?").
let lastRecording = null;

/** {samples (16 kHz), at, inputRate, peak} of the last recorded sentence, or null. */
export function getLastRecording() {
  return lastRecording;
}

function peakOf(samples) {
  let peak = 0;
  for (let i = 0; i < samples.length; i += 1) peak = Math.max(peak, Math.abs(samples[i]));
  return peak;
}

function rmsOf(data) {
  let sum = 0;
  for (let i = 0; i < data.length; i += 1) sum += data[i] * data[i];
  return Math.sqrt(sum / data.length);
}

// ---------- one microphone for the whole visit ----------
// Opening the microphone takes a moment, and the first words were lost when it was
// opened for every sentence. So it is opened once and kept until the panel closes
// (releaseMic). Between sentences the sound is not kept, only the last PREROLL_MS,
// so a sentence started right after a reply still has its first word.

const PREROLL_MS = 700;
let mic = null; // Promise of { stream, ctx, source, node, rate, sink }

function openMic() {
  if (mic) return mic;
  mic = navigator.mediaDevices
    // The browser's own clean-up stays on (turning noise suppression off left Firefox with
    // almost silent recordings); echo cancellation keeps the app's own voice out.
    .getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } })
    .then((stream) => {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      const ctx = new Ctx();
      const source = ctx.createMediaStreamSource(stream);
      // ScriptProcessor is old but works everywhere without an extra worklet file.
      const node = ctx.createScriptProcessor(2048, 1, 1);
      const state = { stream, ctx, source, node, rate: ctx.sampleRate, sink: null, preroll: [] };
      const keep = Math.ceil((PREROLL_MS / 1000) * ctx.sampleRate / 2048);
      node.onaudioprocess = (event) => {
        const data = new Float32Array(event.inputBuffer.getChannelData(0));
        if (state.sink) state.sink(data);
        else {
          state.preroll.push(data);
          if (state.preroll.length > keep) state.preroll.shift();
        }
      };
      // Some browsers only run the processor when it leads to the speakers; a muted gain makes
      // sure nothing is ever played (Firefox's echo cancellation would otherwise remove the voice).
      const mute = ctx.createGain();
      mute.gain.value = 0;
      source.connect(node);
      node.connect(mute);
      mute.connect(ctx.destination);
      if (ctx.state === "suspended") ctx.resume().catch(() => {});
      return state;
    })
    .catch((error) => {
      mic = null;
      throw error;
    });
  return mic;
}

/** Close the microphone (the panel closed). */
export function releaseMic() {
  const pending = mic;
  mic = null;
  pending
    ?.then((m) => {
      m.sink = null;
      try {
        m.node.disconnect();
        m.source.disconnect();
      } catch {
        // already disconnected
      }
      m.stream.getTracks().forEach((track) => track.stop());
      m.ctx.close().catch(() => {});
    })
    .catch(() => {});
}

let active = null;

/**
 * Same contract as listen() in listen.js:
 *   onEnd(text) once ("" if nothing was said), onError(code),
 *   onBusy() when recording is over and the words are being worked out,
 *   onLevel(0..1) about 20 times a second while recording (for a level meter),
 *   onText(words so far) when `preview` (a fast transcriber) is given, every PREVIEW_MS.
 * Returns stop(): ends the recording now and transcribes what was said.
 */
export function record({ lang, onEnd, onError, onBusy, onLevel, onText, onSpeech, transcribe, preview }) {
  if (active) active.abort();

  let ended = false;
  let m = null;
  let timer = null;
  const chunks = [];
  const vad = createVad();
  let previewing = false;
  let heard = { spoke: false, quietMs: 0, speechMs: 0 };
  let audioMs = 0; // how much sound has arrived (counted from the sound itself, not the clock)

  const detach = () => {
    clearInterval(timer);
    if (m && m.sink === sink) m.sink = null;
    if (active === handle) active = null;
    onLevel?.(0);
  };

  const finish = async (send) => {
    if (ended) return;
    ended = true;
    detach();
    if (!send || !heard.spoke || !chunks.length) {
      onEnd?.("");
      return;
    }
    onBusy?.();
    const samples = toSamples16k(chunks, m.rate);
    lastRecording = { samples: samples.slice(), at: Date.now(), inputRate: m.rate, peak: peakOf(samples) };
    try {
      const text = await transcribe(samples, lang);
      onEnd?.(text || "");
    } catch (error) {
      onError?.(error?.code === "stt_unavailable" ? "stt-unavailable" : "network");
      onEnd?.("");
    }
  };

  function sink(data) {
    if (ended) return;
    chunks.push(data);
    const ms = (data.length / m.rate) * 1000;
    audioMs += ms;
    heard = vad.push(rmsOf(data), ms);
    onLevel?.(heard.level);
    if (heard.spoke) onSpeech?.();
  }

  const handle = {
    abort() {
      ended = true;
      detach();
    },
  };
  active = handle;

  openMic()
    .then((opened) => {
      if (ended) return;
      m = opened;
      vad.seed(m.preroll);
      chunks.push(...m.preroll); // the start of a sentence said a moment early
      m.preroll = [];
      m.sink = sink;
      if (m.ctx.state === "suspended") m.ctx.resume().catch(() => {});
      let lastPreview = 0;
      timer = setInterval(() => {
        if (heard.spoke && heard.quietMs > PAUSE_MS) finish(true);
        else if (!heard.spoke && audioMs > NOTHING_MS) finish(false);
        else if (audioMs > MAX_MS) finish(true);
        else if (preview && heard.spoke && audioMs - lastPreview > PREVIEW_MS && !previewing) {
          // words so far, shown while the person is still talking (fast engines only)
          lastPreview = audioMs;
          previewing = true;
          preview(toSamples16k(chunks, m.rate), lang)
            .then((text) => !ended && text && onText?.(text))
            .catch(() => {})
            .finally(() => {
              previewing = false;
            });
        }
      }, FRAME_MS);
    })
    .catch((error) => {
      ended = true;
      detach();
      const name = error?.name || "";
      onError?.(name === "NotAllowedError" || name === "SecurityError" ? "not-allowed" : "audio-capture");
      onEnd?.("");
    });

  return () => finish(true);
}
