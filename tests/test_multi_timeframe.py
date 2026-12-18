import unittest
from unittest.mock import patch
from types import SimpleNamespace
from balanced_smc.multi_timeframe import analyze_hierarchical, DURATIONS_MS


def candles(tf, count=35, start=None):
    step = DURATIONS_MS[tf]
    if start is None:
        start = -count * step
    return [{"open_time": start + i * step, "open": 100.0, "high": 102.0,
             "low": 98.0, "close": 101.0} for i in range(count)]


class HierarchicalMtfTests(unittest.TestCase):
    def setUp(self):
        self.data = {tf: candles(tf) for tf in ("H4", "H1", "M15", "M5")}

    def fake_analysis(self, rows, timeframe, minimum_score):
        return SimpleNamespace(
            direction="BUY", score=90, signal="PAPER_BUY",
            entry=101.0, stop_loss=99.0, take_profit_1=103.0,
            take_profit_2=105.0,
            to_dict=lambda: {"timeframe": timeframe, "direction": "BUY", "score": 90}
        )

    @patch("balanced_smc.multi_timeframe.analyze")
    def test_aligned_closed_frames_produce_paper_buy(self, mocked):
        mocked.side_effect = self.fake_analysis
        result = analyze_hierarchical(self.data)
        self.assertEqual(result["signal"], "PAPER_BUY")
        self.assertEqual(result["score"], 90)
        self.assertTrue(result["research_only"])

    @patch("balanced_smc.multi_timeframe.analyze")
    def test_higher_timeframe_is_selected_only_after_its_close(self, mocked):
        mocked.side_effect = self.fake_analysis
        result = analyze_hierarchical(self.data)
        # Last M5 closes at 35*5m. H4 candles not yet closed are excluded.
        self.assertEqual(result["decision_time_ms"], 0)
        h4_rows = mocked.call_args_list[0].args[0]
        self.assertTrue(all(r["open_time"] + DURATIONS_MS["H4"] <= result["decision_time_ms"]
                            for r in h4_rows))

    @patch("balanced_smc.multi_timeframe.analyze")
    def test_direction_conflict_blocks_trade(self, mocked):
        def conflicting(rows, timeframe, minimum_score):
            direction = "SELL" if timeframe == "H1" else "BUY"
            signal = "PAPER_SELL" if direction == "SELL" else "PAPER_BUY"
            return SimpleNamespace(direction=direction, score=95, signal=signal,
                entry=101.0, stop_loss=99.0, take_profit_1=103.0,
                take_profit_2=105.0, to_dict=lambda: {"timeframe": timeframe})
        mocked.side_effect = conflicting
        self.assertEqual(analyze_hierarchical(self.data)["signal"], "NO_TRADE")

    def test_missing_timeframe_fails_closed(self):
        data = dict(self.data)
        del data["H1"]
        self.assertEqual(analyze_hierarchical(data)["signal"], "NO_TRADE")

    def test_missing_timestamps_rejected(self):
        data = dict(self.data)
        data["M5"] = [dict(row) for row in data["M5"]]
        for row in data["M5"]:
            del row["open_time"]
        with self.assertRaisesRegex(ValueError, "open_time"):
            analyze_hierarchical(data)

    def test_non_chronological_timestamps_rejected(self):
        data = dict(self.data)
        data["M15"] = [dict(row) for row in data["M15"]]
        data["M15"][10]["open_time"] = data["M15"][9]["open_time"]
        with self.assertRaisesRegex(ValueError, "strictly increasing"):
            analyze_hierarchical(data)


    def test_real_engine_executes_without_mock(self):
        # Exercise the actual engine.analyze implementation and Analysis dataclass.
        result = analyze_hierarchical(self.data)
        self.assertIn(result["signal"], ("NO_TRADE", "PAPER_BUY", "PAPER_SELL"))
        self.assertEqual(set(result["timeframes"]), {"H4", "H1", "M15", "M5"})
        self.assertIn("entry", result)
        self.assertIn("stop_loss", result)
        self.assertIn("take_profit_1", result)
        self.assertIn("take_profit_2", result)
        self.assertTrue(result["research_only"])


if __name__ == "__main__":
    unittest.main()
