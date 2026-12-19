"""Telegram control panel for Balanced AI-SMC PRO. Paper mode only."""
from __future__ import annotations
import logging, os
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes
from .telegram_status import build_status_text, build_report_text, initialize_paper_db

LOG = logging.getLogger("balanced_smc.telegram")

def _allowed_ids() -> set[int]:
    raw = os.getenv("TELEGRAM_ALLOWED_USER_IDS", "").strip()
    if not raw:
        return set()
    try:
        return {int(value.strip()) for value in raw.split(",") if value.strip()}
    except ValueError as exc:
        raise RuntimeError("TELEGRAM_ALLOWED_USER_IDS must contain numeric Telegram user IDs") from exc

async def _authorized(update: Update) -> bool:
    user = update.effective_user
    allowed = _allowed_ids()
    if user is None or not allowed or user.id not in allowed:
        if update.effective_message:
            await update.effective_message.reply_text(
                "دسترسی فعال نیست. شناسه عددی تلگرام مالک باید در TELEGRAM_ALLOWED_USER_IDS تنظیم شود."
            )
        return False
    return True

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _authorized(update): return
    await update.effective_message.reply_text(
        "سلام. به Balanced AI-SMC PRO خوش آمدی.\n\n"
        "این نسخه فقط پنل کنترل و گزارش پژوهشی است؛ معامله واقعی انجام نمی‌دهد.\n"
        "/status وضعیت اتصال و حالت اجرا\n/report گزارش دفتر معاملات آزمایشی\n/help راهنما"
    )

async def status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if await _authorized(update):
        await update.effective_message.reply_text(build_status_text())

async def report(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if await _authorized(update):
        await update.effective_message.reply_text(build_report_text())

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if await _authorized(update):
        await update.effective_message.reply_text(
            "دستورها:\n/start شروع\n/status وضعیت ربات\n/report برآیند دفتر معاملات آزمایشی\n"
            "\nدر این نسخه هیچ سفارش واقعی ارسال نمی‌شود."
        )

def build_application(token: str) -> Application:
    if not token.strip(): raise RuntimeError("TELEGRAM_BOT_TOKEN is required")
    app = Application.builder().token(token.strip()).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("status", status))
    app.add_handler(CommandHandler("report", report))
    app.add_handler(CommandHandler("help", help_command))
    return app

def main() -> None:
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    if os.getenv("BOT_MODE", "paper").lower() != "paper":
        raise RuntimeError("Only BOT_MODE=paper is permitted in this build")
    if not _allowed_ids():
        raise RuntimeError("Set TELEGRAM_ALLOWED_USER_IDS before starting the bot")
    initialize_paper_db()\n    build_application(os.getenv("TELEGRAM_BOT_TOKEN", "")).run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
