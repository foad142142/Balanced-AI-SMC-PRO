import unittest
from balanced_smc.turtle_momentum import backtest_donchian_momentum


class TurtleMomentumTests(unittest.TestCase):
    def make_rows(self, n=500):
        rows=[]
        price=100.0
        for _ in range(n):
            price += 0.12
            rows.append({"open":price-0.03,"high":price+0.04,
                         "low":price-0.04,"close":price})
        return rows

    def test_detects_breakout_and_returns_research_metrics(self):
        result=backtest_donchian_momentum(self.make_rows())
        self.assertTrue(result["research_only"])
        self.assertIn("trade_count",result["summary"])
        self.assertIn("net_r",result["summary"])
        self.assertGreater(result["summary"]["trade_count"],0)

    def test_rejects_insufficient_history(self):
        with self.assertRaises(ValueError):
            backtest_donchian_momentum(self.make_rows(100))

    def test_costs_reduce_net_result(self):
        rows=self.make_rows()
        zero=backtest_donchian_momentum(rows,fee_rate_per_side=0,slippage_bps_per_side=0)
        costs=backtest_donchian_momentum(rows,fee_rate_per_side=.001,slippage_bps_per_side=5)
        self.assertGreater(zero["summary"]["trade_count"],0)
        self.assertEqual(costs["summary"]["trade_count"],zero["summary"]["trade_count"])
        self.assertLess(costs["summary"]["net_r"],zero["summary"]["net_r"])


if __name__=="__main__":
    unittest.main()
