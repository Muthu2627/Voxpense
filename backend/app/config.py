"""Settings read from environment variables.

docker-compose.yml passes these from the .env file next to it. With no .env
(for example a judge's fresh clone) every value falls back to a safe default:
no Gemini key means the rule-based parser is used, and the database is a
SQLite file under ./data that is created on first start.
"""

import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


class Settings:
    def __init__(self) -> None:
        self.gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()
        # Main model, and the backup used when it is rate limited or down. The backup is
        # the previous Flash-Lite: same speed class, same tool calling, and it hears audio
        # too, so the voice route can fall back to it. GEMMA_MODEL is the old name, kept so
        # an existing .env or Render setting still works.
        self.gemini_model: str = os.getenv("GEMINI_MODEL", "").strip() or "gemini-3.5-flash-lite"
        self.gemini_fallback_model: str = (os.getenv("GEMINI_FALLBACK_MODEL", "").strip()
                                           or os.getenv("GEMMA_MODEL", "").strip() or "gemini-3.1-flash-lite")

        # SQLite file by default. Docker sets sqlite:////app/data/voxpense.db
        # (four slashes = absolute path); local dev uses backend/data/voxpense.db.
        default_db = f"sqlite:///{BACKEND_DIR / 'data' / 'voxpense.db'}"
        self.database_url: str = os.getenv("DATABASE_URL", default_db).strip() or default_db

        # "development" or "production". Production disables the reset endpoint
        # unless ALLOW_RESET is set.
        self.app_env: str = os.getenv("APP_ENV", "development").strip().lower()
        self.allow_reset: bool = _env_bool("ALLOW_RESET", self.app_env != "production")

        # Answers to questions: Gemini writes the spoken sentence from the computed facts
        # (app/ai/wording.py); off means the fixed templates speak. Needs the key either way.
        self.ai_wording: bool = _env_bool("AI_WORDING", True)
        # How long an answer waits for Gemini's wording before the template speaks (ms).
        try:
            self.ai_wording_wait_ms: int = max(500, int(os.getenv("AI_WORDING_WAIT_MS", "") or 4000))
        except ValueError:
            self.ai_wording_wait_ms = 4000

        # The words of requests that went wrong (not understood, unfinished, cancelled,
        # corrected) are kept in the usage log so they can be fixed; on by default.
        self.log_missed_text: bool = _env_bool("LOG_MISSED_TEXT", True)
        # Also keep the words of requests that went fine? Off by default for privacy.
        self.log_ai_text: bool = _env_bool("LOG_AI_TEXT", False)

        # Login codes. Two ways in, each switched on by its keys:
        #  - by SMS to a mobile number (the default on the login screen), through Message
        #    Central (otp.py): MC_CUSTOMER_ID and MC_PASSWORD;
        #  - by email, through SMTP (mailer.py): SMTP_HOST, SMTP_USER and SMTP_PASSWORD
        #    (for Gmail: smtp.gmail.com, the address, and an app password), or through
        #    Brevo's web API where SMTP is blocked: BREVO_API_KEY and SMTP_FROM.
        # With neither set there is no way to send a code, so it is shown on the login
        # screen instead (OTP_ON_SCREEN): a fresh copy starts with no keys, but anyone can
        # then sign in as anyone, so a public server must set at least one. A way whose keys
        # are missing while the other's are set is simply not offered (GET /api/auth/methods).
        self.mc_customer_id: str = os.getenv("MC_CUSTOMER_ID", "").strip()
        self.mc_password: str = os.getenv("MC_PASSWORD", "").strip()
        self.mc_country: str = os.getenv("MC_COUNTRY", "").strip().lstrip("+") or "91"
        self.mc_email: str = os.getenv("MC_EMAIL", "").strip()  # the account's email, optional
        self.smtp_host: str = os.getenv("SMTP_HOST", "").strip()
        self.smtp_port: int = int(os.getenv("SMTP_PORT", "").strip() or 587)
        self.smtp_user: str = os.getenv("SMTP_USER", "").strip()
        self.smtp_password: str = os.getenv("SMTP_PASSWORD", "").strip().replace(" ", "")
        self.smtp_from: str = os.getenv("SMTP_FROM", "").strip() or self.smtp_user
        # Some hosts (Render's free plan) block SMTP. With BREVO_API_KEY set, mail goes
        # through Brevo's web API (HTTPS) instead; the sender is SMTP_FROM or SMTP_USER,
        # an address verified in Brevo.
        self.brevo_api_key: str = os.getenv("BREVO_API_KEY", "").strip()
        self.otp_on_screen: bool = _env_bool("OTP_ON_SCREEN", not (self.sms_enabled or self.email_enabled))
        # How long a browser stays signed in without being used.
        self.session_days: int = int(os.getenv("SESSION_DAYS", "").strip() or 90)
        # Where the app is reached, for links in emails (invites). Empty: no link, only the code.
        self.app_url: str = os.getenv("APP_URL", "").strip().rstrip("/")

        # Reading replies aloud on the server (POST /api/tts), with GEMINI_API_KEY: used by the
        # page only when the device has no voice for the language.
        self.gemini_tts_model: str = os.getenv("GEMINI_TTS_MODEL", "").strip() or "gemini-3.8-flash-lite-tts"
        self.gemini_tts_voice: str = os.getenv("GEMINI_TTS_VOICE", "").strip() or "Kore"
        # Characters sent to the voice per day (cached replies are free), and where the cache is kept.
        self.tts_daily_chars: int = int(os.getenv("TTS_DAILY_CHARS", "") or 200_000)
        self.tts_cache_dir: Path = Path(os.getenv("TTS_CACHE_DIR", "") or BACKEND_DIR / "data" / "tts_cache")

    @property
    def sms_enabled(self) -> bool:
        return bool(self.mc_customer_id and self.mc_password)

    @property
    def email_enabled(self) -> bool:
        if self.brevo_api_key:
            return bool(self.smtp_from)
        return bool(self.smtp_host and self.smtp_user and self.smtp_password)

    @property
    def secure_cookies(self) -> bool:
        return self.app_env == "production"

    @property
    def gemini_key_set(self) -> bool:
        return bool(self.gemini_api_key)

    @property
    def ai_engine(self) -> str:
        return "gemini" if self.gemini_key_set else "parser"


settings = Settings()
