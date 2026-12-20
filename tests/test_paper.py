import tempfile
import unittest
from pathlib import Path

from balanced_smc.paper import PaperBroker


class PaperBrokerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.broker = PaperBroker(Path(self.tmp.name) / "paper.db", initial_cash=10_000,
                                  risk_fraction=0.01, fee_bps=0, slippage_bps=0)

    def tearDown(self):
        self.broker.close()
        self.tmp.cleanup()

    def signal(self):
        return {"signal": "PAPER_BUY", "score": 85, "entry": 100, "stop_loss": 98,
                "take_profit_1": 102, "timeframe": "M15", "reasons": ["test"]}

    def test_opens_risk_sized_paper_position(self):
        trade_id = self.broker.open_from_signal("BTCUSDT", self.signal(), {"close_time": "t1"})
        self.assertIsNotNone(trade_id)
        self.assertEqual(self.broker.snapshot()["open_positions"], 1)
        self.assertAlmostEqual(self.broker.snapshot()["cash"], 5_000)  # 50 BTC at $100 is reserved from available cash

    def test_duplicate_symbol_position_is_rejected(self):
        self.broker.open_from_signal("BTCUSDT", self.signal(), {"close_time": "t1"})
        self.assertIsNone(self.broker.open_from_signal("BTCUSDT", self.signal(), {"close_time": "t2"}))

    def test_stop_first_when_stop_and_target_hit_same_candle(self):
        self.broker.open_from_signal("BTCUSDT", self.signal(), {"close_time": "t1"})
        closed = self.broker.process_candle("BTCUSDT", {"low": 97, "high": 103, "close_time": "t2"})
        self.assertEqual(len(closed), 1)
        self.assertEqual(self.broker.snapshot()["closed_trades"], 1)
        self.assertAlmostEqual(self.broker.snapshot()["net_pnl"], -100)
        # The reserved $5,000 notional is released; the $100 stop loss remains realized.
        self.assertAlmostEqual(self.broker.snapshot()["cash"], 9_900)

    def test_low_score_or_no_trade_never_opens(self):
        bad = self.signal()
        bad["score"] = 79
        self.assertIsNone(self.broker.open_from_signal("BTCUSDT", bad, {"close_time": "t1"}))
        bad["score"] = 90
        bad["signal"] = "NO_TRADE"
        self.assertIsNone(self.broker.open_from_signal("BTCUSDT", bad, {"close_time": "t1"}))

    def test_spot_paper_broker_rejects_short_sell(self):
        short = self.signal()
        short.update({"signal": "PAPER_SELL", "entry": 100, "stop_loss": 102,
                      "take_profit_1": 98})
        self.assertIsNone(self.broker.open_from_signal("BTCUSDT", short, {"close_time": "t1"}))
        self.assertEqual(self.broker.snapshot()["open_positions"], 0)


if __name__ == "__main__":
    unittest.main()
