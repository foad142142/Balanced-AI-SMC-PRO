import json
import unittest
from unittest.mock import patch
from balanced_smc.public_data import fetch_klines, fetch_klines_window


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

    def test_paginates_history_beyond_provider_page_limit(self):
        newest_page = [fake_row(i * 60000, i * 60000 + 59999) for i in range(1000, 2000)]
        older_page = [fake_row(i * 60000, i * 60000 + 59999) for i in (998, 999)]
        class Response:
            def __init__(self, payload): self.payload = payload
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self): return json.dumps(self.payload).encode()
        with patch("balanced_smc.public_data.urlopen",
                   side_effect=[Response(newest_page), Response(older_page)]) as mocked:
            result = fetch_klines("BTCUSDT", "5m", limit=1001, now_ms=10**12)
        self.assertEqual(len(result), 1001)
        self.assertEqual(result[0]["open_time"], 999 * 60000)
        self.assertEqual(result[-1]["open_time"], 1999 * 60000)
        self.assertEqual(mocked.call_count, 2)
        self.assertIn("endTime=", mocked.call_args_list[1].args[0].full_url)

    def test_fetches_full_5000_closed_candle_history(self):
        pages = []
        for start in (4000, 3000, 2000, 1000, 0):
            pages.append([
                fake_row(i * 60000, i * 60000 + 59999)
                for i in range(start, start + 1000)
            ])
        pages.append([fake_row(-60000, -1)])
        class Response:
            def __init__(self, payload): self.payload = payload
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self): return json.dumps(self.payload).encode()
        with patch("balanced_smc.public_data.urlopen",
                   side_effect=[Response(page) for page in pages]) as mocked:
            result = fetch_klines("BTCUSDT", "5m", limit=5000, now_ms=10**12)
        self.assertEqual(len(result), 5000)
        self.assertEqual(result[0]["open_time"], 0)
        self.assertEqual(result[-1]["open_time"], 4999 * 60000)
        self.assertEqual(mocked.call_count, 6)
        self.assertTrue(all("endTime=" in call.args[0].full_url
                            for call in mocked.call_args_list[1:]))


    def test_fetches_shared_calendar_window_with_forward_pagination(self):
        pages = [
            [fake_row(i * 300000, i * 300000 + 299999) for i in range(0, 1000)],
            [fake_row(i * 300000, i * 300000 + 299999) for i in range(1000, 1100)],
        ]
        class Response:
            def __init__(self, payload): self.payload = payload
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self): return json.dumps(self.payload).encode()
        with patch("balanced_smc.public_data.urlopen",
                   side_effect=[Response(page) for page in pages]) as mocked, \
             patch("balanced_smc.public_data.time.time", return_value=10**9):
            result = fetch_klines_window("BTCUSDT", "5m", 0, 1100 * 300000)
        self.assertEqual(len(result), 1100)
        self.assertEqual(result[0]["open_time"], 0)
        self.assertEqual(result[-1]["open_time"], 1099 * 300000)
        self.assertEqual(mocked.call_count, 2)
        self.assertIn("startTime=300000000", mocked.call_args_list[1].args[0].full_url)

    def test_rejects_unsupported_pair_interval_and_limit(self):
        for args in [("BTCUSD", "5m", 100), ("BTCUSDT", "2m", 100),
                     ("BTCUSDT", "5m", 34), ("BTCUSDT", "5m", 20001)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                fetch_klines(*args)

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
