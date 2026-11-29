// English words written the way they sound in Tamil letters, for the bundled Tamil
// voice, which can only read Tamil script: "SBI Savings" -> "எஸ் பி ஐ சேவிங்ஸ்",
// "Canara Bank" -> "கனரா பேங்க்". Without this the voice skipped every English word
// (account names, "Cash", "UPI") in a Tamil reply.
//
//   1. words people say often: a fixed list (bank, cash, card, gpay, ...)
//   2. short capitals (SBI, HDFC, UPI): letter by letter, as people say them
//   3. anything else: sounded out letter group by letter group (good enough for names)

const WORDS = {
  bank: "பேங்க்", banks: "பேங்க்", cash: "கேஷ்", card: "கார்டு", credit: "கிரெடிட்", debit: "டெபிட்",
  savings: "சேவிங்ஸ்", saving: "சேவிங்", account: "அக்கவுண்ட்", accounts: "அக்கவுண்ட்ஸ்", current: "கரண்ட்",
  wallet: "வாலட்", loan: "லோன்", gold: "கோல்டு", chit: "சீட்டு", fund: "ஃபண்ட்", fd: "எஃப் டி",
  gpay: "ஜி பே", google: "கூகுள்", pay: "பே", phonepe: "ஃபோன் பே", phone: "ஃபோன்", paytm: "பேடிஎம்",
  amazon: "அமேசான்", flipkart: "ஃப்ளிப்கார்ட்", swiggy: "ஸ்விக்கி", zomato: "சொமாட்டோ", uber: "ஊபர்", ola: "ஓலா",
  canara: "கனரா", indian: "இந்தியன்", overseas: "ஓவர்சீஸ்", state: "ஸ்டேட்", union: "யூனியன்", axis: "ஆக்ஸிஸ்",
  kotak: "கோட்டக்", federal: "ஃபெடரல்", karur: "கரூர்", vysya: "வைஸ்யா", city: "சிட்டி", post: "போஸ்ட்",
  office: "ஆஃபீஸ்", india: "இந்தியா", of: "ஆஃப்", and: "அண்ட்", the: "த", my: "மை", home: "ஹோம்",
  salary: "சாலரி", pension: "பென்ஷன்", petrol: "பெட்ரோல்", diesel: "டீசல்", lunch: "லஞ்ச்", dinner: "டின்னர்",
  breakfast: "பிரேக்ஃபாஸ்ட்", tea: "டீ", coffee: "காபி", bus: "பஸ்", auto: "ஆட்டோ", bill: "பில்", rent: "ரெண்ட்",
  recharge: "ரீசார்ஜ்", shopping: "ஷாப்பிங்", medical: "மெடிக்கல்", school: "ஸ்கூல்", fees: "ஃபீஸ்",
  netflix: "நெட்ஃபிளிக்ஸ்", vox: "வாக்ஸ்", voxpense: "வாக்ஸ்பென்ஸ்", ok: "ஓகே", okay: "ஓகே", wispr: "விஸ்பர்",
  flow: "ஃப்ளோ", form: "ஃபார்ம்", list: "லிஸ்ட்", undo: "அன்டூ", yes: "எஸ்", no: "நோ", family: "ஃபேமிலி",
  personal: "பர்சனல்", business: "பிசினஸ்", shop: "ஷாப்", house: "ஹவுஸ்", new: "நியூ", main: "மெயின்",
  money: "மணி", pocket: "பாக்கெட்", grocery: "க்ரோசரி", groceries: "க்ரோசரீஸ்", store: "ஸ்டோர்", stores: "ஸ்டோர்ஸ்",
  mart: "மார்ட்", market: "மார்க்கெட்", kitchen: "கிச்சன்", fuel: "ஃப்யூயல்", travel: "டிராவல்", food: "ஃபுட்",
  dining: "டைனிங்", insurance: "இன்சூரன்ஸ்", tax: "டாக்ஸ்", gift: "கிஃப்ட்", refund: "ரீஃபண்ட்",
  cashback: "கேஷ்பேக்", other: "அதர்", income: "இன்கம்", expense: "எக்ஸ்பென்ஸ்", entry: "என்ட்ரி", fare: "ஃபேர்",
  daughter: "டாட்டர்", son: "சன்", wife: "வைஃப்", husband: "ஹஸ்பண்ட்", mom: "மாம்", dad: "டாட்", mobile: "மொபைல்",
  mahindra: "மஹிந்திரா", hdfc: "ஹெச் டி எஃப் சி", sbi: "எஸ் பி ஐ", icici: "ஐ சி ஐ சி ஐ", upi: "யு பி ஐ",
  emi: "இ எம் ஐ", lic: "எல் ஐ சி", iob: "ஐ ஓ பி", kvb: "கே வி பி", tmb: "டி எம் பி", pnb: "பி என் பி",
};

const LETTERS = {
  a: "ஏ", b: "பி", c: "சி", d: "டி", e: "ஈ", f: "எஃப்", g: "ஜி", h: "ஹெச்", i: "ஐ", j: "ஜே", k: "கே", l: "எல்",
  m: "எம்", n: "என்", o: "ஓ", p: "பி", q: "க்யூ", r: "ஆர்", s: "எஸ்", t: "டி", u: "யு", v: "வி", w: "டபிள்யூ",
  x: "எக்ஸ்", y: "வை", z: "இசட்",
};

// consonant groups -> Tamil consonant (without its vowel)
const CONS = [
  ["sh", "ஷ"], ["ch", "ச"], ["th", "த"], ["ph", "ஃப"], ["ck", "க"], ["kh", "க"], ["gh", "க"], ["dh", "த"],
  ["bh", "ப"], ["k", "க"], ["g", "க"], ["j", "ஜ"], ["t", "ட"], ["d", "ட"], ["n", "ன"], ["p", "ப"], ["b", "ப"],
  ["m", "ம"], ["y", "ய"], ["r", "ர"], ["l", "ல"], ["v", "வ"], ["w", "வ"], ["s", "ஸ"], ["h", "ஹ"], ["f", "ஃப"],
  ["z", "ஸ"], ["q", "க"], ["c", "க"], ["x", "க்ஸ"],
];
// vowel groups -> [on its own, as a sign after a consonant]
const VOWELS = [
  ["ee", "ஈ", "ீ"], ["ea", "ஈ", "ீ"], ["oo", "ஊ", "ூ"], ["ai", "ஏ", "ே"], ["ay", "ஏ", "ே"], ["ey", "ஏ", "ே"],
  ["au", "ஆ", "ா"], ["aw", "ஆ", "ா"], ["ou", "அவு", "வு"], ["ow", "ஓ", "ோ"], ["oa", "ஓ", "ோ"], ["ie", "ஈ", "ீ"],
  ["a", "அ", ""], ["e", "எ", "ெ"], ["i", "இ", "ி"], ["o", "ஒ", "ொ"], ["u", "உ", "ு"],
];
const VIRAMA = "்";

function soundOut(word) {
  let w = word.toLowerCase().replace(/(.)\1/g, "$1"); // double letters once
  w = w.replace(/([^aeiou])(ey|y)$/, "$1ee"); // money, grocery: a final "ee" sound
  // a final silent "e" makes the vowel before it long: phone, home, rate
  const silentE = /[^aeiou][aeiou][^aeiouwy]e$/.test(w);
  if (silentE) w = w.slice(0, -1);
  let out = "";
  let i = 0;
  let pending = null; // a consonant waiting for its vowel
  const flush = () => {
    if (pending) out += pending + VIRAMA;
    pending = null;
  };
  while (i < w.length) {
    const vowel = VOWELS.find(([v]) => w.startsWith(v, i));
    if (vowel) {
      let [, alone, sign] = vowel;
      const last = i + vowel[0].length >= w.length;
      if (last && vowel[0] === "a" && w.length > 3) [alone, sign] = ["ஆ", "ா"]; // Kavitha, Priya
      if (silentE && last && vowel[0].length === 1) {
        // long vowel for the silent-e pattern
        [alone, sign] = { a: ["ஏ", "ே"], e: ["ஈ", "ீ"], i: ["ஐ", "ை"], o: ["ஓ", "ோ"], u: ["ஊ", "ூ"] }[vowel[0]];
      }
      if (pending) {
        out += pending + sign;
        pending = null;
      } else {
        out += alone;
      }
      i += vowel[0].length;
      continue;
    }
    const cons = CONS.find(([c]) => w.startsWith(c, i));
    if (!cons) {
      i += 1;
      continue;
    }
    flush();
    let letter = cons[1];
    if (cons[0] === "c" && /[eiy]/.test(w[i + 1] || "")) letter = "ஸ"; // city, cinema
    if (cons[0] === "n" && i === 0) letter = "ந"; // a word starting with n
    if (cons[0] === "g" && /[eiy]/.test(w[i + 1] || "") && i === 0) letter = "ஜ"; // general
    if (letter.endsWith(VIRAMA + "ஸ")) {
      // x = க்ஸ
      out += letter.slice(0, -1);
      pending = "ஸ";
    } else {
      pending = letter;
    }
    i += cons[0].length;
  }
  flush();
  return out;
}

export function tamilWord(word) {
  const lower = word.toLowerCase();
  if (WORDS[lower]) return WORDS[lower];
  // SBI, HDFC, UPI, EMI, LIC: said letter by letter
  if (/^[A-Z]{2,5}$/.test(word) || (/^[a-z]{2,4}$/.test(lower) && !/[aeiou]/.test(lower))) {
    return [...lower].map((ch) => LETTERS[ch] || "").join(" ");
  }
  return soundOut(word);
}

// ---------- numbers in Tamil words (same rules as tamil_words in backend templates.py) ----------
// The bundled voice can't read digits, so dates ("நவம்பர் 15"), "30 வினாடிக்குள்", counts and
// ₹ amounts were skipped. 250 -> இருநூற்று ஐம்பது, 1500 -> ஆயிரத்து ஐநூறு, 150000 -> ஒரு லட்சத்து ஐம்பது ஆயிரம்.

const TA_ONES = ["", "ஒன்று", "இரண்டு", "மூன்று", "நான்கு", "ஐந்து", "ஆறு", "ஏழு", "எட்டு", "ஒன்பது", "பத்து",
  "பதினொன்று", "பன்னிரண்டு", "பதின்மூன்று", "பதினான்கு", "பதினைந்து", "பதினாறு", "பதினேழு", "பதினெட்டு", "பத்தொன்பது"];
const TA_TENS = ["", "", "இருபது", "முப்பது", "நாற்பது", "ஐம்பது", "அறுபது", "எழுபது", "எண்பது", "தொண்ணூறு"];
const TA_TENS_J = ["", "", "இருபத்து", "முப்பத்து", "நாற்பத்து", "ஐம்பத்து", "அறுபத்து", "எழுபத்து", "எண்பத்து", "தொண்ணூற்று"];
const TA_HUNDREDS = ["", "நூறு", "இருநூறு", "முந்நூறு", "நானூறு", "ஐநூறு", "அறுநூறு", "எழுநூறு", "எண்ணூறு", "தொள்ளாயிரம்"];
const TA_HUNDREDS_J = ["", "நூற்று", "இருநூற்று", "முந்நூற்று", "நானூற்று", "ஐநூற்று", "அறுநூற்று", "எழுநூற்று",
  "எண்ணூற்று", "தொள்ளாயிரத்து"];

function below1000(n) {
  const h = Math.floor(n / 100);
  const r = n % 100;
  const parts = [];
  if (h) parts.push(r ? TA_HUNDREDS_J[h] : TA_HUNDREDS[h]);
  if (r >= 20) {
    const t = Math.floor(r / 10);
    const o = r % 10;
    parts.push(o ? `${TA_TENS_J[t]} ${TA_ONES[o]}` : TA_TENS[t]);
  } else if (r) {
    parts.push(TA_ONES[r]);
  }
  return parts.join(" ");
}

/** A whole number in Tamil words: 18400 -> பதினெட்டு ஆயிரத்து நானூறு. */
export function tamilNumber(value) {
  let n = Math.round(Math.abs(value));
  if (n === 0) return "பூஜ்யம்";
  const crore = Math.floor(n / 10_000_000);
  n %= 10_000_000;
  const lakh = Math.floor(n / 100_000);
  n %= 100_000;
  const thousand = Math.floor(n / 1000);
  n %= 1000;
  const parts = [];
  const scales = [
    [crore, "கோடி", "கோடியே", lakh || thousand || n],
    [lakh, "லட்சம்", "லட்சத்து", thousand || n],
    [thousand, "ஆயிரம்", "ஆயிரத்து", n],
  ];
  for (const [count, word, joined, more] of scales) {
    if (!count) continue;
    const scale = more ? joined : word;
    if (count === 1) parts.push(word === "ஆயிரம்" ? scale : `ஒரு ${scale}`);
    else parts.push(`${count >= 1000 ? tamilNumber(count) : below1000(count)} ${scale}`);
  }
  if (n) parts.push(below1000(n));
  return parts.join(" ");
}

function numbersToTamil(text) {
  return text
    .replace(/₹\s*([\d,]+(?:\.\d+)?)/g, (_, num) => `${num} ரூபாய்`)
    .replace(/(\d+)\s*%/g, (_, num) => `${num} சதவீதம்`)
    .replace(/\d[\d,]*(?:\.\d+)?/g, (num) => {
      const [whole, frac] = num.replace(/,/g, "").split(".");
      const words = tamilNumber(Number(whole));
      return frac && Number(frac) ? `${words} புள்ளி ${[...frac].map((d) => tamilNumber(Number(d))).join(" ")}` : words;
    });
}

/** Replace every English word and every number in `text` with Tamil words; Tamil stays as it is. */
export function tamilize(text) {
  return numbersToTamil(text)
    .replace(/[A-Za-z]+/g, (word) => tamilWord(word))
    .replace(/&/g, " மற்றும் ");
}
