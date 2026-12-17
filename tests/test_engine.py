import unittest
from balanced_smc.engine import analyze, analyze_multi_timeframe, validate_candles


class EngineTests(unittest.TestCase):
    def sample(self):
        return [{"open":100+i*.1,"high":101+i*.1,"low":99+i*.1,"close":100.2+i*.1} for i in range(35)]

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


if __name__ == "__main__":
    unittest.main()
