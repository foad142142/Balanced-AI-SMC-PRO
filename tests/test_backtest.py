import json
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
        json.dumps(result, allow_nan=False)

    def test_fee_validation(self):
        with self.assertRaises(ValueError):
            run_backtest(self.candles(), fee_rate=0.1)

    def test_invalid_parameters_rejected_even_without_signals(self):
        with self.assertRaises(ValueError):
            run_backtest(self.candles(), minimum_score=101)
        with self.assertRaises(ValueError):
            run_backtest(self.candles(), target_r=float("nan"))
        with self.assertRaises(ValueError):
            run_backtest(self.candles(), fee_rate=float("nan"))

    def test_non_finite_candle_rejected(self):
        rows = self.candles()
        rows[40]["high"] = float("inf")
        with self.assertRaises(ValueError):
            run_backtest(rows)

    def test_result_is_strict_json_serializable(self):
        result = run_backtest(self.candles(), warmup=35)
        self.assertNotIn(float("inf"), [result["summary"]["profit_factor"]])
        json.dumps(result, allow_nan=False)


if __name__ == "__main__":
    unittest.main()
