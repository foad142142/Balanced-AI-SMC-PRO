"""Fail-closed Telegram user authorization."""
from .config import Settings


def is_authorized_telegram_user(user_id: int | None, settings: Settings) -> bool:
    return (
        user_id is not None
        and user_id > 0
        and bool(settings.allowed_telegram_user_ids)
        and user_id in settings.allowed_telegram_user_ids
    )
