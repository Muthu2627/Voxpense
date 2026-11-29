// The bundled Tamil voice (Meta MMS-TTS via Transformers.js), in a worker. It used to run
// on the page itself, and preparing each reply froze the page for seconds ("Page
// unresponsive" in Chrome, which has no Tamil voice of its own on Windows).
//
// Messages in:  {type: "load"}              -> {type: "progress", pct}..., {type: "ready"} | {type: "load-error", message}
//               {type: "speak", id, text}    -> {type: "audio", id, audio, rate} | {type: "error", id, message}
// `text` must be Tamil letters only (speak.js prepares it).

import { env, pipeline } from "@huggingface/transformers";

env.allowLocalModels = false; // always from the Hugging Face hub, cached by the browser

const TAMIL_MODEL = "payam1394/traxlate-mms-tts-tam";
let loading = null;

function load() {
  if (!loading) {
    const seen = {};
    loading = pipeline("text-to-speech", TAMIL_MODEL, {
      dtype: "q8",
      progress_callback: (p) => {
        if (p.status !== "progress" || !p.total) return;
        seen[p.file] = [p.loaded, p.total];
        const [done, total] = Object.values(seen).reduce(([a, b], [l, t]) => [a + l, b + t], [0, 0]);
        self.postMessage({ type: "progress", pct: Math.round((done / total) * 100) });
      },
    }).catch((error) => {
      loading = null; // try again next time
      throw error;
    });
  }
  return loading;
}

self.onmessage = async (event) => {
  const { type, id, text } = event.data;
  if (type === "load") {
    try {
      await load();
      self.postMessage({ type: "ready" });
    } catch (error) {
      self.postMessage({ type: "load-error", message: String(error?.message || error) });
    }
    return;
  }
  if (type === "speak") {
    try {
      const tts = await load();
      const out = await tts(text);
      const audio = out.audio instanceof Float32Array ? out.audio : Float32Array.from(out.audio);
      self.postMessage({ type: "audio", id, audio, rate: out.sampling_rate }, [audio.buffer]);
    } catch (error) {
      self.postMessage({ type: "error", id, message: String(error?.message || error) });
    }
  }
};
