import json
import unittest
from unittest.mock import patch
from types import SimpleNamespace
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



    def test_next_open_gap_does_not_move_structural_stop(self):
        rows = self.candles(37)
        rows[36] = {"open":103.0,"high":104.0,"low":102.0,"close":103.0}
        signal = SimpleNamespace(signal="PAPER_BUY", direction="BUY",
                                 entry=100.0, stop_loss=98.0)
        with patch("balanced_smc.backtest.analyze", return_value=signal):
            result = run_backtest(rows, warmup=35, fee_rate=0.0)
        self.assertEqual(result["summary"]["trade_count"], 1)
        self.assertEqual(result["trades"][0]["stop_loss"], 98.0)
        self.assertEqual(result["trades"][0]["take_profit"], 113.0)

    def test_entry_gap_through_structural_stop_skips_trade(self):
        rows = self.candles(37)
        rows[36] = {"open":97.0,"high":98.0,"low":96.0,"close":97.5}
        signal = SimpleNamespace(signal="PAPER_BUY", direction="BUY",
                                 entry=100.0, stop_loss=98.0)
        with patch("balanced_smc.backtest.analyze", return_value=signal):
            result = run_backtest(rows, warmup=35, fee_rate=0.0)
        self.assertEqual(result["summary"]["trade_count"], 0)

    def test_reversal_aware_exit_closes_on_confirmed_deterioration(self):
        rows = self.candles(40)
        # Signal is generated at index 35 and entered at next open (index 36).
        rows[36] = {"open":100,"high":101,"low":99,"close":99.5}
        rows[37] = {"open":98,"high":99,"low":97,"close":97.5}
        rows[38] = {"open":96,"high":97,"low":95.5,"close":96.5}
        rows[39] = {"open":96.5,"high":97,"low":96,"close":96.2}
        signal = SimpleNamespace(signal="PAPER_BUY", direction="BUY",
                                 entry=100.0, stop_loss=95.0)
        with patch("balanced_smc.backtest.analyze", return_value=signal):
            result = run_backtest(rows, warmup=35, fee_rate=0.0,
                                  exit_mode="reversal_aware",
                                  reversal_lookback=2,
                                  reversal_confirmations=2)
        self.assertEqual(result["summary"]["trade_count"], 1)
        self.assertEqual(result["trades"][0]["exit_reason"], "reversal_exit")
        self.assertEqual(result["trades"][0]["exit_time_index"], 38)
        self.assertEqual(result["summary"]["reversal_exit_count"], 1)

    def test_fixed_exit_remains_default_and_unchanged(self):
        rows = self.candles(40)
        rows[36] = {"open":100,"high":101,"low":99,"close":99.5}
        rows[37] = {"open":98,"high":99,"low":97,"close":97.5}
        rows[38] = {"open":96,"high":97,"low":95.5,"close":96.5}
        rows[39] = {"open":96.5,"high":97,"low":96,"close":96.2}
        signal = SimpleNamespace(signal="PAPER_BUY", direction="BUY",
                                 entry=100.0, stop_loss=95.0)
        with patch("balanced_smc.backtest.analyze", return_value=signal):
            result = run_backtest(rows, warmup=35, fee_rate=0.0)
        self.assertEqual(result["trades"][0]["exit_reason"], "end_of_data")
        self.assertEqual(result["summary"]["exit_mode"], "fixed")
        self.assertEqual(result["summary"]["reversal_exit_count"], 0)

    def test_reversal_exit_never_overrides_hard_stop(self):
        rows = self.candles(40)
        rows[36] = {"open":100,"high":101,"low":94,"close":96}
        signal = SimpleNamespace(signal="PAPER_BUY", direction="BUY",
                                 entry=100.0, stop_loss=95.0)
        with patch("balanced_smc.backtest.analyze", return_value=signal):
            result = run_backtest(rows, warmup=35, fee_rate=0.0,
                                  exit_mode="reversal_aware")
        self.assertEqual(result["trades"][0]["exit_reason"], "stop_loss")

    def test_guarded_reversal_requires_minimum_adverse_r(self):
        rows = self.candles(40)
        rows[36] = {"open":100,"high":101,"low":99,"close":99.5}
        rows[37] = {"open":98,"high":99,"low":97,"close":97.5}
        rows[38] = {"open":96,"high":97,"low":95.5,"close":96.5}
        rows[39] = {"open":96.5,"high":97,"low":96,"close":96.2}
        signal = SimpleNamespace(signal="PAPER_BUY", direction="BUY",
                                 entry=100.0, stop_loss=95.0)
        with patch("balanced_smc.backtest.analyze", return_value=signal):
            guarded = run_backtest(rows, warmup=35, fee_rate=0.0,
                                   exit_mode="reversal_guarded",
                                   reversal_lookback=2,
                                   reversal_confirmations=2,
                                   reversal_min_adverse_r=0.5)
            protected = run_backtest(rows, warmup=35, fee_rate=0.0,
                                     exit_mode="reversal_guarded",
                                     reversal_lookback=2,
                                     reversal_confirmations=2,
                                     reversal_min_adverse_r=0.8)
        self.assertEqual(guarded["trades"][0]["exit_reason"], "reversal_exit")
        self.assertEqual(protected["trades"][0]["exit_reason"], "end_of_data")

    def test_guarded_reversal_threshold_must_be_positive(self):
        with self.assertRaises(ValueError):
            run_backtest(self.candles(), exit_mode="reversal_guarded",
                         reversal_min_adverse_r=0)

    def test_invalid_exit_mode_rejected(self):
        with self.assertRaises(ValueError):
            run_backtest(self.candles(), exit_mode="magic")

    def test_start_index_limits_evaluation_to_chronological_holdout(self):
        rows = self.candles(80)
        signal = SimpleNamespace(signal="PAPER_BUY", direction="BUY",
                                 entry=100.0, stop_loss=95.0)
        with patch("balanced_smc.backtest.analyze", return_value=signal) as mocked:
            result = run_backtest(rows, warmup=35, start_index=60, fee_rate=0.0)
        self.assertEqual(result["summary"]["evaluation_start_index"], 60)
        self.assertEqual(result["trades"][0]["signal_time_index"], 60)
        self.assertEqual(mocked.call_count, 1)

    def test_invalid_start_index_rejected(self):
        with self.assertRaises(ValueError):
            run_backtest(self.candles(60), warmup=35, start_index=34)
        with self.assertRaises(ValueError):
            run_backtest(self.candles(60), warmup=35, start_index=59)

if __name__ == "__main__":
    unittest.main()
