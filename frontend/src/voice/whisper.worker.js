// Speech to text inside the browser with Whisper (Transformers.js), in a worker so the
// page never freezes while it works. Used where the browser's own recogniser is missing
// or fails (Firefox, Brave, Safari with Siri off). No key, no server, nothing installed:
// the model is downloaded once from the Hugging Face hub and the browser caches it.
//
// Messages in:  {type: "load", lang}                    -> progress..., {type: "ready", lang, device}
//               {type: "run", id, lang, audio}           -> {type: "text", id, text} or {type: "error", id, message}
// audio is a Float32Array of 16 kHz mono samples.

import { env, pipeline } from "@huggingface/transformers";

env.allowLocalModels = false;

// Tamil needs the bigger model; English is good with the small one. A Tamil-trained
// Whisper (e.g. vasista22/whisper-tamil-small) converted to ONNX can replace "ta" later.
const MODELS = { ta: "onnx-community/whisper-small", en: "onnx-community/whisper-base" };
const LANGUAGE = { ta: "tamil", en: "english" };

const loading = {}; // model id -> Promise of the pipeline

async function bestDevice(allowGpu) {
  if (!allowGpu) return "wasm";
  try {
    if (self.navigator?.gpu && (await self.navigator.gpu.requestAdapter())) return "webgpu";
  } catch {
    // no usable graphics card
  }
  return "wasm";
}

function withinTime(promise, ms) {
  return Promise.race([
    promise,
    new Promise((_, reject) => setTimeout(() => reject(new Error("model start timed out")), ms)),
  ]);
}

let gpuAllowed = true;

function load(lang) {
  const id = MODELS[lang] || MODELS.en;
  if (!loading[id]) {
    const seen = {};
    const progress_callback = (p) => {
      if (p.status !== "progress" || !p.total) return;
      seen[p.file] = [p.loaded, p.total];
      const [done, total] = Object.values(seen).reduce(([a, b], [l, t]) => [a + l, b + t], [0, 0]);
      self.postMessage({ type: "progress", lang, pct: Math.round((done / total) * 100) });
    };
    loading[id] = (async () => {
      const device = await bestDevice(gpuAllowed);
      try {
        const start = pipeline("automatic-speech-recognition", id, {
          device,
          // the graphics card handles full-precision encoding fast; the processor needs smaller numbers
          dtype: device === "webgpu" ? { encoder_model: "fp32", decoder_model_merged: "q4" } : "q8",
          progress_callback,
        });
        // A graphics-card start that never finishes (some browsers) must not leave the user waiting.
        const asr = device === "webgpu" ? await withinTime(start, 240000) : await start;
        return { asr, device };
      } catch (error) {
        if (device !== "webgpu") throw error;
        const asr = await pipeline("automatic-speech-recognition", id, { device: "wasm", dtype: "q8", progress_callback });
        return { asr, device: "wasm" };
      }
    })().catch((error) => {
      delete loading[id];
      throw error;
    });
  }
  return loading[id];
}

self.onmessage = async (event) => {
  const { type, id, lang, audio, allowGpu } = event.data;
  if (allowGpu === false) gpuAllowed = false;
  if (type === "load") {
    try {
      const { device } = await load(lang);
      self.postMessage({ type: "ready", lang, device });
    } catch (error) {
      self.postMessage({ type: "load-error", lang, message: String(error?.message || error) });
    }
    return;
  }
  if (type === "run") {
    try {
      const { asr } = await load(lang);
      const out = await asr(audio, { language: LANGUAGE[lang] || "english", task: "transcribe" });
      self.postMessage({ type: "text", id, text: String(out?.text || "").trim() });
    } catch (error) {
      self.postMessage({ type: "error", id, message: String(error?.message || error) });
    }
  }
};
