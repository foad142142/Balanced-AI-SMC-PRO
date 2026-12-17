"""Telegram command handlers."""
import logging

from telegram import Update
from telegram.ext import ContextTypes

from security.auth import is_authorized_telegram_user
from security.config import Settings

logger = logging.getLogger(__name__)


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    settings: Settings = context.application.bot_data["settings"]
    user = update.effective_user
    user_id = user.id if user else None

    if not is_authorized_telegram_user(user_id, settings):
        logger.warning("Rejected unauthorized Telegram user_id=%s", user_id)
        if update.effective_message:
            await update.effective_message.reply_text("دسترسی شما هنوز فعال نشده است.")
        return

    if update.effective_message:
        await update.effective_message.reply_text(
            "ربات Balanced AI-SMC PRO فعال است. بخش تحلیل بازار در مراحل بعدی اضافه می‌شود."
        )
