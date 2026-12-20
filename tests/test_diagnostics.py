import unittest
from types import SimpleNamespace
from unittest.mock import patch

from scripts.run_public_backtest import diagnose_signals


class SignalDiagnosticsTests(unittest.TestCase):
    def test_score_80_buy_signal_is_counted_as_executable(self):
        candles = [
            {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5}
            for _ in range(31)
        ]
        result = SimpleNamespace(
            score=80,
            direction="BUY",
            signal="PAPER_BUY",
            reasons=[
                "Bullish structure break",
                "Bullish three-candle FVG",
                "Sell-side liquidity sweep / reclaim (1 bars ago)",
                "Bullish displacement candle",
                "Range expansion candle",
            ],
        )
        with patch("scripts.run_public_backtest.analyze", return_value=result):
            report = diagnose_signals(candles, "M5", warmup=30)

        self.assertEqual(report["evaluated_closed_candles"], 1)
        self.assertEqual(report["directional_bias_candles"], 1)
        self.assertEqual(report["qualified_signals_at_80_plus"], 1)
        self.assertEqual(report["qualified_vetoes_at_80_plus"], 0)
        self.assertEqual(report["score_bands"]["80_100"], 1)
        self.assertIn("not independent trades", report["diagnostic_note"])

    def test_score_80_counts_only_executable_signals_and_conflict_vetoes(self):
        candles = [
            {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5}
            for _ in range(32)
        ]
        results = [
            SimpleNamespace(score=85, direction="BUY", signal="PAPER_BUY",
                            reasons=["Bullish structure break"]),
            SimpleNamespace(score=90, direction="SELL", signal="NO_TRADE",
                            reasons=["Conflicting opposite-side evidence (45/100; veto threshold 45)"]),
        ]
        with patch("scripts.run_public_backtest.analyze", side_effect=results):
            report = diagnose_signals(candles, "M5", warmup=30)
        self.assertEqual(report["directional_bias_candles"], 2)
        self.assertEqual(report["qualified_signals_at_80_plus"], 1)
        self.assertEqual(report["qualified_vetoes_at_80_plus"], 1)
        self.assertEqual(report["conflict_vetoes"], 1)

    def test_score_band_counts_are_candle_observations_not_trade_counts(self):
        candles = [
            {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5}
            for _ in range(32)
        ]
        results = [
            SimpleNamespace(score=90, direction="BUY", signal="PAPER_BUY",
                            reasons=["Bullish structure break"]),
            SimpleNamespace(score=90, direction="SELL", signal="PAPER_SELL",
                            reasons=["Bearish structure break"]),
        ]
        with patch("scripts.run_public_backtest.analyze", side_effect=results):
            report = diagnose_signals(candles, "M5", warmup=30)
        self.assertEqual(report["max_score"], 90)
        self.assertEqual(report["score_bands"]["80_100"], 2)
        self.assertEqual(report["qualified_signals_at_80_plus"], 2)
        self.assertIn("not independent trades", report["diagnostic_note"])


if __name__ == "__main__":
    unittest.main()
