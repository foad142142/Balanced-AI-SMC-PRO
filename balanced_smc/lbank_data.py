"""Public LBank V3 linear-futures market data adapter.

Only public market data is used; no API key or trading permission is required.
The V3 Kline endpoint may include the currently-forming candle, so this
module filters candles until their full interval has elapsed.
"""
from __future__ import annotations

import json
import time
from urllib.request import Request, urlopen
from typing import Any

BASE_URL = "https://openapi.lbank.com/api/v3/market/kline"
SUPPORTED_INTERVALS = {"5m": 300_000, "15m": 900_000,
                       "1h": 3_600_000, "4h": 14_400_000}


def fetch_linear_klines(
    symbol: str,
    interval: str,
    limit: int = 300,
    *,
    now_ms: int | None = None,
    timeout: int = 20,
) -> list[dict[str, float | int]]:
    """Return chronological, fully-closed LBank linear-futures OHLC candles."""
    symbol = symbol.upper().strip()
    if not symbol.isalnum() or not symbol.endswith("USDT"):
        raise ValueError("symbol must be a USDT linear contract such as BTCUSDT")
    if interval not in SUPPORTED_INTERVALS:
        raise ValueError(f"interval must be one of {sorted(SUPPORTED_INTERVALS)}")
    if not isinstance(limit, int) or not 30 <= limit <= 1000:
        raise ValueError("limit must be an integer from 30 to 1000")

    payload = json.dumps({
        "category": "linear",
        "symbol": symbol,
        "interval": interval,
        "limit": limit,
        "type": "market",
    }).encode("utf-8")
    timestamp_ns = str(time.time_ns())
    request = Request(
        BASE_URL,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "ex-timestamp": timestamp_ns,
            "User-Agent": "Balanced-AI-SMC-PRO/0.1",
        },
        method="POST",
    )
    with urlopen(request, timeout=timeout) as response:
        result: Any = json.loads(response.read().decode("utf-8"))

    if not isinstance(result, dict) or str(result.get("code")) != "200":
        raise ValueError(f"Unexpected LBank V3 response: {result!r}")
    rows = result.get("data", {}).get("list") if isinstance(result.get("data"), dict) else None
    if not isinstance(rows, list):
        raise ValueError("LBank response does not contain data.list")

    current_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
    interval_ms = SUPPORTED_INTERVALS[interval]
    candles: dict[int, dict[str, float | int]] = {}
    for item in rows:
        if not isinstance(item, dict):
            raise ValueError("Malformed LBank kline row")
        try:
            open_time = int(item["timestamp"])
            candle = {
                "open_time": open_time,
                "open": float(item["open"]),
                "high": float(item["high"]),
                "low": float(item["low"]),
                "close": float(item["close"]),
            }
        except (KeyError, TypeError, ValueError, OverflowError):
            raise ValueError("Malformed timestamp or OHLC value in LBank kline") from None
        values = (candle["open"], candle["high"], candle["low"], candle["close"])
        if not all(__import__("math").isfinite(float(value)) for value in values):
            raise ValueError("Non-finite OHLC value in LBank kline")
        if int(candle["open_time"]) % interval_ms != 0:
            raise ValueError("LBank candle timestamp is not aligned to its UTC interval")
        if float(candle["high"]) < max(float(candle["open"]), float(candle["close"]), float(candle["low"])):
            raise ValueError("Inconsistent LBank OHLC high")
        if float(candle["low"]) > min(float(candle["open"]), float(candle["close"]), float(candle["high"])):
            raise ValueError("Inconsistent LBank OHLC low")
        # V3 returns the latest candle too; do not use it until its interval closes.
        if open_time + interval_ms <= current_ms:
            candles[open_time] = candle

    ordered = [candles[key] for key in sorted(candles)]
    if len(ordered) < 30:
        raise ValueError(f"Only {len(ordered)} fully closed {interval} LBank candles received")
    return ordered[-limit:]
