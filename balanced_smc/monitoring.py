"""Small safety helpers for scheduled, research-only market monitoring."""
from __future__ import annotations

import math
from typing import Any, Mapping, Sequence


def calculate_adx(candles: Sequence[Mapping[str, Any]], period: int = 14) -> float:
    """Calculate latest Wilder ADX from chronological OHLC candles."""
    if period < 2 or len(candles) < (2 * period + 1):
        raise ValueError(f"ADX requires at least {2 * period + 1} candles")
    highs = [float(row["high"]) for row in candles]
    lows = [float(row["low"]) for row in candles]
    closes = [float(row["close"]) for row in candles]
    if not all(math.isfinite(x) for x in highs + lows + closes):
        raise ValueError("ADX input contains non-finite prices")

    tr: list[float] = []
    plus_dm: list[float] = []
    minus_dm: list[float] = []
    for i in range(1, len(candles)):
        up = highs[i] - highs[i - 1]
        down = lows[i - 1] - lows[i]
        plus_dm.append(up if up > down and up > 0 else 0.0)
        minus_dm.append(down if down > up and down > 0 else 0.0)
        tr.append(max(highs[i] - lows[i],
                      abs(highs[i] - closes[i - 1]),
                      abs(lows[i] - closes[i - 1])))

    smoothed_tr = sum(tr[:period])
    smoothed_plus = sum(plus_dm[:period])
    smoothed_minus = sum(minus_dm[:period])
    dx_values: list[float] = []

    def dx_value() -> float:
        if smoothed_tr <= 0:
            return 0.0
        plus_di = 100.0 * smoothed_plus / smoothed_tr
        minus_di = 100.0 * smoothed_minus / smoothed_tr
        denominator = plus_di + minus_di
        return 100.0 * abs(plus_di - minus_di) / denominator if denominator else 0.0

    dx_values.append(dx_value())
    for i in range(period, len(tr)):
        smoothed_tr = smoothed_tr - smoothed_tr / period + tr[i]
        smoothed_plus = smoothed_plus - smoothed_plus / period + plus_dm[i]
        smoothed_minus = smoothed_minus - smoothed_minus / period + minus_dm[i]
        dx_values.append(dx_value())

    if len(dx_values) < period:
        raise ValueError("Insufficient directional movement values for ADX")
    adx = sum(dx_values[:period]) / period
    for value in dx_values[period:]:
        adx = ((adx * (period - 1)) + value) / period
    return adx


def should_send_signal(result: Mapping[str, Any], adx_h1: float,
                       adx_m15: float, minimum_adx: float = 20.0) -> bool:
    """Fail closed unless strategy and both higher-timeframe ADX gates pass."""
    return (
        result.get("signal") in ("PAPER_BUY", "PAPER_SELL")
        and int(result.get("score", 0)) >= 80
        and adx_h1 >= minimum_adx
        and adx_m15 >= minimum_adx
    )


def signal_state(result: Mapping[str, Any], adx_h1: float,
                 adx_m15: float, minimum_adx: float = 20.0) -> str:
    """Return stable directional state; NO_TRADE resets the alert latch."""
    if not should_send_signal(result, adx_h1, adx_m15, minimum_adx):
        return "NO_TRADE"
    return str(result["signal"])
