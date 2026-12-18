import json
import unittest
from unittest.mock import patch
from balanced_smc.public_data import fetch_klines, fetch_klines_history


def fake_row(open_time, close_time, price="100"):
    return [open_time, price, "101", "99", price, "10", close_time, "0", 1, "0", "0", "0"]


class PublicDataTests(unittest.TestCase):
    def test_fetches_only_fully_closed_candles(self):
        payload = [fake_row(i*60000, i*60000+59999) for i in range(35)]
        payload.append(fake_row(35*60000, 35*60000+59999))
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self): return json.dumps(payload).encode()
        with patch("balanced_smc.public_data.urlopen", return_value=Response()):
            result = fetch_klines("BTCUSDT", "5m", limit=35, now_ms=35*60000)
        self.assertEqual(len(result), 35)
        self.assertEqual(result[0]["open"], 100.0)

    def test_rejects_unsupported_pair_interval_and_limit(self):
        for args in [("BTCUSD", "5m", 100), ("BTCUSDT", "2m", 100), ("BTCUSDT", "5m", 34)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                fetch_klines(*args)

    def test_paginates_history_backwards_and_returns_chronological_rows(self):
        older = [{"open_time": i*300000, "open": 100.0, "high": 101.0,
                  "low": 99.0, "close": 100.0} for i in range(1000)]
        newer = [{"open_time": (i+1000)*300000, "open": 100.0, "high": 101.0,
                  "low": 99.0, "close": 100.0} for i in range(1000)]
        with patch("balanced_smc.public_data.fetch_klines",
                   side_effect=[newer, older]) as mocked:
            result = fetch_klines_history("BTCUSDT", "5m", total_limit=1500)
        self.assertEqual(len(result), 1500)
        self.assertEqual(result[0]["open_time"], 500*300000)
        self.assertEqual(result[-1]["open_time"], 1999*300000)
        self.assertEqual(mocked.call_count, 2)
        self.assertEqual(mocked.call_args_list[1].kwargs["end_time_ms"], 1000*300000-1)

    def test_continues_pagination_when_provider_returns_999_rows(self):
        def page(start, count):
            return [{"open_time": i*300000, "open": 100.0, "high": 101.0,
                     "low": 99.0, "close": 100.0}
                    for i in range(start, start+count)]
        newest = page(1401, 999)
        middle = page(402, 999)
        oldest = page(0, 402)
        with patch("balanced_smc.public_data.fetch_klines",
                   side_effect=[newest, middle, oldest]) as mocked:
            result = fetch_klines_history("BTCUSDT", "5m", total_limit=2400)
        self.assertEqual(len(result), 2400)
        self.assertEqual(result[0]["open_time"], 0)
        self.assertEqual(result[-1]["open_time"], 2399*300000)
        self.assertEqual(mocked.call_count, 3)

    def test_rejects_provider_error_payload(self):
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self): return b'{"code":-1,"msg":"error"}'
        with patch("balanced_smc.public_data.urlopen", return_value=Response()):
            with self.assertRaises(ValueError):
                fetch_klines("BTCUSDT", "5m", limit=35)


if __name__ == "__main__":
    unittest.main()
