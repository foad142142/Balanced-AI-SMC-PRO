"""Telegram command handlers with per-user authorization."""
import logging

from telegram import Update
from telegram.ext import ContextTypes

from market.lbank import LBankMarketData, MarketDataError
from security.auth import is_authorized_telegram_user
from security.config import Settings

logger = logging.getLogger(__name__)


async def _authorized(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    settings: Settings = context.application.bot_data["settings"]
    user = update.effective_user
    user_id = user.id if user else None
    if is_authorized_telegram_user(user_id, settings):
        return True
    logger.warning("Rejected unauthorized Telegram user_id=%s", user_id)
    if update.effective_message:
        await update.effective_message.reply_text("دسترسی شما هنوز فعال نشده است.")
    return False


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _authorized(update, context):
        return
    if update.effective_message:
        await update.effective_message.reply_text(
            "ربات Balanced AI-SMC PRO آماده است.\n"
            "قیمت: /price BTCUSDT spot\n"
            "کندل: /candles BTCUSDT 15m spot"
        )


async def price_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _authorized(update, context):
        return
    if not update.effective_message:
        return
    if len(context.args) > 2:
        await update.effective_message.reply_text(
            "فرمت: /price BTCUSDT spot یا /price BTCUSDT linear"
        )
        return
    symbol = context.args[0] if context.args else "BTCUSDT"
    category = context.args[1].lower() if len(context.args) == 2 else "spot"
    try:
        ticker = await context.application.bot_data["market_client"].get_ticker_async(
            symbol, category
        )
        await update.effective_message.reply_text(
            f"{ticker.symbol}\n"
            f"آخرین قیمت: {ticker.last_price:g}\n"
            f"تغییر ۲۴ ساعته: {ticker.change_24h_pct:+.2f}%"
        )
    except (MarketDataError, ValueError) as exc:
        await update.effective_message.reply_text(f"خطا در دریافت قیمت: {exc}")


async def candles_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _authorized(update, context):
        return
    if not update.effective_message:
        return
    if len(context.args) > 3:
        await update.effective_message.reply_text(
            "فرمت: /candles BTCUSDT 15m spot"
        )
        return
    symbol = context.args[0] if context.args else "BTCUSDT"
    interval = context.args[1] if len(context.args) > 1 else "15m"
    category = context.args[2].lower() if len(context.args) > 2 else "spot"
    try:
        candles = await context.application.bot_data["market_client"].get_klines_async(
            symbol, interval, category, 5
        )
        if not candles:
            await update.effective_message.reply_text("برای این نماد کندلی دریافت نشد.")
            return
        lines = [
            f"{symbol.upper()} | {category} | {interval} | آخرین ۵ کندل",
            "زمان(ms) | Open | High | Low | Close | Volume",
        ]
        lines.extend(
            f"{c.timestamp_ms} | {c.open:g} | {c.high:g} | "
            f"{c.low:g} | {c.close:g} | {c.volume:g}"
            for c in candles
        )
        await update.effective_message.reply_text("\n".join(lines))
    except (MarketDataError, ValueError) as exc:
        await update.effective_message.reply_text(f"خطا در دریافت کندل: {exc}")
