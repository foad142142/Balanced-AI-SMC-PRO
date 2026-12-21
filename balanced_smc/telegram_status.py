"""Persian status/report formatters and persistent paper-trade ledger."""
from __future__ import annotations
import os, sqlite3
from pathlib import Path

def _db_path(database: str | None = None) -> Path:
    return Path(database or os.getenv("PAPER_DB_PATH", "data/paper_trades.sqlite3"))

def initialize_paper_db(database: str | None = None) -> None:
    path = _db_path(database)
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS paper_trades ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "closed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, "
            "symbol TEXT, side TEXT, net_r REAL NOT NULL)"
        )

def build_status_text() -> str:
    mode = os.getenv("BOT_MODE", "paper").lower()
    return (
        "وضعیت Balanced AI-SMC PRO\n"
        f"حالت اجرا: {'آزمایشی' if mode == 'paper' else 'غیرفعال'}\n"
        "منبع داده: Binance Spot عمومی؛ اتصال هنگام اجرای /scan بررسی می‌شود\n"
        "اتصال MT5: هنوز پیکربندی نشده\n"
        "اتصال LBank: هنوز پیکربندی نشده\n"
        "ارسال سفارش واقعی: غیرفعال\n"
        "خروجی اسکن فقط نامزد پژوهشی است؛ سفارش واقعی ارسال نمی‌شود."
    )

def build_report_text(database: str | None = None) -> str:
    path = _db_path(database)
    if not path.exists():
        return ("گزارش معاملات آزمایشی\nهنوز معامله‌ای در دفتر ثبت نشده است.\n"
                "سود خالص: 0R | Profit Factor: — | Drawdown: 0R")
    with sqlite3.connect(path) as connection:
        try:
            rows = connection.execute(
                "SELECT net_r FROM paper_trades ORDER BY id"
            ).fetchall()
        except sqlite3.OperationalError:
            return ("گزارش معاملات آزمایشی\nدفتر معاملات هنوز راه‌اندازی نشده است.\n"
                    "سود خالص: 0R | Profit Factor: — | Drawdown: 0R")
    values = [float(row[0]) for row in rows]
    wins = sum(value > 0 for value in values)
    losses = sum(value < 0 for value in values)
    gains = sum(value for value in values if value > 0)
    loss_sum = -sum(value for value in values if value < 0)
    net_r = sum(values)
    pf = "∞" if loss_sum == 0 and gains > 0 else (
        f"{gains / loss_sum:.2f}" if loss_sum else "—"
    )
    equity = peak = max_drawdown = 0.0
    for value in values:
        equity += value
        peak = max(peak, equity)
        max_drawdown = max(max_drawdown, peak - equity)
    count = len(values)
    win_rate = 100.0 * wins / count if count else 0.0
    return (
        "گزارش معاملات آزمایشی\n"
        f"تعداد معاملات بسته‌شده: {count}\nبرد: {wins} | باخت: {losses}\n"
        f"وین‌ریت: {win_rate:.1f}%\n"
        f"برآیند خالص: {net_r:+.2f}R\n"
        f"Profit Factor: {pf}\n"
        f"حداکثر افت از قله: {max_drawdown:.2f}R\n"
        "هزینه‌ها فقط در صورت کسر از net_r در گزارش منعکس می‌شوند."
    )
