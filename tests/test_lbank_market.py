import unittest
from unittest.mock import Mock, patch

import requests

from market.lbank import Candle, LBankMarketData, MarketDataError


class LBankMarketDataTests(unittest.TestCase):
    def test_fetches_and_sorts_candles_without_credentials(self):
        payload = {"error_code": 0, "data": [
            {"timestamp": "2000", "open": "2", "high": "3", "low": "1",
             "close": "2.5", "qty": "10"},
            {"timestamp": "1000", "open": "1", "high": "2", "low": "0.5",
             "close": "1.5", "qty": "8"},
        ]}
        response = Mock()
        response.json.return_value = payload
        response.raise_for_status.return_value = None

        client = LBankMarketData()
        with patch.object(client.session, "post", return_value=response) as post:
            candles = client.get_klines("BTCUSDT", "5m", "linear", 2)

        self.assertEqual([c.timestamp_ms for c in candles], [1000, 2000])
        self.assertIsInstance(candles[0], Candle)
        self.assertEqual(post.call_args.kwargs["data"]["category"], "linear")
        self.assertEqual(post.call_args.kwargs["data"]["interval"], "5m")

    def test_rejects_invalid_interval_before_network_call(self):
        client = LBankMarketData()
        with patch.object(client.session, "post") as post:
            with self.assertRaises(ValueError):
                client.get_klines(interval="7m")
            post.assert_not_called()

    def test_reports_exchange_error(self):
        with self.assertRaises(MarketDataError):
            LBankMarketData._extract_rows(
                {"error_code": 10001, "msg": "invalid request"}
            )

    def test_reports_network_error(self):
        client = LBankMarketData()
        with patch.object(
            client.session, "post",
            side_effect=requests.Timeout("timeout")
        ):
            with self.assertRaises(MarketDataError):
                client.get_klines()


if __name__ == "__main__":
    unittest.main()
