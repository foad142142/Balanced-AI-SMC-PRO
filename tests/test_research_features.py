import unittest
from balanced_smc.research_features import (
    anchored_vwap_context, fibonacci_context, market_regime,
    reversal_exit_check, volatility_regime, volume_context,
)


def candles(n=65, volume=True):
    out=[]
    for i in range(n):
        row={"open":100+i*0.1,"high":101+i*0.1,
             "low":99+i*0.1,"close":100.5+i*0.1}
        if volume:
            row["volume"]=100+i
        out.append(row)
    return out


class ResearchFeatureTests(unittest.TestCase):
    def test_fibonacci_is_context_only(self):
        result=fibonacci_context(candles())
        self.assertTrue(result["available"])
        self.assertEqual(result["interpretation"], "context_only_no_signal")
        self.assertIn("0.618", result["levels"])

    def test_volatility_requires_history(self):
        self.assertFalse(volatility_regime(candles(30))["available"])
        self.assertTrue(volatility_regime(candles(65))["available"])

    def test_volume_missing_is_not_fabricated(self):
        self.assertFalse(volume_context(candles(volume=False))["available"])

    def test_relative_volume_uses_prior_bars_only(self):
        rows=candles()
        result=volume_context(rows)
        self.assertTrue(result["available"])
        self.assertAlmostEqual(result["relative_volume"], 164/153.5)

    def test_anchored_vwap_requires_volume(self):
        self.assertFalse(anchored_vwap_context(candles(volume=False))["available"])
        self.assertTrue(anchored_vwap_context(candles())["available"])

    def test_regime_is_deterministic(self):
        self.assertEqual(market_regime(candles())["regime"], "trending_up")

    def test_reversal_warning_does_not_claim_to_close_position(self):
        rows=candles()
        rows[-1]={"open":105,"high":105.2,"low":102,"close":102.5}
        result=reversal_exit_check(rows, "BUY", 105, 100)
        self.assertEqual(result["state"], "deterioration_warning")
        self.assertIn("separately_validated", result["action"])

    def test_hard_stop_has_priority(self):
        rows=candles()
        rows[-1]={"open":101,"high":102,"low":99,"close":100}
        result=reversal_exit_check(rows, "BUY", 105, 100)
        self.assertEqual(result["state"], "hard_stop_touched")

    def test_invalid_side_rejected(self):
        with self.assertRaises(ValueError):
            reversal_exit_check(candles(), "HOLD", 100, 95)


if __name__ == "__main__":
    unittest.main()
