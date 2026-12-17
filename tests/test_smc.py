import unittest

from market.lbank import Candle
from market.smc import analyze, cluster_levels, find_fvgs, find_swings


def candles(rows):
    return [Candle(i * 60_000, o, h, l, c, 1.0) for i, (o, h, l, c) in enumerate(rows)]


class SMCTests(unittest.TestCase):
    def test_finds_bullish_fvg(self):
        data = candles([
            (10, 11, 9, 10), (10, 12, 9.5, 11),
            (11, 12, 10.5, 11.5), (12, 13, 12, 12.5),
            (12.5, 14, 12.2, 13.5),
        ])
        gaps = find_fvgs(data)
        self.assertTrue(any(g.direction == "bullish" for g in gaps))

    def test_finds_confirmed_swing(self):
        data = candles([
            (10, 11, 9, 10), (10, 12, 9.5, 11),
            (11, 15, 10, 12), (12, 13, 10.5, 12),
            (12, 12.5, 10, 11),
        ])
        swings = find_swings(data)
        self.assertTrue(any(s.kind == "high" and s.index == 2 for s in swings))

    def test_levels_are_relative_to_last_price(self):
        data = candles([
            (10, 11, 9, 10), (10, 12, 9.5, 11),
            (11, 15, 10, 12), (12, 13, 10.5, 12),
            (12, 12.5, 10, 11),
        ])
        support, resistance = cluster_levels(data, find_swings(data))
        self.assertTrue(all(x <= data[-1].close for x in support))
        self.assertTrue(all(x >= data[-1].close for x in resistance))

    def test_rejects_unsorted_candles(self):
        data = candles([(10, 11, 9, 10)] * 5)
        data[3] = Candle(1, 10, 11, 9, 10, 1)
        with self.assertRaises(ValueError):
            analyze(data)

    def test_no_signal_without_confirmed_break(self):
        data = candles([
            (10, 11, 9, 10), (10, 11.2, 9.2, 10.5),
            (10.5, 11.1, 9.5, 10.2), (10.2, 11, 9.7, 10.4),
            (10.4, 10.9, 9.8, 10.3), (10.3, 10.8, 9.9, 10.2),
        ])
        result = analyze(data)
        self.assertIsNone(result.signal)
        self.assertLess(result.score, 80)


if __name__ == "__main__":
    unittest.main()
