"""Free, unauthenticated Binance Spot public candle downloader with pagination."""
from __future__ import annotations
import json
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from typing import Any

BASE_URL = "https://data-api.binance.vision/api/v3/klines"
INTERVAL_MS = {"5m": 300_000, "15m": 900_000, "1h": 3_600_000, "4h": 14_400_000}
SUPPORTED_INTERVALS = set(INTERVAL_MS)


def _request_page(symbol: str, interval: str, start_time_ms: int | None,
                  end_time_ms: int | None, timeout: int) -> list:
    params = {"symbol": symbol, "interval": interval, "limit": 1000}
    if start_time_ms is not None:
        params["startTime"] = int(start_time_ms)
    if end_time_ms is not None:
        params["endTime"] = int(end_time_ms)
    request = Request(f"{BASE_URL}?{urlencode(params)}",
                      headers={"User-Agent": "Balanced-AI-SMC-PRO/0.1"})
    with urlopen(request, timeout=timeout) as response:
        payload: Any = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, list):
        raise ValueError(f"Unexpected Binance response: {payload!r}")
    return payload


def fetch_klines_range(symbol: str, interval: str, start_time_ms: int,
                       end_time_ms: int | None = None, timeout: int = 20) -> list[dict[str, float]]:
    """Fetch every available fully closed candle in a UTC time range, in <=1000-row pages."""
    symbol = symbol.upper().strip()
    if not symbol.isalnum() or not symbol.endswith("USDT"):
        raise ValueError("symbol must be a USDT spot pair such as BTCUSDT")
    if interval not in SUPPORTED_INTERVALS:
        raise ValueError(f"interval must be one of {sorted(SUPPORTED_INTERVALS)}")
    start = int(start_time_ms)
    end = int(time.time() * 1000) if end_time_ms is None else int(end_time_ms)
    if start < 0 or end <= start:
        raise ValueError("end_time_ms must be greater than a non-negative start_time_ms")

    current_start = start
    interval_ms = INTERVAL_MS[interval]
    candles: list[dict[str, float]] = []
    seen_open_times: set[int] = set()
    while current_start <= end:
        payload = _request_page(symbol, interval, current_start, end, timeout)
        if not payload:
            break
        page_last_open = None
        for item in payload:
            if not isinstance(item, list) or len(item) < 7:
                raise ValueError("Malformed kline row returned by data provider")
            open_time, open_, high, low, close, _volume, close_time = item[:7]
            open_time, close_time = int(open_time), int(close_time)
            page_last_open = open_time if page_last_open is None else max(page_last_open, open_time)
            if open_time < start or open_time > end or open_time in seen_open_times:
                continue
            seen_open_times.add(open_time)
            candles.append({"open_time": open_time, "open": float(open_),
                            "high": float(high), "low": float(low), "close": float(close)})
        if page_last_open is None:
            break
        next_start = page_last_open + interval_ms
        if next_start <= current_start:
            raise ValueError("Candle pagination did not advance; refusing duplicate/infinite fetch")
        current_start = next_start
        if len(payload) < 1000:
            break

    now_ms = int(time.time() * 1000)
    candles = [c for c in candles if c["open_time"] + interval_ms - 1 < now_ms]
    candles.sort(key=lambda c: c["open_time"])
    if len(candles) < 35:
        raise ValueError(f"Only {len(candles)} fully closed candles received in requested range")
    return candles


def fetch_klines(symbol: str, interval: str, limit: int = 1000,
                 now_ms: int | None = None, timeout: int = 20) -> list[dict[str, float]]:
    """Backward-compatible fetch of the most recent fully closed candles (max 1000)."""
    symbol = symbol.upper().strip()
    if not symbol.isalnum() or not symbol.endswith("USDT"):
        raise ValueError("symbol must be a USDT spot pair such as BTCUSDT")
    if interval not in SUPPORTED_INTERVALS:
        raise ValueError(f"interval must be one of {sorted(SUPPORTED_INTERVALS)}")
    if not isinstance(limit, int) or not 35 <= limit <= 1000:
        raise ValueError("limit must be an integer from 35 to 1000")
    params = urlencode({"symbol": symbol, "interval": interval, "limit": limit})
    request = Request(f"{BASE_URL}?{params}", headers={"User-Agent": "Balanced-AI-SMC-PRO/0.1"})
    with urlopen(request, timeout=timeout) as response:
        payload: Any = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, list):
        raise ValueError(f"Unexpected Binance response: {payload!r}")
    current_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
    candles = []
    for item in payload:
        if not isinstance(item, list) or len(item) < 7:
            raise ValueError("Malformed kline row returned by data provider")
        open_time, open_, high, low, close, _volume, close_time = item[:7]
        if int(close_time) < current_ms:
            candles.append({"open_time": int(open_time), "open": float(open_),
                            "high": float(high), "low": float(low), "close": float(close)})
    candles.sort(key=lambda c: c["open_time"])
    if len(candles) < 35:
        raise ValueError(f"Only {len(candles)} fully closed candles received")
    return candles
