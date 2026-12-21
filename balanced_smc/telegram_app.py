"""Persian Telegram interface for Balanced AI-SMC PRO. Research/paper mode only."""
from __future__ import annotations
import asyncio
import logging
import os

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

from .telegram_status import build_status_text, build_report_text, initialize_paper_db
from .public_data import fetch_klines_history
from .strategy_benchmark import compare_strategies
from .multi_timeframe import analyze_hierarchical

LOG = logging.getLogger("balanced_smc.telegram")
FRAMES = {"M5": ("5m", 300_000), "M15": ("15m", 900_000),
          "H1": ("1h", 3_600_000), "H4": ("4h", 14_400_000)}


def _allowed_ids() -> set[int]:
    raw = os.getenv("TELEGRAM_ALLOWED_USER_IDS", "").strip()
    if not raw:
        return set()
    try:
        ids = {int(value.strip()) for value in raw.split(",") if value.strip()}
    except ValueError as exc:
        raise RuntimeError("TELEGRAM_ALLOWED_USER_IDS must contain numeric Telegram user IDs") from exc
    if any(user_id <= 0 for user_id in ids):
        raise RuntimeError("Telegram user IDs must be positive integers")
    return ids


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


def _freshness(candles: list[dict], timeframe: str, now_ms: int | None = None) -> tuple[bool, int]:
    interval_ms = FRAMES[timeframe][1]
    if now_ms is None:
        now_ms = int(__import__("time").time() * 1000)
    age_ms = now_ms - (int(candles[-1]["open_time"]) + interval_ms)
    return age_ms <= 3 * interval_ms, max(0, age_ms)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _authorized(update):
        return
    await update.effective_message.reply_text(
        "سلام. به Balanced AI-SMC PRO خوش آمدی.\n\n"
        "حالت فعلی فقط پژوهشی/آزمایشی است و سفارش واقعی ارسال نمی‌کند.\n"
        "/status وضعیت ربات\n/report گزارش دفتر آزمایشی\n"
        "/scan BTCUSDT بررسی ساختار چهار تایم‌فریم\n"
        "/benchmark BTCUSDT M15 مقایسه شش استراتژی\n/help راهنما"
    )


async def status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if await _authorized(update):
        await update.effective_message.reply_text(build_status_text())


async def report(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if await _authorized(update):
        await update.effective_message.reply_text(build_report_text())


async def scan(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _authorized(update):
        return
    symbol = context.args[0].upper() if context.args else "BTCUSDT"
    if not symbol.isalnum() or not symbol.endswith("USDT"):
        await update.effective_message.reply_text("نماد باید به شکل BTCUSDT باشد.")
        return
    await update.effective_message.reply_text(
        f"در حال دریافت داده‌های بسته‌شده H4/H1/M15/M5 برای {symbol}..."
    )
    try:
        market_data = {}
        for tf, (interval, _) in FRAMES.items():
            candles = await asyncio.to_thread(fetch_klines_history, symbol, interval, 300)
            if not candles:
                await update.effective_message.reply_text(f"داده {tf} دریافت نشد؛ اسکن متوقف شد.")
                return
            fresh, _age_ms = _freshness(candles, tf)
            if not fresh:
                await update.effective_message.reply_text(
                    f"داده {tf} قدیمی است؛ برای جلوگیری از سیگنال اشتباه اسکن متوقف شد."
                )
                return
            market_data[tf] = candles
        result = await asyncio.to_thread(analyze_hierarchical, market_data, 80)
        lines = [
            f"تحلیل سلسله‌مراتبی {symbol}",
            "منبع: Binance Spot عمومی | فقط کندل‌های بسته‌شده",
        ]
        for tf in ("H4", "H1", "M15", "M5"):
            item = result["timeframes"][tf]
            lines.append(f"{tf}: {item['direction']} | امتیاز {item['score']}/100")
        lines.append(f"امتیاز ترکیبی: {result['score']}/100")
        if result["signal"] in ("PAPER_BUY", "PAPER_SELL"):
            lines.append(f"نامزد معامله آزمایشی: {result['direction']}")
            lines.append(
                f"ورود {result['entry']:.6g} | حدضرر {result['stop_loss']:.6g} | "
                f"TP1 {result['take_profit_1']:.6g} | TP2 {result['take_profit_2']:.6g}"
            )
        else:
            lines.append("نتیجه: NO TRADE؛ شروط هم‌جهتی و امتیاز کامل برقرار نیست.")
            lines.extend(result.get("reasons", [])[-2:])
        lines.append("این خروجی فقط تحلیل پژوهشی است؛ سفارش واقعی ارسال نمی‌شود.")
        await update.effective_message.reply_text("\n".join(lines))
    except Exception as exc:
        LOG.exception("Market scan failed")
        await update.effective_message.reply_text(
            f"اسکن کامل نشد: {type(exc).__name__}: {exc}"
        )


async def benchmark(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _authorized(update):
        return
    symbol = context.args[0].upper() if context.args else "BTCUSDT"
    timeframe = context.args[1].upper() if len(context.args) > 1 else "M15"
    if not symbol.isalnum() or not symbol.endswith("USDT") or timeframe not in FRAMES:
        await update.effective_message.reply_text("فرمت: /benchmark BTCUSDT M15 (تایم‌فریم‌های M5/M15/H1/H4)")
        return
    await update.effective_message.reply_text(f"در حال مقایسه شش استراتژی روی {symbol} {timeframe}...")
    try:
        interval = FRAMES[timeframe][0]
        candles = await asyncio.to_thread(fetch_klines_history, symbol, interval, 500)
        if not candles:
            await update.effective_message.reply_text("داده بازار دریافت نشد؛ آزمون متوقف شد.")
            return
        fresh, _age_ms = _freshness(candles, timeframe)
        if not fresh:
            await update.effective_message.reply_text("داده دریافتی قدیمی است؛ آزمون متوقف شد.")
            return
        comparison = await asyncio.to_thread(
            compare_strategies, candles, target_r=2.0, fee_rate=0.0005,
            slippage_bps_per_side=2.0, warmup=60
        )
        lines = [f"مقایسه پژوهشی {symbol} / {timeframe}",
                 f"کندل بسته‌شده: {len(candles)} | کارمزد هر سمت: 0.05% | لغزش فرضی هر سمت: 2bp",
                 "رتبه‌بندی بر اساس برآیند خالص R پس از هزینه مدل‌شده:"]
        for rank, item in enumerate(comparison["results"], 1):
            s = item["summary"]
            pf = s["profit_factor"]
            pf_text = f"{pf:.2f}" if isinstance(pf, (int, float)) else str(pf or "—")
            lines.append(f"{rank}) {item['strategy']}: خالص {s['net_r']:+.2f}R | PF {pf_text} | DD {s['max_drawdown_r']:.2f}R | معاملات {s['trade_count']} | برد {s['win_rate_pct']:.1f}%")
        lines.append("این رتبه فقط روی همین بازه است؛ برای انتخاب نهایی باید آزمون خارج‌ازنمونه و چند بازار/دوره انجام شود. اسپرد متغیر، فاندینگ و اثر بازار در این مدل نیست.")
        await update.effective_message.reply_text("\n".join(lines))
    except Exception as exc:
        LOG.exception("Benchmark failed")
        await update.effective_message.reply_text(f"مقایسه کامل نشد: {type(exc).__name__}: {exc}")


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if await _authorized(update):
        await update.effective_message.reply_text(
            "دستورها:\n/start شروع\n/status وضعیت ربات\n/report برآیند دفتر آزمایشی\n"
            "/scan BTCUSDT تحلیل H4/H1/M15/M5\n/benchmark BTCUSDT M15 مقایسه استراتژی‌ها\n"
            "هیچ‌یک از دستورها سفارش واقعی ارسال نمی‌کنند."
        )


async def _verify_bot_identity(application: Application) -> None:
    """Fail fast if the configured token cannot authenticate with Telegram."""
    bot = await application.bot.get_me()
    LOG.info("Telegram authentication successful; bot username=@%s id=%s", bot.username, bot.id)


def build_application(token: str) -> Application:
    if not token.strip():
        raise RuntimeError("TELEGRAM_BOT_TOKEN is required")
    return (
        Application.builder()
        .token(token.strip())
        .post_init(_verify_bot_identity)
        .build()
    )


def main() -> None:
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    if os.getenv("BOT_MODE", "paper").lower() != "paper":
        raise RuntimeError("Only BOT_MODE=paper is permitted in this build")
    if not _allowed_ids():
        raise RuntimeError("Set TELEGRAM_ALLOWED_USER_IDS before starting the bot")
    initialize_paper_db()
    application = build_application(os.getenv("TELEGRAM_BOT_TOKEN", ""))
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("status", status))
    application.add_handler(CommandHandler("report", report))
    application.add_handler(CommandHandler("scan", scan))
    application.add_handler(CommandHandler("benchmark", benchmark))
    application.add_handler(CommandHandler("help", help_command))
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
