// Small per-device choices, remembered in the browser.

const AUTO_LISTEN = "voxpense.autoListen";

function read(key) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null; // storage blocked: behave as if nothing was chosen
  }
}

function write(key, value) {
  try {
    localStorage.setItem(key, value);
  } catch {
    // not remembered; fine for this visit
  }
}

/** "Start listening when the app opens": off unless the user turned it on. */
export function getAutoListen() {
  return read(AUTO_LISTEN) === "1";
}

export function setAutoListen(on) {
  write(AUTO_LISTEN, on ? "1" : "0");
}
