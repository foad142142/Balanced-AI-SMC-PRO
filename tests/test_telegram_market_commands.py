import unittest
from balanced_smc.telegram_app import FRAMES, _freshness

class TelegramMarketCommandTests(unittest.TestCase):
    def test_supported_timeframes_are_the_requested_four(self):
        self.assertEqual(set(FRAMES), {"M5", "M15", "H1", "H4"})

    def test_freshness_accepts_recent_closed_candle(self):
        interval_ms = FRAMES["M15"][1]
        now = 10_000_000
        candles = [{"open_time": now - interval_ms - 1_000}]
        fresh, age = _freshness(candles, "M15", now_ms=now)
        self.assertTrue(fresh)
        self.assertEqual(age, 1_000)

    def test_freshness_rejects_stale_candle(self):
        interval_ms = FRAMES["H1"][1]
        now = 20_000_000
        candles = [{"open_time": now - 5 * interval_ms}]
        fresh, age = _freshness(candles, "H1", now_ms=now)
        self.assertFalse(fresh)
        self.assertGreater(age, 3 * interval_ms)

if __name__ == "__main__":
    unittest.main()
