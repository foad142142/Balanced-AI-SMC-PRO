import unittest
from balanced_smc.monitoring import calculate_adx, should_send_signal, signal_state


def trending_candles(count=80):
    rows = []
    price = 100.0
    for i in range(count):
        open_ = price
        close = price + 1.0
        rows.append({"open": open_, "high": close + 0.5,
                     "low": open_ - 0.5, "close": close})
        price = close
    return rows


class MonitoringTests(unittest.TestCase):
    def test_wilder_adx_is_high_in_strong_trend(self):
        self.assertGreater(calculate_adx(trending_candles(), 14), 20.0)

    def test_adx_requires_sufficient_history(self):
        with self.assertRaises(ValueError):
            calculate_adx(trending_candles(20), 14)

    def test_both_adx_gates_are_required(self):
        candidate = {"signal": "PAPER_BUY", "score": 90}
        self.assertTrue(should_send_signal(candidate, 25, 22))
        self.assertFalse(should_send_signal(candidate, 19.9, 22))
        self.assertFalse(should_send_signal(candidate, 25, 19.9))
        self.assertFalse(should_send_signal({"signal": "NO_TRADE", "score": 99}, 30, 30))

    def test_no_trade_resets_signal_latch(self):
        self.assertEqual(signal_state({"signal": "PAPER_BUY", "score": 90}, 25, 22), "PAPER_BUY")
        self.assertEqual(signal_state({"signal": "NO_TRADE", "score": 40}, 25, 22), "NO_TRADE")


if __name__ == "__main__":
    unittest.main()
