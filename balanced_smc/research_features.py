"""Research-only candle feature diagnostics for IMSE.

These deterministic helpers do not place orders and are not wired into the
production signal path. Missing volume is reported as unavailable, never
invented. Inputs must be closed, chronologically ordered OHLC candles.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping
import math

from .engine import validate_candles


def _rows(candles: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    raw = list(candles)
    prices = validate_candles(raw)
    out: list[dict[str, Any]] = []
    for i, (src, price) in enumerate(zip(raw, prices)):
        row: dict[str, Any] = dict(price)
        if "volume" in src and src["volume"] is not None:
            try:
                volume = float(src["volume"])
            except (TypeError, ValueError, OverflowError):
                raise ValueError(f"Invalid volume in candle {i}") from None
            if not math.isfinite(volume) or volume < 0:
                raise ValueError(f"Invalid volume in candle {i}")
            row["volume"] = volume
        out.append(row)
    return out


def _atr(rows: list[dict[str, Any]], period: int = 14) -> float:
    tr = []
    for i in range(1, len(rows)):
        prev = rows[i - 1]["close"]
        cur = rows[i]
        tr.append(max(cur["high"] - cur["low"],
                      abs(cur["high"] - prev), abs(cur["low"] - prev)))
    sample = tr[-period:]
    return sum(sample) / len(sample) if sample else 0.0


def fibonacci_context(candles: Iterable[Mapping[str, Any]],
                      lookback: int = 60) -> dict[str, Any]:
    """Describe retracement levels of the objectively observed lookback range.

    This is a context diagnostic, not swing-anchored trade advice. A production
    implementation must use confirmed pivots and a frozen anchor rule.
    """
    rows = _rows(candles)
    if not isinstance(lookback, int) or lookback < 10:
        raise ValueError("lookback must be an integer >= 10")
    window = rows[-min(lookback, len(rows)):]
    high = max(r["high"] for r in window)
    low = min(r["low"] for r in window)
    span = high - low
    if span <= 0:
        return {"available": False, "reason": "zero_range"}
    last = rows[-1]["close"]
    # Show levels measured down from range high; no direction inferred.
    levels = {str(level): high - span * level
              for level in (0.382, 0.5, 0.618, 0.786)}
    nearest = min(levels, key=lambda k: abs(last - levels[k]))
    return {"available": True, "range_high": high, "range_low": low,
            "levels": levels, "nearest_level": float(nearest),
            "distance_to_nearest": abs(last - levels[nearest]),
            "normalized_distance": abs(last - levels[nearest]) / span,
            "interpretation": "context_only_no_signal"}


def volatility_regime(candles: Iterable[Mapping[str, Any]],
                      short_period: int = 14,
                      long_period: int = 50) -> dict[str, Any]:
    """Classify recent ATR relative to longer ATR; heuristic, not a forecast."""
    rows = _rows(candles)
    if short_period < 2 or long_period <= short_period:
        raise ValueError("Require 2 <= short_period < long_period")
    tr = []
    for i in range(1, len(rows)):
        p, c = rows[i - 1]["close"], rows[i]
        tr.append(max(c["high"] - c["low"], abs(c["high"] - p),
                      abs(c["low"] - p)))
    if len(tr) < long_period:
        return {"available": False, "reason": "insufficient_history"}
    short = sum(tr[-short_period:]) / short_period
    long = sum(tr[-long_period:]) / long_period
    ratio = short / long if long else 0.0
    regime = "expanding" if ratio >= 1.5 else (
        "compressed" if ratio <= 0.7 else "normal")
    return {"available": True, "atr_short": short, "atr_long": long,
            "ratio": ratio, "regime": regime}


def volume_context(candles: Iterable[Mapping[str, Any]],
                   lookback: int = 20) -> dict[str, Any]:
    """Relative volume diagnostic; unavailable if volume is absent."""
    rows = _rows(candles)
    if not isinstance(lookback, int) or lookback < 2:
        raise ValueError("lookback must be an integer >= 2")
    if any("volume" not in row for row in rows[-lookback-1:]):
        return {"available": False, "reason": "volume_missing"}
    baseline = rows[-lookback-1:-1]
    average = sum(r["volume"] for r in baseline) / len(baseline)
    current = rows[-1]["volume"]
    return {"available": True, "current_volume": current,
            "baseline_volume": average,
            "relative_volume": current / average if average else None}


def anchored_vwap_context(candles: Iterable[Mapping[str, Any]],
                          anchor_index: int = 0) -> dict[str, Any]:
    """VWAP from an explicit index using typical price and supplied volume."""
    rows = _rows(candles)
    if not isinstance(anchor_index, int) or not 0 <= anchor_index < len(rows):
        raise ValueError("anchor_index out of range")
    selected = rows[anchor_index:]
    if any("volume" not in row for row in selected):
        return {"available": False, "reason": "volume_missing"}
    total_volume = sum(r["volume"] for r in selected)
    if total_volume <= 0:
        return {"available": False, "reason": "zero_volume"}
    value = sum(((r["high"] + r["low"] + r["close"]) / 3) * r["volume"]
                for r in selected) / total_volume
    return {"available": True, "vwap": value,
            "last_close": rows[-1]["close"],
            "side": "above" if rows[-1]["close"] > value else (
                "below" if rows[-1]["close"] < value else "at")}


def market_regime(candles: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Simple transparent trend/range diagnostic from closed OHLC candles."""
    rows = _rows(candles)
    closes = [r["close"] for r in rows]
    fast = sum(closes[-10:]) / 10
    slow = sum(closes[-30:]) / 30
    atr = _atr(rows)
    slope = (closes[-1] - closes[-11]) / atr if atr else 0.0
    if abs(slope) < 0.25:
        label = "range_or_transition"
    else:
        label = "trending_up" if fast > slow else "trending_down"
    return {"available": True, "regime": label, "fast_mean": fast,
            "slow_mean": slow, "normalized_slope": slope,
            "interpretation": "heuristic_context_only"}


def reversal_exit_check(candles: Iterable[Mapping[str, Any]], side: str,
                        entry: float, stop_loss: float,
                        minimum_opposing_closes: int = 2) -> dict[str, Any]:
    """Research-only early deterioration check; never executes an exit.

    A hard stop remains the primary protection. The check requires consecutive
    closes through the recent short-term extreme and reports a warning only.
    """
    rows = _rows(candles)
    side = side.upper()
    if side not in {"BUY", "SELL"}:
        raise ValueError("side must be BUY or SELL")
    if not math.isfinite(float(entry)) or entry <= 0:
        raise ValueError("entry must be finite and positive")
    if not math.isfinite(float(stop_loss)) or stop_loss <= 0:
        raise ValueError("stop_loss must be finite and positive")
    if side == "BUY" and stop_loss >= entry:
        raise ValueError("BUY stop_loss must be below entry")
    if side == "SELL" and stop_loss <= entry:
        raise ValueError("SELL stop_loss must be above entry")
    if not isinstance(minimum_opposing_closes, int) or minimum_opposing_closes < 1:
        raise ValueError("minimum_opposing_closes must be >= 1")
    if len(rows) < minimum_opposing_closes + 5:
        return {"available": False, "state": "insufficient_history"}
    recent = rows[-(minimum_opposing_closes + 1):-1]
    latest = rows[-1]
    if side == "BUY":
        threshold = min(r["low"] for r in recent)
        opposing = latest["close"] < threshold
        stop_breached = latest["low"] <= stop_loss
    else:
        threshold = max(r["high"] for r in recent)
        opposing = latest["close"] > threshold
        stop_breached = latest["high"] >= stop_loss
    state = "hard_stop_touched" if stop_breached else (
        "deterioration_warning" if opposing else "normal")
    return {"available": True, "state": state,
            "opposing_structure_threshold": threshold,
            "hard_stop_touched": stop_breached,
            "action": "manual_or_separately_validated_exit_logic_required"}
