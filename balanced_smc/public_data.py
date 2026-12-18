"""Free, unauthenticated Binance Spot public candle downloader."""
from __future__ import annotations

import json
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from typing import Any

BASE_URL = "https://data-api.binance.vision/api/v3/klines"
SUPPORTED_INTERVALS = {"5m", "15m", "1h", "4h"}
MAX_PAGE_SIZE = 1000
MAX_HISTORY_CANDLES = 20000
INTERVAL_MS = {"5m": 300_000, "15m": 900_000, "1h": 3_600_000, "4h": 14_400_000}


def fetch_klines(symbol: str, interval: str, limit: int = 1000,
                 now_ms: int | None = None, timeout: int = 20) -> list[dict[str, float]]:
    """Fetch the most recent fully closed OHLC candles, paging backward if needed."""
    symbol = symbol.upper().strip()
    if not symbol.isalnum() or not symbol.endswith("USDT"):
        raise ValueError("symbol must be a USDT spot pair such as BTCUSDT")
    if interval not in SUPPORTED_INTERVALS:
        raise ValueError(f"interval must be one of {sorted(SUPPORTED_INTERVALS)}")
    if not isinstance(limit, int) or not 35 <= limit <= MAX_HISTORY_CANDLES:
        raise ValueError(f"limit must be an integer from 35 to {MAX_HISTORY_CANDLES}")

    current_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
    raw_rows: list[list[Any]] = []
    end_time: int | None = None
    # Request one extra raw row because the newest Binance kline may still be open.
    # After excluding unfinished candles, this preserves the requested closed-candle count.
    remaining = limit + 1

    while remaining > 0:
        page_size = min(MAX_PAGE_SIZE, remaining)
        params: dict[str, Any] = {
            "symbol": symbol, "interval": interval, "limit": page_size,
        }
        if end_time is not None:
            params["endTime"] = end_time
        request = Request(
            f"{BASE_URL}?{urlencode(params)}",
            headers={"User-Agent": "Balanced-AI-SMC-PRO/0.1"},
        )
        with urlopen(request, timeout=timeout) as response:
            payload: Any = json.loads(response.read().decode("utf-8"))
        if not isinstance(payload, list):
            raise ValueError(f"Unexpected Binance response: {payload!r}")
        if not payload:
            break
        for item in payload:
            if not isinstance(item, list) or len(item) < 7:
                raise ValueError("Malformed kline row returned by data provider")
        raw_rows.extend(payload)
        remaining -= len(payload)
        earliest_open = min(int(item[0]) for item in payload)
        end_time = earliest_open - 1
        if len(payload) < page_size:
            break

    # Deduplicate defensively, sort chronologically, and exclude unfinished candles.
    by_open_time: dict[int, dict[str, float]] = {}
    for item in raw_rows:
        open_time, open_, high, low, close, _volume, close_time = item[:7]
        if int(close_time) >= current_ms:
            continue
        by_open_time[int(open_time)] = {
            "open_time": int(open_time),
            "open": float(open_),
            "high": float(high),
            "low": float(low),
            "close": float(close),
        }
    candles = sorted(by_open_time.values(), key=lambda candle: candle["open_time"])
    if len(candles) < 35:
        raise ValueError(f"Only {len(candles)} fully closed candles received")
    return candles[-limit:]


def fetch_klines_window(symbol: str, interval: str, start_time_ms: int,
                        end_time_ms: int, timeout: int = 20) -> list[dict[str, float]]:
    """Fetch fully closed candles whose open times fall in one shared UTC window."""
    symbol = symbol.upper().strip()
    if not symbol.isalnum() or not symbol.endswith("USDT"):
        raise ValueError("symbol must be a USDT spot pair such as BTCUSDT")
    if interval not in SUPPORTED_INTERVALS:
        raise ValueError(f"interval must be one of {sorted(SUPPORTED_INTERVALS)}")
    if not isinstance(start_time_ms, int) or not isinstance(end_time_ms, int):
        raise ValueError("window boundaries must be integer Unix milliseconds")
    if start_time_ms < 0 or end_time_ms <= start_time_ms:
        raise ValueError("end_time_ms must be greater than a non-negative start_time_ms")

    current_ms = int(time.time() * 1000)
    query_end = min(end_time_ms, current_ms - 1)
    next_start = start_time_ms
    rows_by_time: dict[int, dict[str, float]] = {}
    interval_ms = INTERVAL_MS[interval]
    while next_start <= query_end:
        params = {"symbol": symbol, "interval": interval, "limit": MAX_PAGE_SIZE,
                  "startTime": next_start, "endTime": query_end}
        request = Request(f"{BASE_URL}?{urlencode(params)}",
                          headers={"User-Agent": "Balanced-AI-SMC-PRO/0.1"})
        with urlopen(request, timeout=timeout) as response:
            payload: Any = json.loads(response.read().decode("utf-8"))
        if not isinstance(payload, list):
            raise ValueError(f"Unexpected Binance response: {payload!r}")
        if not payload:
            break
        for item in payload:
            if not isinstance(item, list) or len(item) < 7:
                raise ValueError("Malformed kline row returned by data provider")
            open_time, open_, high, low, close, _volume, close_time = item[:7]
            open_time = int(open_time)
            if start_time_ms <= open_time <= query_end and int(close_time) < current_ms:
                rows_by_time[open_time] = {
                    "open_time": open_time, "open": float(open_),
                    "high": float(high), "low": float(low), "close": float(close),
                }
        last_open = max(int(item[0]) for item in payload)
        next_page_start = last_open + interval_ms
        if next_page_start <= next_start:
            raise ValueError("Candle provider pagination did not advance")
        next_start = next_page_start
        if len(payload) < MAX_PAGE_SIZE:
            break
    candles = sorted(rows_by_time.values(), key=lambda candle: candle["open_time"])
    if len(candles) < 35:
        raise ValueError(f"Only {len(candles)} fully closed candles received in requested window")
    return candles
