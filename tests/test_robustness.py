import unittest

from balanced_smc.robustness import audit_candidate, summarize_trades


def trade(side, net_r):
    return {"side": side, "net_r": net_r}


class RobustnessTests(unittest.TestCase):
    def test_summary_metrics(self):
        result = summarize_trades([trade("BUY", 2.0), trade("SELL", -1.0)])
        self.assertEqual(result["trade_count"], 2)
        self.assertEqual(result["win_rate_pct"], 50.0)
        self.assertEqual(result["net_r"], 1.0)
        self.assertEqual(result["profit_factor"], 2.0)
        self.assertEqual(result["max_drawdown_r"], 1.0)

    def test_requires_both_cost_scenarios_and_multiple_positive_folds(self):
        folds = {
            "base": [[trade("BUY", 1.0)] for _ in range(3)],
            "stress": [[trade("BUY", 0.5)] for _ in range(3)],
        }
        result = audit_candidate(folds, min_trades=3, min_positive_folds=3)
        self.assertTrue(result["eligible"])
        self.assertEqual(result["base_by_direction"]["BUY"]["trade_count"], 3)

    def test_rejects_candidate_that_fails_stressed_costs(self):
        folds = {
            "base": [[trade("BUY", 1.0)] for _ in range(3)],
            "stress": [[trade("BUY", -0.1)] for _ in range(3)],
        }
        result = audit_candidate(folds, min_trades=3, min_positive_folds=3)
        self.assertFalse(result["eligible"])

    def test_rejects_too_few_trades_or_unstable_folds(self):
        folds = {
            "base": [[trade("BUY", 1.0)], [trade("BUY", -1.0)], []],
            "stress": [[trade("BUY", 0.5)], [trade("BUY", -1.2)], []],
        }
        result = audit_candidate(folds, min_trades=30, min_positive_folds=2)
        self.assertFalse(result["eligible"])

    def test_rejects_high_drawdown_even_when_net_and_pf_are_positive(self):
        base = [[trade("BUY", 5.0), trade("BUY", -11.0), trade("BUY", 10.0)],
                [trade("BUY", 1.0)], [trade("BUY", 1.0)]]
        stress = [[trade("BUY", 4.5), trade("BUY", -10.5), trade("BUY", 9.5)],
                  [trade("BUY", 0.9)], [trade("BUY", 0.9)]]
        result = audit_candidate(
            {"base": base, "stress": stress},
            min_trades=5, min_positive_folds=3, max_drawdown_r=10.0,
        )
        self.assertFalse(result["eligible"])
        self.assertFalse(result["eligibility_checks"]["base_drawdown_within_limit"])

    def test_rejects_insufficient_stress_trade_count(self):
        folds = {
            "base": [[trade("BUY", 1.0)] for _ in range(3)],
            "stress": [[trade("BUY", 1.0)], [], []],
        }
        result = audit_candidate(folds, min_trades=3, min_positive_folds=1)
        self.assertFalse(result["eligible"])
        self.assertFalse(result["eligibility_checks"]["stress_minimum_trades"])

    def test_requires_both_scenarios(self):
        with self.assertRaises(ValueError):
            audit_candidate({"base": []})


if __name__ == "__main__":
    unittest.main()
