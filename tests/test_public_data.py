import json
import unittest
from unittest.mock import patch
from balanced_smc.public_data import fetch_klines, fetch_klines_range


def fake_row(open_time, close_time, price="100"):
    return [open_time, price, "101", "99", price, "10", close_time, "0", 1, "0", "0", "0"]


class Response:
    def __init__(self, payload): self.payload = payload
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def read(self): return json.dumps(self.payload).encode()


class PublicDataTests(unittest.TestCase):
    def test_fetches_only_fully_closed_candles(self):
        payload = [fake_row(i*60000, i*60000+59999) for i in range(35)]
        payload.append(fake_row(35*60000, 35*60000+59999))
        with patch("balanced_smc.public_data.urlopen", return_value=Response(payload)):
            result = fetch_klines("BTCUSDT", "5m", limit=35, now_ms=35*60000)
        self.assertEqual(len(result), 35)
        self.assertEqual(result[0]["open"], 100.0)

    def test_rejects_unsupported_pair_interval_and_limit(self):
        for args in [("BTCUSD", "5m", 100), ("BTCUSDT", "2m", 100), ("BTCUSDT", "5m", 34)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                fetch_klines(*args)

    def test_rejects_provider_error_payload(self):
        with patch("balanced_smc.public_data.urlopen", return_value=Response({"code":-1,"msg":"error"})):
            with self.assertRaises(ValueError):
                fetch_klines("BTCUSDT", "5m", limit=35)

    def test_range_fetch_paginates_and_deduplicates(self):
        first = [fake_row(i*300000, i*300000+299999) for i in range(1000)]
        second = [fake_row(i*300000, i*300000+299999) for i in range(999, 1035)]
        with patch("balanced_smc.public_data.urlopen",
                   side_effect=[Response(first), Response(second)]):
            result = fetch_klines_range("BTCUSDT", "5m", 0, 1034*300000+299999)
        self.assertEqual(len(result), 1035)
        self.assertEqual(len({x["open_time"] for x in result}), 1035)
        self.assertEqual(result[-1]["open_time"], 1034*300000)

    def test_range_fetch_rejects_nonadvancing_page(self):
        page = [fake_row(0, 299999) for _ in range(1000)]
        with patch("balanced_smc.public_data.urlopen", return_value=Response(page)):
            with self.assertRaises(ValueError):
                fetch_klines_range("BTCUSDT", "5m", 0, 500000000)


if __name__ == "__main__":
    unittest.main()
