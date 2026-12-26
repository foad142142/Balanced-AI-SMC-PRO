import json
import unittest
from unittest.mock import patch

from balanced_smc.lbank_data import fetch_linear_klines


def row(timestamp, price="100"):
    return {"timestamp": str(timestamp), "open": price, "high": "102",
            "low": "98", "close": price, "qty": "1", "amount": "100"}


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return None
    def read(self):
        return json.dumps(self.payload).encode()


class LBankDataTests(unittest.TestCase):
    def test_linear_request_filters_forming_candle(self):
        step = 300_000
        payload = {"code": 200, "data": {"list": [row(i * step) for i in range(30)]}}
        with patch("balanced_smc.lbank_data.urlopen", return_value=FakeResponse(payload)) as mocked:
            result = fetch_linear_klines("BTCUSDT", "5m", 30, now_ms=30 * step)
        self.assertEqual(len(result), 30)
        self.assertEqual(result[-1]["open_time"], 29 * step)
        request = mocked.call_args.args[0]
        self.assertEqual(request.method, "POST")
        body = json.loads(request.data.decode())
        self.assertEqual(body["category"], "linear")
        self.assertEqual(body["symbol"], "BTCUSDT")
        self.assertIn("Ex-timestamp", request.headers)

    def test_current_unclosed_candle_is_removed(self):
        step = 900_000
        payload = {"code": "200", "data": {"list": [row(i * step) for i in range(31)]}}
        with patch("balanced_smc.lbank_data.urlopen", return_value=FakeResponse(payload)):
            result = fetch_linear_klines("BTCUSDT", "15m", 30, now_ms=30 * step)
        self.assertEqual(result[-1]["open_time"], 29 * step)
        self.assertEqual(len(result), 30)

    def test_rejects_bad_response(self):
        with patch("balanced_smc.lbank_data.urlopen", return_value=FakeResponse({"code": 1001})):
            with self.assertRaises(ValueError):
                fetch_linear_klines("BTCUSDT", "5m", 30, now_ms=10_000_000)

    def test_rejects_invalid_symbol_and_interval(self):
        with self.assertRaises(ValueError):
            fetch_linear_klines("BTCUSD", "5m", 30)
        with self.assertRaises(ValueError):
            fetch_linear_klines("BTCUSDT", "2m", 30)


if __name__ == "__main__":
    unittest.main()
