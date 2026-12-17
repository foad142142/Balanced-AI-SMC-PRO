import unittest
from unittest.mock import Mock, patch

import requests

from market.lbank import Candle, LBankMarketData, MarketDataError


class LBankMarketDataTests(unittest.TestCase):
    def test_fetches_and_sorts_v3_candles(self):
        response = Mock()
        response.json.return_value = {"code": 200, "message": "Success", "data": {
            "list": [
                {"timestamp": "2000", "open": "2", "high": "3", "low": "1",
                 "close": "2.5", "qty": "10"},
                {"timestamp": "1000", "open": "1", "high": "2", "low": "0.5",
                 "close": "1.5", "qty": "8"},
            ]
        }}
        response.raise_for_status.return_value = None
        client = LBankMarketData()
        with patch.object(client.session, "post", return_value=response) as post:
            candles = client.get_klines("BTCUSDT", "5m", "linear", 2)
        self.assertEqual([c.timestamp_ms for c in candles], [1000, 2000])
        self.assertIsInstance(candles[0], Candle)
        self.assertEqual(post.call_args.kwargs["json"]["symbol"], "BTCUSDT")
        self.assertEqual(post.call_args.kwargs["json"]["interval"], "5m")
        self.assertEqual(post.call_args.kwargs["json"]["category"], "linear")
        self.assertIn("openapi.lbank.com", post.call_args.args[0])

    def test_spot_symbol_is_normalized(self):
        response = Mock()
        response.json.return_value = {"code": 200, "data": {"list": [{
            "timestamp": "1000", "open": "1", "high": "2", "low": "0.5",
            "close": "1.5", "qty": "8"
        }]}}
        response.raise_for_status.return_value = None
        client = LBankMarketData()
        with patch.object(client.session, "post", return_value=response) as post:
            client.get_klines("BTC/USDT", "15m", "spot", 1)
        self.assertEqual(post.call_args.kwargs["json"]["symbol"], "btc_usdt")

    def test_fetches_ticker(self):
        response = Mock()
        response.json.return_value = {"code": 200, "data": {"list": [{
            "symbol": "BTCUSDT", "lastPrice": "65000",
            "price24hPcnt": "0.025"
        }]}}
        response.raise_for_status.return_value = None
        client = LBankMarketData()
        with patch.object(client.session, "post", return_value=response):
            ticker = client.get_ticker("BTCUSDT", "linear")
        self.assertEqual(ticker.last_price, 65000)
        self.assertAlmostEqual(ticker.change_24h_pct, 2.5)

    def test_rejects_invalid_interval_before_network_call(self):
        client = LBankMarketData()
        with patch.object(client.session, "post") as post:
            with self.assertRaises(ValueError):
                client.get_klines(interval="7m")
            post.assert_not_called()

    def test_reports_exchange_error(self):
        with self.assertRaises(MarketDataError):
            LBankMarketData._extract_list({"code": 10001, "message": "bad"})

    def test_reports_network_error(self):
        client = LBankMarketData()
        with patch.object(client.session, "post",
                          side_effect=requests.Timeout("timeout")):
            with self.assertRaises(MarketDataError):
                client.get_klines()


if __name__ == "__main__":
    unittest.main()
