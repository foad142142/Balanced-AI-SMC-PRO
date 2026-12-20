import unittest

from balanced_smc.validation import apply_execution_costs, run_walk_forward


class ExecutionCostTests(unittest.TestCase):
    def test_spread_and_slippage_reduce_net_r_and_recompute_metrics(self):
        candles = [
            {"open_time": i * 300000, "open": 100.0, "high": 101.0,
             "low": 99.0, "close": 100.0}
            for i in range(40)
        ]
        report = {
            "trades": [{
                "entry": 100.0, "exit": 102.0, "stop_loss": 99.0,
                "entry_time_index": 1, "exit_time_index": 9,
                "outcome_r": 1.9,
            }],
            "summary": {"trade_count": 1, "assumptions": []},
        }
        result = apply_execution_costs(report, candles, spread_bps=2,
                                       slippage_bps=3, funding_bps_per_8h=1)
        trade = result["trades"][0]
        self.assertGreater(trade["spread_cost_r"], 0)
        self.assertGreater(trade["slippage_cost_r"], 0)
        self.assertGreater(trade["funding_cost_r"], 0)
        self.assertLess(trade["outcome_r"], 1.9)
        self.assertAlmostEqual(result["summary"]["net_r"], trade["outcome_r"])

    def test_walk_forward_reports_consecutive_holdout_folds(self):
        candles = [
            {"open_time": i * 300000, "open": 100.0, "high": 101.0,
             "low": 99.0, "close": 100.2}
            for i in range(150)
        ]
        result = run_walk_forward(candles, timeframe="M5", folds=3)
        self.assertEqual(result["fold_count"], 3)
        self.assertEqual(len(result["folds"]), 3)
        self.assertFalse(result["parameter_tuning"])
        self.assertTrue(all(f["test_candles"] > 0 for f in result["folds"]))

    def test_funding_cashflow_changes_sign_with_position_and_rate(self):
        candles = [
            {"open_time": i * 300000, "open": 100.0, "high": 101.0,
             "low": 99.0, "close": 100.0}
            for i in range(97)
        ]

        def outcome(side, funding_rate):
            report = {
                "trades": [{
                    "side": side, "entry": 100.0, "exit": 100.0,
                    "stop_loss": 99.0, "entry_time_index": 0,
                    "exit_time_index": 96, "outcome_r": 1.0,
                }],
                "summary": {"trade_count": 1, "assumptions": []},
            }
            return apply_execution_costs(
                report, candles, spread_bps=0, slippage_bps=0,
                funding_bps_per_8h=funding_rate,
            )["trades"][0]["outcome_r"]

        # A positive rate is paid by longs and received by shorts.
        self.assertAlmostEqual(outcome("BUY", 10), 0.9)
        self.assertAlmostEqual(outcome("SELL", 10), 1.1)
        # A negative rate reverses those cashflows.
        self.assertAlmostEqual(outcome("BUY", -10), 1.1)
        self.assertAlmostEqual(outcome("SELL", -10), 0.9)

    def test_timestamped_funding_events_apply_only_inside_trade_window(self):
        candles = [
            {"open_time": i * 300000, "open": 100.0, "high": 101.0,
             "low": 99.0, "close": 100.0}
            for i in range(20)
        ]
        report = {
            "trades": [{
                "side": "BUY", "entry": 100.0, "exit": 100.0,
                "stop_loss": 99.0, "entry_time_index": 2,
                "exit_time_index": 12, "outcome_r": 1.0,
            }],
            "summary": {"trade_count": 1, "assumptions": []},
        }
        events = [
            {"funding_rate": 0.001, "funding_time_ms": 3 * 300000},
            {"funding_rate": -0.0005, "funding_time_ms": 8 * 300000},
            {"funding_rate": 0.010, "funding_time_ms": 13 * 300000},
        ]
        result = apply_execution_costs(
            report, candles, spread_bps=0, slippage_bps=0,
            funding_events=events,
        )
        # Only first two events fall after entry and at/before exit.
        self.assertAlmostEqual(result["trades"][0]["funding_cost_r"], 0.05)
        self.assertEqual(result["summary"]["execution_cost_model"]["funding_event_count"], 3)

    def test_invalid_cost_assumptions_rejected(self):
        with self.assertRaises(ValueError):
            apply_execution_costs({"trades": [], "summary": {}}, [],
                                  spread_bps=-1)


if __name__ == "__main__":
    unittest.main()
