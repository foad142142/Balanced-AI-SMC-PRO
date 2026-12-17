"""Telegram command handlers with per-user authorization."""
import asyncio
import logging

from telegram import Update
from telegram.ext import ContextTypes

from market.lbank import MarketDataError
from market.multi_timeframe import analyze_multi_timeframe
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
            "کندل: /candles BTCUSDT 15m spot\n"
            "تحلیل SMC: /analyze BTCUSDT 15m spot"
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


async def analyze_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Fetch H4/H1/M15/M5 candles and require full directional confluence."""
    if not await _authorized(update, context):
        return
    if not update.effective_message:
        return
    if len(context.args) > 2:
        await update.effective_message.reply_text(
            "فرمت: /analyze BTCUSDT spot یا /analyze ETHUSDT linear"
        )
        return

    symbol = context.args[0] if context.args else "BTCUSDT"
    category = context.args[1].lower() if len(context.args) == 2 else "spot"
    if category not in ("spot", "linear"):
        await update.effective_message.reply_text(
            "بازار باید spot یا linear باشد."
        )
        return

    client = context.application.bot_data["market_client"]
    timeframes = ("4h", "1h", "15m", "5m")
    try:
        batches = await asyncio.gather(*(
            client.get_klines_async(symbol, timeframe, category, 300)
            for timeframe in timeframes
        ))
        candles_by_timeframe = dict(zip(timeframes, batches))
        insufficient = [
            tf for tf, candles in candles_by_timeframe.items() if len(candles) < 5
        ]
        if insufficient:
            await update.effective_message.reply_text(
                "داده کافی برای تایم‌فریم‌های زیر دریافت نشد: "
                + ", ".join(insufficient)
            )
            return

        result = analyze_multi_timeframe(
            candles_by_timeframe, signal_threshold=80
        )
        lines = [
            f"تحلیل چندتایم‌فریمی SMC: {symbol.upper()} | {category}",
            "تایم‌فریم‌ها: H4 / H1 / M15 / M5",
            f"جهت کلی: {result.bias}",
            f"امتیاز وزنی: {result.score}/100",
            f"نتیجه: {result.signal or 'بدون سیگنال'}",
        ]
        for tf in timeframes:
            item = result.timeframe_results[tf]
            lines.append(f"{tf}: {item.bias} | {item.score}/100")
        lines.append("دلایل: " + "; ".join(result.notes))
        fake_summary = [
            f"{tf}: {item.direction} near {item.level:g}"
            for tf in timeframes
            for item in result.timeframe_results[tf].fake_breakouts
        ]
        lines.append("هشدار شکست جعلی: " + ("; ".join(fake_summary) if fake_summary else "موردی شناسایی نشد"))
        lines.append(
            "سیگنال فقط با هم‌جهتی هر چهار تایم‌فریم و امتیاز حداقل ۸۰ صادر می‌شود."
        )
        lines.append(
            "تحلیل قانون‌محور و آزمایشی است؛ توصیه مالی یا اجرای معامله نیست."
        )
        await update.effective_message.reply_text("\\n".join(lines))
    except (MarketDataError, ValueError) as exc:
        await update.effective_message.reply_text(f"خطا در تحلیل چندتایم‌فریمی: {exc}")
