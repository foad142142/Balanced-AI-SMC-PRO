"""Application entry point for the Telegram bot."""
import logging

from telegram.ext import Application, CommandHandler

from bot.handlers import start_command
from security.config import load_settings


def main() -> None:
    settings = load_settings()
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not configured")
    if not settings.allowed_telegram_user_ids:
        raise RuntimeError("No authorized users configured; set ALLOWED_TELEGRAM_USER_IDS")

    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    application = Application.builder().token(settings.telegram_bot_token).build()
    application.bot_data["settings"] = settings
    application.add_handler(CommandHandler("start", start_command))
    application.run_polling()


if __name__ == "__main__":
    main()
