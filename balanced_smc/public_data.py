"""Free, unauthenticated Binance Spot public candle downloader."""
from __future__ import annotations

import json
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from typing import Any

BASE_URL = "https://data-api.binance.vision/api/v3/klines"
SUPPORTED_INTERVALS = {"5m", "15m", "1h", "4h"}


def fetch_klines(symbol: str, interval: str, limit: int = 1000,
                 now_ms: int | None = None, timeout: int = 20,
                 end_time_ms: int | None = None) -> list[dict[str, float]]:
    """Fetch most recent fully closed OHLC candles; no API key is required."""
    symbol = symbol.upper().strip()
    if not symbol.isalnum() or not symbol.endswith("USDT"):
        raise ValueError("symbol must be a USDT spot pair such as BTCUSDT")
    if interval not in SUPPORTED_INTERVALS:
        raise ValueError(f"interval must be one of {sorted(SUPPORTED_INTERVALS)}")
    if not isinstance(limit, int) or not 35 <= limit <= 1000:
        raise ValueError("limit must be an integer from 35 to 1000")
    query = {"symbol": symbol, "interval": interval, "limit": limit}
    if end_time_ms is not None:
        query["endTime"] = int(end_time_ms)
    params = urlencode(query)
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
        # Never feed an unfinished candle to the strategy.
        if int(close_time) >= current_ms:
            continue
        candles.append({
            "open_time": int(open_time),
            "open": float(open_),
            "high": float(high),
            "low": float(low),
            "close": float(close),
        })
    candles.sort(key=lambda candle: candle["open_time"])
    if len(candles) < 35:
        raise ValueError(f"Only {len(candles)} fully closed candles received")
    return candles



def fetch_klines_history(symbol: str, interval: str, total_limit: int = 3000,
                         timeout: int = 20) -> list[dict[str, float]]:
    """Fetch a contiguous recent history using backward-paginated public klines."""
    if not isinstance(total_limit, int) or not 35 <= total_limit <= 10000:
        raise ValueError("total_limit must be an integer from 35 to 10000")
    collected: dict[int, dict[str, float]] = {}
    end_time = None
    while len(collected) < total_limit:
        page_limit = 1000
        page = fetch_klines(symbol, interval, page_limit, timeout=timeout,
                            end_time_ms=end_time)
        if not page:
            break
        previous_count = len(collected)
        for candle in page:
            collected[int(candle["open_time"])] = candle
        earliest = min(int(c["open_time"]) for c in page)
        if end_time is not None and earliest >= end_time:
            raise ValueError(f"{interval} pagination did not move backwards")
        end_time = earliest - 1
        # Some public-data responses contain 999 rows despite a 1000-row
        # request. A short page is not proof that the history has ended.
        if len(collected) == previous_count:
            break
    result = [collected[t] for t in sorted(collected)]
    if len(result) < 35:
        raise ValueError(f"Only {len(result)} closed {interval} candles received")
    return result[-total_limit:]
