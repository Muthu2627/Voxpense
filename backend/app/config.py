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
        # Main model, and the fallback used when it is rate limited or down.
        self.gemini_model: str = os.getenv("GEMINI_MODEL", "").strip() or "gemini-3.5-flash-lite"
        self.gemma_model: str = os.getenv("GEMMA_MODEL", "").strip() or "gemma-4-26b-a4b-it"

        # SQLite file by default. Docker sets sqlite:////app/data/voxpense.db
        # (four slashes = absolute path); local dev uses backend/data/voxpense.db.
        default_db = f"sqlite:///{BACKEND_DIR / 'data' / 'voxpense.db'}"
        self.database_url: str = os.getenv("DATABASE_URL", default_db).strip() or default_db

        # "development" or "production". Production disables the reset endpoint
        # unless ALLOW_RESET is set.
        self.app_env: str = os.getenv("APP_ENV", "development").strip().lower()
        self.allow_reset: bool = _env_bool("ALLOW_RESET", self.app_env != "production")

        # The words of requests that went wrong (not understood, unfinished, cancelled,
        # corrected) are kept in the usage log so they can be fixed; on by default.
        self.log_missed_text: bool = _env_bool("LOG_MISSED_TEXT", True)
        # Also keep the words of requests that went fine? Off by default for privacy.
        self.log_ai_text: bool = _env_bool("LOG_AI_TEXT", False)

    @property
    def gemini_key_set(self) -> bool:
        return bool(self.gemini_api_key)

    @property
    def ai_engine(self) -> str:
        return "gemini" if self.gemini_key_set else "parser"


settings = Settings()
