import sqlite3, tempfile, unittest
from pathlib import Path
from balanced_smc.telegram_status import build_report_text, build_status_text, initialize_paper_db

class TelegramStatusTests(unittest.TestCase):
    def test_status_never_claims_live_connection(self):
        text = build_status_text()
        self.assertIn("اتصال داده زنده: هنوز پیکربندی نشده", text)
        self.assertIn("ارسال سفارش واقعی: غیرفعال", text)

    def test_empty_report_is_explicit(self):
        with tempfile.TemporaryDirectory() as directory:
            text = build_report_text(str(Path(directory) / "missing.sqlite3"))
        self.assertIn("هنوز معامله‌ای در دفتر ثبت نشده", text)
        self.assertIn("0R", text)

    def test_initialize_creates_trade_ledger(self):\n        with tempfile.TemporaryDirectory() as directory:\n            db = str(Path(directory) / "new.sqlite3")\n            initialize_paper_db(db)\n            with sqlite3.connect(db) as connection:\n                columns = {row[1] for row in connection.execute("PRAGMA table_info(paper_trades)")}\n        self.assertIn("net_r", columns)\n\n    def test_report_sums_wins_and_losses(self):
        with tempfile.TemporaryDirectory() as directory:
            db = str(Path(directory) / "trades.sqlite3")
            with sqlite3.connect(db) as connection:
                connection.execute("CREATE TABLE paper_trades (net_r REAL NOT NULL)")
                connection.executemany("INSERT INTO paper_trades(net_r) VALUES (?)",
                                        [(2.0,), (-1.0,), (-0.5,), (0.0,)])
            text = build_report_text(db)
        self.assertIn("تعداد معاملات بسته‌شده: 4", text)
        self.assertIn("برآیند خالص: +0.50R", text)
        self.assertIn("Profit Factor: 1.33", text)\n        self.assertIn("حداکثر افت از قله: 1.00R", text)

if __name__ == "__main__":
    unittest.main()
