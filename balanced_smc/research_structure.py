"""Research-only, no-lookahead market-structure diagnostics.

All pivots are emitted only after the configured right-side confirmation bars
have closed. These diagnostics do not create orders or alter the production
signal engine.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping
import math

from .engine import validate_candles


def _validated(candles: Iterable[Mapping[str, Any]]) -> list[dict[str, float]]:
    raw = list(candles)
    rows = validate_candles(raw)
    for i, (src, row) in enumerate(zip(raw, rows)):
        if "volume" in src and src["volume"] is not None:
            try:
                volume = float(src["volume"])
            except (TypeError, ValueError, OverflowError):
                raise ValueError(f"Invalid volume in candle {i}") from None
            if not math.isfinite(volume) or volume < 0:
                raise ValueError(f"Invalid volume in candle {i}")
            row["volume"] = volume
    return rows


def confirmed_swings(candles: Iterable[Mapping[str, Any]],
                     left_bars: int = 2,
                     right_bars: int = 2) -> dict[str, Any]:
    """Return confirmed pivots; a pivot is unavailable until right bars close."""
    rows = _validated(candles)
    if (not isinstance(left_bars, int) or not isinstance(right_bars, int)
            or left_bars < 1 or right_bars < 1):
        raise ValueError("left_bars and right_bars must be positive integers")
    highs, lows = [], []
    last_candidate = len(rows) - right_bars - 1
    for i in range(left_bars, last_candidate + 1):
        before = rows[i-left_bars:i]
        after = rows[i+1:i+right_bars+1]
        if len(after) != right_bars:
            continue
        if rows[i]["high"] > max([r["high"] for r in before + after]):
            highs.append({"index": i, "price": rows[i]["high"],
                          "confirmed_at": i + right_bars})
        if rows[i]["low"] < min([r["low"] for r in before + after]):
            lows.append({"index": i, "price": rows[i]["low"],
                         "confirmed_at": i + right_bars})
    return {"available": bool(highs or lows), "swing_highs": highs,
            "swing_lows": lows, "right_bars": right_bars,
            "lookahead_safe": True}


def liquidity_pools(candles: Iterable[Mapping[str, Any]],
                    tolerance: float,
                    minimum_touches: int = 2,
                    left_bars: int = 2,
                    right_bars: int = 2) -> dict[str, Any]:
    """Cluster confirmed swing levels into equal-high/equal-low liquidity pools."""
    rows = _validated(candles)
    if not math.isfinite(float(tolerance)) or tolerance <= 0:
        raise ValueError("tolerance must be finite and positive")
    if not isinstance(minimum_touches, int) or minimum_touches < 2:
        raise ValueError("minimum_touches must be >= 2")
    swings = confirmed_swings(rows, left_bars, right_bars)
    def cluster(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        groups: list[list[dict[str, Any]]] = []
        for item in items:
            match = next((g for g in groups
                          if abs(item["price"] - sum(x["price"] for x in g)/len(g))
                          <= tolerance), None)
            if match is None:
                groups.append([item])
            else:
                match.append(item)
        return [{"level": sum(x["price"] for x in group)/len(group),
                 "touches": len(group),
                 "pivot_indices": [x["index"] for x in group]}
                for group in groups if len(group) >= minimum_touches]
    return {"available": True,
            "equal_high_pools": cluster(swings["swing_highs"]),
            "equal_low_pools": cluster(swings["swing_lows"]),
            "tolerance": float(tolerance),
            "interpretation": "candidate_liquidity_not_confirmed_orders"}


def structure_state(candles: Iterable[Mapping[str, Any]],
                    left_bars: int = 2,
                    right_bars: int = 2) -> dict[str, Any]:
    """Classify latest close against the latest confirmed swing levels."""
    rows = _validated(candles)
    swings = confirmed_swings(rows, left_bars, right_bars)
    highs, lows = swings["swing_highs"], swings["swing_lows"]
    if not highs or not lows:
        return {"available": False, "reason": "confirmed_swings_missing"}
    last_high, last_low = highs[-1], lows[-1]
    close = rows[-1]["close"]
    broke_up = close > last_high["price"]
    broke_down = close < last_low["price"]
    prior_bias = "bullish" if last_high["index"] > last_low["index"] else "bearish"
    event = "BOS_UP" if broke_up else ("BOS_DOWN" if broke_down else "NONE")
    if event == "BOS_UP" and prior_bias == "bearish":
        event = "CHOCH_UP"
    elif event == "BOS_DOWN" and prior_bias == "bullish":
        event = "CHOCH_DOWN"
    return {"available": True, "event": event, "prior_bias_heuristic": prior_bias,
            "last_confirmed_swing_high": last_high,
            "last_confirmed_swing_low": last_low,
            "close": close, "lookahead_safe": True}


def fair_value_gaps(candles: Iterable[Mapping[str, Any]],
                    minimum_gap: float = 0.0) -> dict[str, Any]:
    """Detect three-candle imbalances on the latest fully closed candle only."""
    rows = _validated(candles)
    if not math.isfinite(float(minimum_gap)) or minimum_gap < 0:
        raise ValueError("minimum_gap must be finite and non-negative")
    first, third = rows[-3], rows[-1]
    bullish_gap = third["low"] - first["high"]
    bearish_gap = first["low"] - third["high"]
    zones = []
    if bullish_gap > minimum_gap:
        zones.append({"side": "bullish", "lower": first["high"],
                      "upper": third["low"], "size": bullish_gap,
                      "formed_at": len(rows)-1})
    if bearish_gap > minimum_gap:
        zones.append({"side": "bearish", "lower": third["high"],
                      "upper": first["low"], "size": bearish_gap,
                      "formed_at": len(rows)-1})
    return {"available": True, "zones": zones,
            "interpretation": "three_candle_imbalance_not_standalone_signal"}


def order_block_candidate(candles: Iterable[Mapping[str, Any]],
                          direction: str,
                          search_bars: int = 10) -> dict[str, Any]:
    """Find last opposite candle before a confirmed close through a swing.

    This is a reproducible candidate definition, not an institutional order-flow
    observation. It uses only closed candles and never labels hidden orders.
    """
    rows = _validated(candles)
    direction = direction.upper()
    if direction not in {"BULLISH", "BEARISH"}:
        raise ValueError("direction must be BULLISH or BEARISH")
    if not isinstance(search_bars, int) or search_bars < 1:
        raise ValueError("search_bars must be >= 1")
    state = structure_state(rows)
    expected = "BOS_UP" if direction == "BULLISH" else "BOS_DOWN"
    change = "CHOCH_UP" if direction == "BULLISH" else "CHOCH_DOWN"
    if not state["available"] or state["event"] not in {expected, change}:
        return {"available": False, "reason": "no_confirmed_structure_break"}
    end = len(rows) - 1
    start = max(0, end - search_bars)
    for i in range(end-1, start-1, -1):
        candle = rows[i]
        opposite = (candle["close"] < candle["open"] if direction == "BULLISH"
                    else candle["close"] > candle["open"])
        if opposite:
            return {"available": True, "side": direction.lower(),
                    "lower": candle["low"], "upper": candle["high"],
                    "source_index": i, "break_event": state["event"],
                    "interpretation": "price_defined_candidate_not_verified_institutional_order"}
    return {"available": False, "reason": "opposite_candle_not_found"}
