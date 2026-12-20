"""Public Binance Spot candle adapter; returns closed OHLC candles only."""
from __future__ import annotations

import time
from typing import Any
import requests

BASE_URL = "https://api.binance.com/api/v3/klines"
INTERVALS = {"M5": "5m", "M15": "15m", "H1": "1h", "H4": "4h"}


def fetch_closed_candles(symbol: str = "BTCUSDT", timeframe: str = "M15",
                         limit: int = 300, timeout: float = 12.0) -> list[dict[str, Any]]:
    if timeframe not in INTERVALS:
        raise ValueError(f"Unsupported timeframe: {timeframe}")
    if not 30 <= limit <= 1000:
        raise ValueError("limit must be between 30 and 1000")
    response = requests.get(BASE_URL, params={"symbol": symbol.upper(),
                            "interval": INTERVALS[timeframe], "limit": limit}, timeout=timeout)
    response.raise_for_status()
    now_ms = int(time.time() * 1000)
    rows = []
    for item in response.json():
        open_ms, close_ms = int(item[0]), int(item[6])
        if close_ms >= now_ms:
            continue
        rows.append({"open_time": open_ms, "close_time": close_ms,
                     "open": float(item[1]), "high": float(item[2]),
                     "low": float(item[3]), "close": float(item[4]),
                     "volume": float(item[5])})
    if len(rows) < 30:
        raise ValueError("Fewer than 30 closed candles received")
    return rows
