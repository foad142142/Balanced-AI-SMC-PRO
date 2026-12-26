import sqlite3
import tempfile
import unittest
from pathlib import Path

from balanced_smc.telegram_status import (
    build_report_text, build_status_text, initialize_paper_db,
)


class TelegramStatusTests(unittest.TestCase):
    def test_status_is_transparent_about_live_data_check_and_no_live_orders(self):
        text = build_status_text()
        self.assertIn("منبع داده: Binance Spot عمومی؛ اتصال هنگام اجرای /scan بررسی می‌شود", text)
        self.assertIn("ارسال سفارش واقعی: غیرفعال", text)
        self.assertIn("اتصال MT5: هنوز پیکربندی نشده", text)
        self.assertIn("اتصال LBank: هنوز پیکربندی نشده", text)

    def test_empty_report_is_explicit(self):
        with tempfile.TemporaryDirectory() as directory:
            text = build_report_text(str(Path(directory) / "missing.sqlite3"))
        self.assertIn("هنوز معامله‌ای در دفتر ثبت نشده", text)
        self.assertIn("0R", text)

    def test_initialize_creates_trade_ledger(self):
        with tempfile.TemporaryDirectory() as directory:
            db = str(Path(directory) / "new.sqlite3")
            initialize_paper_db(db)
            with sqlite3.connect(db) as connection:
                columns = {
                    row[1] for row in connection.execute(
                        "PRAGMA table_info(paper_trades)"
                    )
                }
        self.assertIn("net_r", columns)

    def test_report_sums_wins_and_losses_and_drawdown(self):
        with tempfile.TemporaryDirectory() as directory:
            db = str(Path(directory) / "trades.sqlite3")
            initialize_paper_db(db)
            with sqlite3.connect(db) as connection:
                connection.executemany(
                    "INSERT INTO paper_trades(symbol, side, net_r) VALUES (?, ?, ?)",
                    [("BTCUSDT", "BUY", 2.0), ("BTCUSDT", "SELL", -1.0),
                     ("ETHUSDT", "BUY", -0.5), ("ETHUSDT", "SELL", 0.0)]
                )
            text = build_report_text(db)
        self.assertIn("تعداد معاملات بسته‌شده: 4", text)
        self.assertIn("برآیند خالص: +0.50R", text)
        self.assertIn("Profit Factor: 1.33", text)
        self.assertIn("حداکثر افت از قله: 1.50R", text)


if __name__ == "__main__":
    unittest.main()
