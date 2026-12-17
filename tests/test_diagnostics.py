import unittest
from types import SimpleNamespace
from unittest.mock import patch

from scripts.run_public_backtest import diagnose_signals


class SignalDiagnosticsTests(unittest.TestCase):
    def test_recent_sweep_reason_counts_as_aligned_buy_evidence(self):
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

        aligned = report["aligned_evidence_occurrences"]["BUY"]
        self.assertEqual(aligned["bos"], 1)
        self.assertEqual(aligned["fvg"], 1)
        self.assertEqual(aligned["liquidity_sweep"], 1)
        self.assertEqual(aligned["displacement"], 1)
        self.assertEqual(aligned["range_expansion"], 1)
        self.assertIn("Sell-side liquidity sweep / reclaim (1 bars ago)",
                      report["max_score_aligned_evidence"])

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
        self.assertEqual(report["directional_candidates"], 2)
        self.assertEqual(report["qualified_signals_at_80_plus"], 1)
        self.assertEqual(report["qualified_vetoes_at_80_plus"], 1)

    def test_best_evidence_keeps_first_occurrence_when_scores_tie(self):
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
        self.assertEqual(report["max_score_evidence"], ["Bullish structure break"])


if __name__ == "__main__":
    unittest.main()
