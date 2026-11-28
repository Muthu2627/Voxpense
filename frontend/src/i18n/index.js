import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import en from "./en.js";
import ta from "./ta.js";

// App languages. Hindi is listed in Settings as coming soon.
export const LANGUAGES = [
  { code: "ta", label: "தமிழ்" },
  { code: "en", label: "English" },
];

const STORAGE_KEY = "voxpense.lang";

// The chosen language is remembered on this device. Browsers can refuse
// storage (private mode), so every access is guarded.
function savedLanguage() {
  try {
    const code = localStorage.getItem(STORAGE_KEY);
    return LANGUAGES.some((l) => l.code === code) ? code : "en";
  } catch {
    return "en";
  }
}

i18n.use(initReactI18next).init({
  resources: { en: { translation: en }, ta: { translation: ta } },
  lng: savedLanguage(),
  fallbackLng: "en", // a line missing in Tamil shows in English
  interpolation: { escapeValue: false }, // React already escapes text
});

function applyLanguage(code) {
  document.documentElement.lang = code;
  try {
    localStorage.setItem(STORAGE_KEY, code);
  } catch {
    // not saved; the choice still holds until the page is reloaded
  }
}
applyLanguage(i18n.language);
i18n.on("languageChanged", applyLanguage);

// Locale for dates: Tamil month and weekday names in Tamil, Indian English otherwise.
export function dateLocale() {
  return i18n.language === "ta" ? "ta-IN" : "en-IN";
}

export default i18n;
