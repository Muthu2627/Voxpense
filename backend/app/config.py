"""Settings read from environment variables.

docker-compose.yml passes GEMINI_API_KEY from the .env file next to it.
With no .env (for example a judge's fresh clone) the key is empty and the
app falls back to the rule-based parser instead of failing.
"""

import os


class Settings:
    def __init__(self) -> None:
        self.gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()

    @property
    def gemini_key_set(self) -> bool:
        return bool(self.gemini_api_key)


settings = Settings()
