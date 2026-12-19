"""Pure Persian status/report formatters for the Telegram interface."""
from __future__ import annotations
import os, sqlite3
from pathlib import Path

def build_status_text() -> str:
    mode = os.getenv("BOT_MODE", "paper").lower()
    return (
        "وضعیت Balanced AI-SMC PRO\n"
        f"حالت اجرا: {'آزمایشی' if mode == 'paper' else 'غیرفعال'}\n"
        "اتصال داده زنده: هنوز پیکربندی نشده\n"
        "اتصال MT5: هنوز پیکربندی نشده\n"
        "اتصال LBank: هنوز پیکربندی نشده\n"
        "ارسال سفارش واقعی: غیرفعال\n"
        "تا زمان اتصال و اعتبارسنجی داده، سیگنالی صادر نمی‌شود."
    )

def build_report_text(database: str | None = None) -> str:
    path = Path(database or os.getenv("PAPER_DB_PATH", "data/paper_trades.sqlite3"))
    if not path.exists():
        return "گزارش معاملات آزمایشی\nهنوز معامله‌ای در دفتر ثبت نشده است.\nسود خالص: 0R | Profit Factor: — | Drawdown: 0R"
    with sqlite3.connect(path) as connection:
        row = connection.execute(
            "SELECT COUNT(*), SUM(CASE WHEN net_r > 0 THEN 1 ELSE 0 END), "
            "SUM(CASE WHEN net_r < 0 THEN 1 ELSE 0 END), SUM(net_r), "
            "SUM(CASE WHEN net_r > 0 THEN net_r ELSE 0 END), "
            "SUM(CASE WHEN net_r < 0 THEN -net_r ELSE 0 END) FROM paper_trades"
        ).fetchone()
    count, wins, losses, net_r, gains, losses_r = row
    count, wins, losses = count or 0, wins or 0, losses or 0
    net_r, gains, losses_r = net_r or 0.0, gains or 0.0, losses_r or 0.0
    pf = "∞" if losses_r == 0 and gains > 0 else (f"{gains / losses_r:.2f}" if losses_r else "—")
    return (
        "گزارش معاملات آزمایشی\n"
        f"تعداد معاملات بسته‌شده: {count}\nبرد: {wins} | باخت: {losses}\n"
        f"وین‌ریت: {(wins / count * 100):.1f}%\n"
        f"برآیند خالص: {net_r:+.2f}R\nProfit Factor: {pf}\n"
        "هزینه‌ها فقط در صورت کسر از net_r در گزارش منعکس می‌شوند."
    )
