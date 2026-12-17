import unittest
from unittest import mock
from balanced_smc.engine import (OPPOSING_EVIDENCE_VETO_SCORE, _has_material_opposing_evidence,
                                 analyze, analyze_multi_timeframe, validate_candles)

class EngineTests(unittest.TestCase):
    def sample(self):
        return [{"open":100+i*.1,"high":101+i*.1,"low":99+i*.1,"close":100.2+i*.1} for i in range(35)]


    def _setup_with_sweep(self, side="BUY", sweep_age=1):
        rows = []
        for i in range(29):
            center = 100.0 + (0.15 if i % 2 else 0.0)
            rows.append({"open": center, "high": center + 1.0,
                         "low": center - 1.0, "close": center + 0.2})
        sweep_index = 35 - sweep_age
        while len(rows) < sweep_index:
            rows.append({"open": 100.0, "high": 100.4, "low": 99.6, "close": 100.1})
        if side == "BUY":
            rows.append({"open": 99.9, "high": 100.5, "low": 98.0, "close": 100.1})
        else:
            rows.append({"open": 100.1, "high": 102.5, "low": 99.5, "close": 99.9})
        while len(rows) < 35:
            rows.append({"open": 100.0, "high": 100.5, "low": 99.8, "close": 100.1})
        if side == "BUY":
            rows.append({"open": 102.0, "high": 104.0, "low": 101.5, "close": 103.8})
        else:
            rows.append({"open": 98.0, "high": 98.5, "low": 96.0, "close": 96.2})
        return rows

    def test_opposing_evidence_veto_threshold_is_exactly_45(self):
        self.assertEqual(OPPOSING_EVIDENCE_VETO_SCORE, 45)
        self.assertFalse(_has_material_opposing_evidence("BUY", 44))
        self.assertTrue(_has_material_opposing_evidence("BUY", 45))
        self.assertTrue(_has_material_opposing_evidence("SELL", 45))
        self.assertFalse(_has_material_opposing_evidence("NONE", 100))

    def test_material_opposing_evidence_vetoes_signal(self):
        rows = self._setup_with_sweep("BUY", sweep_age=2)
        rows[33] = {"open": 100.1, "high": 103.0, "low": 99.5, "close": 99.8}
        with mock.patch("balanced_smc.engine._recent_liquidity_sweep",
                         side_effect=[None, (1, 34)]), \
             mock.patch("balanced_smc.engine.OPPOSING_EVIDENCE_VETO_SCORE", 25):
            result = analyze(rows)
        self.assertEqual(result.signal, "NO_TRADE")
        self.assertTrue(any("Conflicting opposite-side evidence" in x for x in result.reasons))


    def test_recent_prior_sell_side_sweep_confirms_bullish_setup(self):
        result = analyze(self._setup_with_sweep("BUY", sweep_age=2))
        self.assertEqual(result.signal, "PAPER_BUY")
        self.assertGreaterEqual(result.score, 80)
        self.assertTrue(any("Sell-side liquidity sweep / reclaim (2 bars ago)" in x for x in result.reasons))

    def test_recent_prior_buy_side_sweep_confirms_bearish_setup(self):
        result = analyze(self._setup_with_sweep("SELL", sweep_age=2))
        self.assertEqual(result.signal, "PAPER_SELL")
        self.assertGreaterEqual(result.score, 80)
        self.assertTrue(any("Buy-side liquidity sweep / rejection (2 bars ago)" in x for x in result.reasons))

    def test_sweep_older_than_recency_window_does_not_qualify(self):
        result = analyze(self._setup_with_sweep("BUY", sweep_age=6))
        self.assertNotEqual(result.signal, "PAPER_BUY")
        self.assertLess(result.score, 80)

    def test_opposite_direction_sweep_does_not_score_bullish_setup(self):
        rows = self._setup_with_sweep("BUY", sweep_age=2)
        rows[33] = {"open": 100.1, "high": 103.0, "low": 99.5, "close": 99.8}
        result = analyze(rows)
        self.assertLess(result.score, 80)

    def test_small_candle_range_does_not_count_as_expansion(self):
        rows = self.sample()
        previous_close = rows[-2]["close"]
        rows[-1] = {"open": previous_close - 0.05,
                    "high": previous_close + 0.10,
                    "low": previous_close - 0.10,
                    "close": previous_close + 0.05}
        result = analyze(rows, minimum_score=0)
        self.assertNotIn("Range expansion candle", result.reasons)

    def test_insufficient_candles_rejected(self):
        with self.assertRaises(ValueError):
            analyze(self.sample()[:10])

    def test_no_trade_when_evidence_is_weak(self):
        result = analyze(self.sample())
        self.assertEqual(result.signal, "NO_TRADE")
        self.assertIsNone(result.entry)

    def test_multi_timeframe_returns_only_supplied_frames(self):
        result = analyze_multi_timeframe({"M5":self.sample(),"M15":self.sample()})
        self.assertEqual(set(result), {"M5","M15"})

    def test_bad_score_rejected(self):
        with self.assertRaises(ValueError):
            analyze(self.sample(), minimum_score=101)

    def test_numeric_strings_are_normalized(self):
        rows = [{k: str(v) for k, v in row.items()} for row in self.sample()]
        self.assertEqual(validate_candles(rows)[0]["open"], 100.0)

    def test_non_finite_and_missing_values_rejected(self):
        rows = self.sample()
        rows[-1]["close"] = float("nan")
        with self.assertRaises(ValueError):
            analyze(rows)
        rows = self.sample()
        del rows[-1]["open"]
        with self.assertRaises(ValueError):
            analyze(rows)

    def test_inconsistent_ohlc_rejected(self):
        rows = self.sample()
        rows[-1]["high"] = 1
        with self.assertRaises(ValueError):
            analyze(rows)

    def test_open_time_must_be_present_on_all_candles(self):
        rows = self.sample()
        for i, row in enumerate(rows):
            row["open_time"] = i * 300000
        del rows[-1]["open_time"]
        with self.assertRaisesRegex(ValueError, "open_time must be present"):
            validate_candles(rows)

    def test_open_time_must_be_strictly_increasing(self):
        rows = self.sample()
        for i, row in enumerate(rows):
            row["open_time"] = i * 300000
        rows[-1]["open_time"] = rows[-2]["open_time"]
        with self.assertRaisesRegex(ValueError, "strictly ordered"):
            validate_candles(rows)

    def test_open_time_must_be_finite(self):
        rows = self.sample()
        for i, row in enumerate(rows):
            row["open_time"] = i * 300000
        rows[-1]["open_time"] = float("nan")
        with self.assertRaisesRegex(ValueError, "Invalid open_time"):
            validate_candles(rows)


if __name__ == "__main__":
    unittest.main()
