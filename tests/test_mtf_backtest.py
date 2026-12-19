import unittest
from unittest.mock import patch
from balanced_smc.mtf_backtest import run_hierarchical_backtest
from balanced_smc.multi_timeframe import DURATIONS_MS

def make(tf, n=40):
    step=DURATIONS_MS[tf]
    return [{"open_time":-n*step+i*step,"open":100.0,"high":102.0,"low":98.0,"close":101.0}
            for i in range(n)]

class HierarchicalBacktestTests(unittest.TestCase):
    def setUp(self):
        self.data={tf:make(tf) for tf in ("H4","H1","M15","M5")}

    @patch("balanced_smc.mtf_backtest.analyze_hierarchical")
    def test_walk_forward_uses_only_closed_history_and_enters_next_open(self, mocked):
        mocked.return_value={"signal":"PAPER_BUY","direction":"BUY","score":90,
                             "stop_loss":99.0}
        self.data["M5"][36]["open"]=100.0
        self.data["M5"][37]["open"]=100.0
        self.data["M5"][37]["high"]=104.0
        self.data["M5"][37]["low"]=100.0
        report=run_hierarchical_backtest(self.data,warmup=35,fee_rate=0.0)
        self.assertGreater(report["evaluated_decisions"],0)
        self.assertEqual(report["trades"][0]["entry_index"],36)
        first=mocked.call_args_list[0].args[0]
        self.assertEqual(first["M5"][-1]["open_time"],self.data["M5"][35]["open_time"])
        self.assertTrue(all(x["open_time"]+DURATIONS_MS["H4"] <=
                            self.data["M5"][35]["open_time"]+DURATIONS_MS["M5"]
                            for x in first["H4"]))

    @patch("balanced_smc.mtf_backtest.analyze_hierarchical")
    def test_waits_for_30_closed_candles_on_each_higher_timeframe(self, mocked):
        mocked.return_value={"signal":"NO_TRADE","direction":"NONE","score":0}
        data={tf:make(tf, n) for tf,n in
              (("H4",40),("H1",40),("M15",40),("M5",120))}
        report=run_hierarchical_backtest(data,warmup=35)
        self.assertGreater(report["evaluated_decisions"],0)
        first=mocked.call_args_list[0].args[0]
        for tf in ("M15", "H1", "H4"):
            self.assertGreaterEqual(len(first[tf]),30)
        decision_time = first["M5"][-1]["open_time"] + DURATIONS_MS["M5"]
        for tf in ("M15", "H1", "H4"):
            closed = [x["open_time"] + DURATIONS_MS[tf] for x in data[tf]]
            self.assertGreaterEqual(sum(t <= decision_time for t in closed), 30)
        # First decision must be the earliest M5 close at which all higher
        # timeframes have 30 fully closed candles, not a hard-coded index.
        required_close = max(
            sorted(x["open_time"] + DURATIONS_MS[tf] for x in data[tf])[29]
            for tf in ("M15", "H1", "H4")
        )
        expected_index = next(
            i for i, x in enumerate(data["M5"])
            if x["open_time"] + DURATIONS_MS["M5"] >= required_close
        )
        self.assertEqual(first["M5"][-1]["open_time"], data["M5"][expected_index]["open_time"])

    def test_rejects_missing_timeframe(self):
        data=dict(self.data); del data["H1"]
        with self.assertRaisesRegex(ValueError,"required"):
            run_hierarchical_backtest(data)

    def test_rejects_gapped_m5_history(self):
        data={k:list(v) for k,v in self.data.items()}
        data["M5"].pop(10)
        with self.assertRaisesRegex(ValueError,"aligned and contiguous"):
            run_hierarchical_backtest(data)

if __name__=="__main__":
    unittest.main()
