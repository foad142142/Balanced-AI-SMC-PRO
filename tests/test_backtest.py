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

    def test_spread_and_slippage_validation(self):
        for kwargs in ({"spread_bps": -0.1}, {"spread_bps": float("nan")},
                       {"slippage_bps": -1}, {"slippage_bps": 10000}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                run_backtest(self.candles(), **kwargs)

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



    def test_spread_and_slippage_reduce_net_r_by_expected_cost(self):
        rows = self.candles(37)
        signal = SimpleNamespace(signal="PAPER_BUY", direction="BUY", stop_loss=98.0)
        with patch("balanced_smc.backtest.analyze", return_value=signal):
            baseline = run_backtest(rows, warmup=35, fee_rate=0.0)
            costly = run_backtest(rows, warmup=35, fee_rate=0.0,
                                  spread_bps=4.0, slippage_bps=2.0)
        trade = costly["trades"][0]
        expected = ((4.0 / 2.0 + 2.0) / 10000.0) * (100.0 + 100.2) / 2.0
        self.assertAlmostEqual(baseline["trades"][0]["outcome_r"] - trade["outcome_r"], expected)
        self.assertEqual(costly["summary"]["spread_bps_full"], 4.0)
        self.assertEqual(costly["summary"]["slippage_bps_per_side"], 2.0)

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


    def test_trade_output_includes_signal_and_exit_diagnostics(self):
        rows = self.candles(37)
        signal = SimpleNamespace(signal="PAPER_BUY", direction="BUY",
                                 entry=100.0, stop_loss=98.0,
                                 score=85, reasons=["Bullish structure break"])
        with patch("balanced_smc.backtest.analyze", return_value=signal):
            result = run_backtest(rows, warmup=35, fee_rate=0.0)
        trade = result["trades"][0]
        self.assertEqual(trade["signal_score"], 85)
        self.assertEqual(trade["signal_reasons"], ["Bullish structure break"])
        self.assertEqual(trade["holding_bars"], 1)
        self.assertEqual(result["diagnostics"]["by_side"]["BUY"]["trade_count"], 1)
        self.assertEqual(result["diagnostics"]["by_exit_reason"]["end_of_data"]["trade_count"], 1)
        json.dumps(result, allow_nan=False)

    def test_allowed_directions_filters_only_research_side(self):
        rows = self.candles(38)
        signals = [
            SimpleNamespace(signal="PAPER_SELL", direction="SELL", entry=100.0,
                            stop_loss=102.0, score=85, reasons=[]),
            SimpleNamespace(signal="PAPER_BUY", direction="BUY", entry=100.0,
                            stop_loss=98.0, score=85, reasons=[]),
        ]
        with patch("balanced_smc.backtest.analyze", side_effect=signals):
            result = run_backtest(rows, warmup=35, fee_rate=0.0,
                                  allowed_directions={"BUY"})
        self.assertEqual(result["summary"]["trade_count"], 1)
        self.assertEqual(result["trades"][0]["side"], "BUY")

    def test_precomputed_analyses_match_backtest_without_reanalysis(self):
        rows = self.candles(37)
        signal = SimpleNamespace(signal="PAPER_BUY", direction="BUY",
                                 entry=100.0, stop_loss=98.0,
                                 score=85, reasons=["cached"])
        cached = [None] * len(rows)
        cached[35] = signal
        with patch("balanced_smc.backtest.analyze", side_effect=AssertionError("should reuse cache")):
            result = run_backtest(rows, warmup=35, fee_rate=0.0,
                                  precomputed_results=cached)
        self.assertEqual(result["summary"]["trade_count"], 1)
        self.assertEqual(result["trades"][0]["signal_reasons"], ["cached"])

    def test_precomputed_analysis_length_must_match_candles(self):
        with self.assertRaises(ValueError):
            run_backtest(self.candles(), precomputed_results=[None])

    def test_allowed_directions_validation(self):
        for value in (set(), {"LONG"}, ["BUY"]):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    run_backtest(self.candles(), allowed_directions=value)

if __name__ == "__main__":
    unittest.main()
