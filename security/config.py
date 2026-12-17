"""Load application settings from environment variables."""
from dataclasses import dataclass
import os


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str
    allowed_telegram_user_ids: frozenset[int]
    log_level: str = "INFO"


def load_settings() -> Settings:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    raw_ids = os.getenv("ALLOWED_TELEGRAM_USER_IDS", "")
    allowed_ids: set[int] = set()

    for value in raw_ids.split(","):
        value = value.strip()
        if not value:
            continue
        try:
            user_id = int(value)
        except ValueError as exc:
            raise ValueError(
                "ALLOWED_TELEGRAM_USER_IDS must contain comma-separated integers"
            ) from exc
        if user_id <= 0:
            raise ValueError("Telegram user IDs must be positive integers")
        allowed_ids.add(user_id)

    return Settings(token, frozenset(allowed_ids),
                    os.getenv("LOG_LEVEL", "INFO").upper())
