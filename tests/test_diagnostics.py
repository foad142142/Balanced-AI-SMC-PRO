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


if __name__ == "__main__":
    unittest.main()
