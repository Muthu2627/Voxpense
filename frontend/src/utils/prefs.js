// Small choices remembered in the browser.
//
// Language, auto-listen and read-aloud are settings of the signed-in person in
// the current book: the server keeps them (GET/PATCH /api/settings) and the
// session copies them here whenever a book loads. The copies exist so the
// login screen opens in the last language and code outside React can read them.

const AUTO_LISTEN = "voxpense.autoListen";
const READ_ALOUD = "voxpense.readAloud";
const BOOK_ID = "voxpense.bookId";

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

/** "Read replies aloud" in the voice panel: on unless turned off. */
export function getReadAloud() {
  return read(READ_ALOUD) !== "0";
}

export function setReadAloud(on) {
  write(READ_ALOUD, on ? "1" : "0");
}

/** The book this browser last had open (sent to the server as X-Book-Id). */
export function getBookId() {
  const id = Number(read(BOOK_ID));
  return Number.isInteger(id) && id > 0 ? id : null;
}

export function setBookId(id) {
  if (id) write(BOOK_ID, String(id));
  else {
    try {
      localStorage.removeItem(BOOK_ID);
    } catch {
      // nothing to forget
    }
  }
}
