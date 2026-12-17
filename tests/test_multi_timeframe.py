import unittest
from unittest.mock import patch

from market.multi_timeframe import analyze_multi_timeframe
from market.smc import Analysis


def fake_result(bias, score):
    return Analysis(
        bias=bias, score=score, signal=None, swings=(), breaks=(),
        fvgs=(), support=(), resistance=(), notes=(),
    )


class MultiTimeframeTests(unittest.TestCase):
    def test_requires_all_four_timeframes(self):
        with self.assertRaisesRegex(ValueError, "Missing required timeframes"):
            analyze_multi_timeframe({"4h": []})

    @patch("market.multi_timeframe.analyze")
    def test_emits_signal_only_when_all_frames_align_and_score_passes(self, mocked):
        mocked.side_effect = [fake_result("bullish", 90)] * 4
        frames = {tf: [] for tf in ("4h", "1h", "15m", "5m")}
        result = analyze_multi_timeframe(frames)
        self.assertEqual(result.bias, "bullish")
        self.assertEqual(result.score, 90)
        self.assertEqual(result.signal, "BULLISH")
        self.assertEqual(result.aligned_timeframes, ("4h", "1h", "15m", "5m"))

    @patch("market.multi_timeframe.analyze")
    def test_mixed_directions_never_produce_signal(self, mocked):
        mocked.side_effect = [
            fake_result("bullish", 100), fake_result("bullish", 100),
            fake_result("bullish", 100), fake_result("bearish", 100),
        ]
        result = analyze_multi_timeframe(
            {tf: [] for tf in ("4h", "1h", "15m", "5m")}
        )
        self.assertEqual(result.bias, "mixed")
        self.assertIsNone(result.signal)

    @patch("market.multi_timeframe.analyze")
    def test_high_alignment_still_needs_threshold(self, mocked):
        mocked.side_effect = [fake_result("bearish", 70)] * 4
        result = analyze_multi_timeframe(
            {tf: [] for tf in ("4h", "1h", "15m", "5m")}
        )
        self.assertIsNone(result.signal)
        self.assertLess(result.score, 80)


if __name__ == "__main__":
    unittest.main()
