import unittest
from balanced_smc.backtest import run_backtest

class BacktestTests(unittest.TestCase):
    def candles(self, n=60):
        return [{"open":100.0,"high":101.0,"low":99.0,"close":100.2} for _ in range(n)]

    def test_requires_sufficient_history(self):
        with self.assertRaises(ValueError):
            run_backtest(self.candles(40), warmup=40)

    def test_empty_signal_result_has_summary(self):
        result = run_backtest(self.candles(), warmup=35)
        self.assertEqual(result["summary"]["trade_count"], 0)
        self.assertEqual(result["summary"]["win_rate_pct"], 0.0)

    def test_fee_validation(self):
        with self.assertRaises(ValueError):
            run_backtest(self.candles(), fee_rate=0.1)

if __name__ == "__main__":
    unittest.main()
