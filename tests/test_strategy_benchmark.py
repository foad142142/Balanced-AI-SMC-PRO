import unittest
from balanced_smc.strategy_benchmark import STRATEGIES, run_candidate_backtest, compare_strategies


def candles(n=100):
    rows=[]
    price=100.0
    for i in range(n):
        op=price
        price += 0.15 if i%3 else -0.05
        cl=price
        rows.append({"open_time":i*900000,"open":op,"high":max(op,cl)+0.4,
                     "low":min(op,cl)-0.4,"close":cl})
    return rows


class StrategyBenchmarkTests(unittest.TestCase):
    def test_all_eight_candidates_are_registered(self):
        self.assertEqual(len(STRATEGIES),8)
        self.assertIn("institutional_orderflow_proxy",STRATEGIES)
        self.assertIn("advanced_price_action",STRATEGIES)
        self.assertIn("advanced_smc",STRATEGIES)

    def test_costs_cannot_improve_net_result(self):
        data=candles(160)
        free=run_candidate_backtest(data,"trend_pullback",fee_rate=0,slippage_bps_per_side=0)
        costly=run_candidate_backtest(data,"trend_pullback",fee_rate=.001,slippage_bps_per_side=5)
        self.assertLessEqual(costly["summary"]["net_r"],free["summary"]["net_r"])

    def test_comparison_uses_all_candidates(self):
        result=compare_strategies(candles(160),fee_rate=0,slippage_bps_per_side=0)
        self.assertEqual(len(result["results"]),8)
        self.assertTrue(all(x["research_only"] for x in result["results"]))

    def test_unknown_strategy_rejected(self):
        with self.assertRaises(ValueError):
            run_candidate_backtest(candles(),"made_up")


if __name__=="__main__": unittest.main()
