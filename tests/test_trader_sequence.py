import unittest

from balanced_smc.trader_sequence import (
    _validate, _bias, _m5_trigger, analyze_trader_sequence,
)


def candles(count=45):
    return [
        {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.2,
         "open_time": float(i * 300000)}
        for i in range(count)
    ]


class TraderSequenceTests(unittest.TestCase):
    def test_missing_timeframe_fails_closed(self):
        result = analyze_trader_sequence({"H4": candles()})
        self.assertEqual(result["status"], "REJECTED")
        self.assertIn("Missing timeframes", result["reason"])

    def test_timestamp_order_is_required(self):
        rows = candles()
        rows[-1]["open_time"] = rows[-2]["open_time"]
        with self.assertRaisesRegex(ValueError, "strictly increasing"):
            _validate(rows)

    def test_partial_timestamps_are_rejected(self):
        rows = candles()
        del rows[-1]["open_time"]
        with self.assertRaisesRegex(ValueError, "present on every candle"):
            _validate(rows)

    def test_non_finite_ohlc_is_rejected(self):
        rows = candles()
        rows[-1]["close"] = float("nan")
        with self.assertRaisesRegex(ValueError, "Non-finite"):
            _validate(rows)

    def test_flat_market_does_not_get_directional_bias(self):
        rows = _validate(candles())
        bias, evidence, swings = _bias(rows)
        self.assertIn(bias, ("NEUTRAL", "RANGE"))
        self.assertTrue(evidence)

    def test_all_required_frames_but_flat_market_means_no_trade(self):
        data = {tf: candles() for tf in ("H4", "H1", "M15", "M5")}
        result = analyze_trader_sequence(data)
        self.assertEqual(result["status"], "NO_TRADE")
        self.assertIn("H4/H1", result["reason"])


    def test_m5_trigger_requires_a_swing_formed_after_m15_confirmation(self):
        rows = []
        for i in range(45):
            rows.append({"open": 100.0, "high": 101.0, "low": 99.0,
                         "close": 100.2, "open_time": float(i * 300000)})
        # Confirmed pivot high at index 40 (two right-hand candles exist).
        rows[40] = {"open": 100.0, "high": 105.0, "low": 99.0,
                    "close": 101.0, "open_time": float(40 * 300000)}
        rows[44] = {"open": 102.0, "high": 107.0, "low": 101.0,
                    "close": 106.0, "open_time": float(44 * 300000)}
        self.assertIsNotNone(_m5_trigger(rows, "BUY", float(39 * 300000)))
        self.assertIsNone(_m5_trigger(rows, "BUY", float(40 * 300000)))

    def test_no_m5_trigger_without_timeframe_alignment(self):
        # H4/H1/M15 flat data must never be promoted into a paper signal.
        data = {tf: candles() for tf in ("H4", "H1", "M15", "M5")}
        result = analyze_trader_sequence(data)
        self.assertNotEqual(result["status"], "CANDIDATE_PAPER_SIGNAL")


if __name__ == "__main__":
    unittest.main()
