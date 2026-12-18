import unittest

from balanced_smc.research_structure import (
    confirmed_swings, fair_value_gaps, liquidity_pools,
    order_block_candidate, structure_state,
)


def rows():
    # Deterministic oscillating path with a final confirmed break.
    values = [10, 12, 9, 13, 10, 14, 11, 15, 12, 16, 13, 17,
              14, 18, 15, 19, 16, 20, 17, 21, 18, 22, 19, 23,
              20, 24, 21, 25, 22, 26, 23, 27, 24, 28, 25, 40]
    out = []
    for i, close in enumerate(values):
        out.append({"open": close - .2, "high": close + .5,
                    "low": close - .5, "close": close})
    return out


class ResearchStructureTests(unittest.TestCase):
    def test_swings_are_confirmed_only_after_right_bars(self):
        data = rows()
        result = confirmed_swings(data, 1, 2)
        self.assertTrue(result["lookahead_safe"])
        self.assertTrue(all(x["confirmed_at"] <= len(data)-1
                            for x in result["swing_highs"]))
        self.assertNotIn(len(data)-1, [x["index"] for x in result["swing_highs"]])

    def test_unconfirmed_latest_extreme_is_not_a_pivot(self):
        data = rows()
        result = confirmed_swings(data, 1, 2)
        self.assertNotIn(len(data)-1, [x["index"] for x in result["swing_highs"]])

    def test_equal_level_pools_require_multiple_touches(self):
        data = rows()
        result = liquidity_pools(data, tolerance=2.0, minimum_touches=2,
                                 left_bars=1, right_bars=1)
        self.assertTrue(result["available"])
        self.assertIn("equal_high_pools", result)

    def test_fvg_detects_latest_closed_three_candle_gap(self):
        data = rows()
        data[-3] = {"open": 10, "high": 11, "low": 9, "close": 10}
        data[-2] = {"open": 13, "high": 15, "low": 12, "close": 14}
        data[-1] = {"open": 16, "high": 18, "low": 15, "close": 17}
        result = fair_value_gaps(data)
        self.assertEqual(result["zones"][0]["side"], "bullish")

    def test_structure_returns_explicit_unavailable_when_no_swings(self):
        data = [{"open": 10, "high": 11, "low": 9, "close": 10}
                for _ in range(30)]
        self.assertFalse(structure_state(data)["available"])

    def test_order_block_is_not_claimed_without_break(self):
        data = [{"open": 10, "high": 11, "low": 9, "close": 10}
                for _ in range(30)]
        self.assertFalse(order_block_candidate(data, "BULLISH")["available"])

    def test_invalid_direction_rejected(self):
        with self.assertRaises(ValueError):
            order_block_candidate(rows(), "SIDEWAYS")


if __name__ == "__main__":
    unittest.main()
