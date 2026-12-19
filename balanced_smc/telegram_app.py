"""Persian Telegram interface for Balanced AI-SMC PRO. Research/paper mode only."""
from __future__ import annotations
import logging
import os

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

from .telegram_status import build_status_text, build_report_text, initialize_paper_db
from .public_data import fetch_klines_history
from .engine import analyze
from .strategy_benchmark import compare_strategies

LOG = logging.getLogger("balanced_smc.telegram")
FRAMES = {"M5": ("5m", 300_000), "M15": ("15m", 900_000),
          "H1": ("1h", 3_600_000), "H4": ("4h", 14_400_000)}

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

def _freshness(candles: list[dict], timeframe: str, now_ms: int | None = None) -> tuple[bool, int]:
    interval_ms = FRAMES[timeframe][1]
    if now_ms is None:
        now_ms = int(__import__("time").time() * 1000)
    age_ms = now_ms - (int(candles[-1]["open_time"]) + interval_ms)
    return age_ms <= 3 * interval_ms, max(0, age_ms)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _authorized(update): return
    await update.effective_message.reply_text(
        "سلام. به Balanced AI-SMC PRO خوش آمدی.\n\n"
        "حالت فعلی فقط پژوهشی/آزمایشی است و سفارش واقعی ارسال نمی‌کند.\n"
        "/status وضعیت اتصال\n/report گزارش دفتر آزمایشی\n"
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
    if not await _authorized(update): return
    symbol = context.args[0].upper() if context.args else "BTCUSDT"
    if not symbol.isalnum() or not symbol.endswith("USDT"):
        await update.effective_message.reply_text("نماد باید به شکل BTCUSDT باشد.")
        return
    await update.effective_message.reply_text(f"در حال دریافت کندل‌های بسته‌شده {symbol} از منبع عمومی Binance...")
    lines = [f"تحلیل پژوهشی {symbol}", "منبع: Binance Spot | فقط کندل بسته‌شده"]
    results = {}
    try:
        for tf, (interval, _) in FRAMES.items():
            candles = fetch_klines_history(symbol, interval, total_limit=300)
            fresh, age_ms = _freshness(candles, tf)
            if not fresh:
                lines.append(f"{tf}: داده قدیمی است؛ سیگنال صادر نشد.")
                continue
            result = analyze(candles, timeframe=tf, minimum_score=80)
            results[tf] = result
            side = result.direction
            label = "بدون معامله"
            if result.signal in ("PAPER_BUY", "PAPER_SELL"):
                label = f"نامزد معامله آزمایشی {result.direction}"
            lines.append(f"{tf}: {label} | امتیاز {result.score}/100")
            if result.entry is not None:
                lines.append(f"  ورود {result.entry:.6g} | حدضرر {result.stop_loss:.6g} | TP1 {result.take_profit_1:.6g} | TP2 {result.take_profit_2:.6g}")
        # A directional candidate is not an executable trade: report alignment only.
        qualified = {tf: r.direction for tf, r in results.items()
                     if r.signal in ("PAPER_BUY", "PAPER_SELL")}
        if all(tf in results for tf in ("H4", "H1", "M15", "M5")):
            dirs = [results[tf].direction for tf in ("H4", "H1", "M15", "M5")]
            if len(set(dirs)) == 1 and dirs[0] in ("BUY", "SELL") and len(qualified) == 4:
                lines.append(f"هم‌جهتی چهار تایم‌فریم: تأیید اولیه {dirs[0]} (هنوز فقط پژوهشی)")
            else:
                lines.append("هم‌جهتی چهار تایم‌فریم کامل نیست؛ معامله تأیید نشد.")
        lines.append("توجه: این اسکن، بک‌تست یا تضمین سود نیست و اسپرد/لغزش لحظه‌ای در آن محاسبه نشده است.")
        await update.effective_message.reply_text("\n".join(lines))
    except Exception as exc:
        LOG.exception("Market scan failed")
        await update.effective_message.reply_text(f"اسکن کامل نشد: {type(exc).__name__}: {exc}")

async def benchmark(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _authorized(update): return
    symbol = context.args[0].upper() if context.args else "BTCUSDT"
    timeframe = context.args[1].upper() if len(context.args) > 1 else "M15"
    if not symbol.isalnum() or not symbol.endswith("USDT") or timeframe not in FRAMES:
        await update.effective_message.reply_text("فرمت: /benchmark BTCUSDT M15 (تایم‌فریم‌های M5/M15/H1/H4)")
        return
    await update.effective_message.reply_text(f"در حال مقایسه شش استراتژی روی {symbol} {timeframe}...")
    try:
        interval = FRAMES[timeframe][0]
        candles = fetch_klines_history(symbol, interval, total_limit=500)
        fresh, age_ms = _freshness(candles, timeframe)
        if not fresh:
            await update.effective_message.reply_text("داده دریافتی قدیمی است؛ آزمون متوقف شد.")
            return
        comparison = compare_strategies(
            candles, target_r=2.0, fee_rate=0.0005,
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

def build_application(token: str) -> Application:
    if not token.strip(): raise RuntimeError("TELEGRAM_BOT_TOKEN is required")
    app = Application.builder().token(token.strip()).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("status", status))
    app.add_handler(CommandHandler("report", report))
    app.add_handler(CommandHandler("scan", scan))
    app.add_handler(CommandHandler("benchmark", benchmark))
    app.add_handler(CommandHandler("help", help_command))
    return app

def main() -> None:
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    if os.getenv("BOT_MODE", "paper").lower() != "paper":
        raise RuntimeError("Only BOT_MODE=paper is permitted in this build")
    if not _allowed_ids():
        raise RuntimeError("Set TELEGRAM_ALLOWED_USER_IDS before starting the bot")
    initialize_paper_db()
    build_application(os.getenv("TELEGRAM_BOT_TOKEN", "")).run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
