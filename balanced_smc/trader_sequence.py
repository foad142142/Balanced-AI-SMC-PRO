"""Sequence-based SMC setup validator.

Research-only. Consumes CLOSED candles, never places orders, and fails closed
when timeframe alignment or required evidence is missing.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any, Mapping, Sequence
import math


@dataclass(frozen=True)
class Swing:
    index: int
    price: float
    kind: str  # HIGH or LOW


def _validate(rows: Sequence[Mapping[str, Any]], minimum: int = 40) -> list[dict[str, float]]:
    if len(rows) < minimum:
        raise ValueError(f"At least {minimum} closed candles are required")
    out: list[dict[str, float]] = []
    timed = ["open_time" in r for r in rows]
    if any(timed) and not all(timed):
        raise ValueError("open_time must be present on every candle or none")
    previous = -math.inf
    for i, r in enumerate(rows):
        item: dict[str, float] = {}
        for key in ("open", "high", "low", "close"):
            try:
                v = float(r[key])
            except (KeyError, TypeError, ValueError, OverflowError):
                raise ValueError(f"Invalid {key} at candle {i}") from None
            if not math.isfinite(v):
                raise ValueError(f"Non-finite {key} at candle {i}")
            item[key] = v
        if item["high"] < max(item.values()) or item["low"] > min(item.values()):
            raise ValueError(f"Invalid OHLC bounds at candle {i}")
        if all(timed):
            try:
                ts = float(r["open_time"])
            except (TypeError, ValueError, OverflowError):
                raise ValueError(f"Invalid open_time at candle {i}") from None
            if not math.isfinite(ts) or ts <= previous:
                raise ValueError("open_time must be finite and strictly increasing")
            previous = ts
            item["open_time"] = ts
        out.append(item)
    return out


def _atr(rows: list[dict[str, float]], period: int = 14) -> float:
    tr = []
    for i in range(1, len(rows)):
        c, p = rows[i], rows[i - 1]
        tr.append(max(c["high"] - c["low"],
                      abs(c["high"] - p["close"]),
                      abs(c["low"] - p["close"])))
    value = sum(tr[-period:]) / min(period, len(tr))
    if not math.isfinite(value) or value <= 0:
        raise ValueError("ATR is not usable")
    return value


def _swings(rows: list[dict[str, float]], left: int = 2, right: int = 2) -> list[Swing]:
    found: list[Swing] = []
    for i in range(left, len(rows) - right):
        hi = rows[i]["high"]
        lo = rows[i]["low"]
        if hi > max(rows[j]["high"] for j in range(i-left, i)) and hi >= max(rows[j]["high"] for j in range(i+1, i+right+1)):
            found.append(Swing(i, hi, "HIGH"))
        if lo < min(rows[j]["low"] for j in range(i-left, i)) and lo <= min(rows[j]["low"] for j in range(i+1, i+right+1)):
            found.append(Swing(i, lo, "LOW"))
    return sorted(found, key=lambda s: s.index)


def _bias(rows: list[dict[str, float]]) -> tuple[str, list[str], list[Swing]]:
    swings = _swings(rows)
    highs = [s for s in swings if s.kind == "HIGH"]
    lows = [s for s in swings if s.kind == "LOW"]
    evidence: list[str] = []
    if len(highs) < 2 or len(lows) < 2:
        return "NEUTRAL", ["Insufficient confirmed swing sequence"], swings
    hh = highs[-1].price > highs[-2].price
    hl = lows[-1].price > lows[-2].price
    lh = highs[-1].price < highs[-2].price
    ll = lows[-1].price < lows[-2].price
    if hh and hl:
        evidence += ["Higher high", "Higher low"]
        return "BULLISH", evidence, swings
    if lh and ll:
        evidence += ["Lower high", "Lower low"]
        return "BEARISH", evidence, swings
    return "RANGE", ["Swing sequence is mixed; no directional trend"], swings


def _latest_before(swings: list[Swing], kind: str, before: int) -> Swing | None:
    matches = [s for s in swings if s.kind == kind and s.index < before]
    return matches[-1] if matches else None


def _m15_setup(rows: list[dict[str, float]], direction: str) -> dict[str, Any] | None:
    swings = _swings(rows)
    atr = _atr(rows)
    # Search recent closed candles; a sweep must precede a later displacement/MSS.
    start = max(25, len(rows) - 12)
    for sweep_i in range(start, len(rows) - 2):
        candle = rows[sweep_i]
        if direction == "BUY":
            pool = _latest_before(swings, "LOW", sweep_i)
            if pool is None or candle["low"] >= pool.price or candle["close"] <= pool.price:
                continue
            sweep_extreme = candle["low"]
            for confirm_i in range(sweep_i + 1, len(rows)):
                confirm = rows[confirm_i]
                internal = _latest_before(swings, "HIGH", confirm_i)
                if internal is None or internal.index <= sweep_i or confirm["close"] <= internal.price:
                    continue
                body = abs(confirm["close"] - confirm["open"])
                if confirm["close"] <= confirm["open"] or body < 0.8 * atr:
                    continue
                # Three-candle bullish imbalance, formed no earlier than the sweep.
                fvg_i = next((j for j in range(max(sweep_i + 1, 2), confirm_i + 1)
                              if rows[j]["low"] > rows[j-2]["high"]), None)
                if fvg_i is None:
                    continue
                return {"direction": direction, "sweep_index": sweep_i,
                        "confirm_index": confirm_i, "sweep_level": pool.price,
                        "invalidation": sweep_extreme, "fvg": [rows[fvg_i-2]["high"], rows[fvg_i]["low"]],
                        "confirmation_close": confirm["close"], "atr": atr,
                        "evidence": ["Sell-side liquidity swept and reclaimed",
                                     "Subsequent bullish displacement",
                                     "Close broke a confirmed internal swing high",
                                     "Bullish FVG formed after the sweep"]}
        else:
            pool = _latest_before(swings, "HIGH", sweep_i)
            if pool is None or candle["high"] <= pool.price or candle["close"] >= pool.price:
                continue
            sweep_extreme = candle["high"]
            for confirm_i in range(sweep_i + 1, len(rows)):
                confirm = rows[confirm_i]
                internal = _latest_before(swings, "LOW", confirm_i)
                if internal is None or internal.index <= sweep_i or confirm["close"] >= internal.price:
                    continue
                body = abs(confirm["close"] - confirm["open"])
                if confirm["close"] >= confirm["open"] or body < 0.8 * atr:
                    continue
                fvg_i = next((j for j in range(max(sweep_i + 1, 2), confirm_i + 1)
                              if rows[j]["high"] < rows[j-2]["low"]), None)
                if fvg_i is None:
                    continue
                return {"direction": direction, "sweep_index": sweep_i,
                        "confirm_index": confirm_i, "sweep_level": pool.price,
                        "invalidation": sweep_extreme, "fvg": [rows[fvg_i]["high"], rows[fvg_i-2]["low"]],
                        "confirmation_close": confirm["close"], "atr": atr,
                        "evidence": ["Buy-side liquidity swept and rejected",
                                     "Subsequent bearish displacement",
                                     "Close broke a confirmed internal swing low",
                                     "Bearish FVG formed after the sweep"]}
    return None


def _m5_trigger(rows: list[dict[str, float]], direction: str,
                after_time: float | None) -> dict[str, Any] | None:
    if after_time is not None and "open_time" not in rows[-1]:
        return None
    if after_time is not None and rows[-1]["open_time"] <= after_time:
        return None
    swings = _swings(rows)
    last = rows[-1]
    if after_time is not None:
        swings = [s for s in swings
                  if rows[s.index].get("open_time", -math.inf) > after_time]
    if direction == "BUY":
        level = _latest_before(swings, "HIGH", len(rows)-1)
        if level and last["close"] > level.price and last["close"] > last["open"]:
            return {"level": level.price, "close": last["close"],
                    "evidence": "M5 closed above a swing formed after M15 confirmation"}
    else:
        level = _latest_before(swings, "LOW", len(rows)-1)
        if level and last["close"] < level.price and last["close"] < last["open"]:
            return {"level": level.price, "close": last["close"],
                    "evidence": "M5 closed below a swing formed after M15 confirmation"}
    return None


def analyze_trader_sequence(data: Mapping[str, Sequence[Mapping[str, Any]]]) -> dict[str, Any]:
    """Require H4+H1 agreement, sequential M15 sweep/MSS/FVG and later M5 trigger.

    Required keys: H4, H1, M15, M5. All inputs must be CLOSED candles,
    oldest first. If timestamps are supplied they must be present on all bars
    in each timeframe; M5 trigger must be later than M15 confirmation.
    """
    required = ("H4", "H1", "M15", "M5")
    missing = [tf for tf in required if tf not in data]
    if missing:
        return {"status": "REJECTED", "reason": "Missing timeframes: " + ", ".join(missing)}
    try:
        frames = {tf: _validate(data[tf]) for tf in required}
    except (ValueError, TypeError) as exc:
        return {"status": "REJECTED", "reason": str(exc)}
    biases = {}
    narratives = {}
    swings_by_tf = {}
    for tf in ("H4", "H1"):
        biases[tf], narratives[tf], swings_by_tf[tf] = _bias(frames[tf])
    if biases["H4"] not in ("BULLISH", "BEARISH") or biases["H4"] != biases["H1"]:
        return {"status": "NO_TRADE", "reason": "H4/H1 directional structure is not aligned",
                "bias": biases, "context": narratives}
    direction = "BUY" if biases["H4"] == "BULLISH" else "SELL"
    m15 = frames["M15"]
    setup = _m15_setup(m15, direction)
    if setup is None:
        return {"status": "NO_TRADE", "reason": "No complete M15 sweep -> displacement/MSS -> FVG sequence",
                "bias": biases, "context": narratives}
    # Premium/discount filter using the latest confirmed M15 swing dealing range.
    m15_swings = _swings(m15)
    highs = [s.price for s in m15_swings if s.kind == "HIGH"]
    lows = [s.price for s in m15_swings if s.kind == "LOW"]
    if not highs or not lows or max(highs) <= min(lows):
        return {"status": "NO_TRADE", "reason": "No valid M15 dealing range"}
    midpoint = (max(highs) + min(lows)) / 2
    if direction == "BUY" and setup["confirmation_close"] >= midpoint:
        return {"status": "NO_TRADE", "reason": "Bullish setup is not in discount",
                "bias": biases, "setup": setup, "dealing_range_mid": midpoint}
    if direction == "SELL" and setup["confirmation_close"] <= midpoint:
        return {"status": "NO_TRADE", "reason": "Bearish setup is not in premium",
                "bias": biases, "setup": setup, "dealing_range_mid": midpoint}
    after_time = m15[setup["confirm_index"]].get("open_time")
    m5 = frames["M5"]
    if after_time is not None and "open_time" not in m5[-1]:
        return {"status": "NO_TRADE", "reason": "M5 timestamps required to prove trigger follows M15 confirmation"}
    trigger = _m5_trigger(m5, direction, after_time)
    if trigger is None:
        return {"status": "NO_TRADE", "reason": "No later closed M5 structure trigger",
                "bias": biases, "setup": setup, "dealing_range_mid": midpoint}
    entry = trigger["close"]
    stop = setup["invalidation"]
    risk = entry - stop if direction == "BUY" else stop - entry
    if risk <= 0 or not math.isfinite(risk):
        return {"status": "REJECTED", "reason": "Structural invalidation does not define positive risk"}
    # A conservative structural target proxy; a full external-liquidity map is still required.
    target_pool = max(highs) if direction == "BUY" else min(lows)
    reward = target_pool - entry if direction == "BUY" else entry - target_pool
    if reward <= 0:
        return {"status": "NO_TRADE", "reason": "No opposing liquidity target beyond entry"}
    rr = reward / risk
    if rr < 1.5:
        return {"status": "NO_TRADE", "reason": "Net structural reward/risk proxy below 1.5",
                "rr_proxy": round(rr, 3)}
    return {"status": "CANDIDATE_PAPER_SIGNAL", "direction": direction,
            "entry_reference": entry, "structural_stop": stop,
            "opposing_liquidity_target_proxy": target_pool,
            "rr_proxy": round(rr, 3), "bias": biases,
            "context": narratives, "setup": setup, "trigger": trigger,
            "limitations": ["No fees/slippage model in this detector",
                            "Target is a swing-range proxy, not a mapped session/PDH/PDL liquidity pool",
                            "Research candidate only; not evidence of profitability"]}


def to_jsonable(result: Mapping[str, Any]) -> dict[str, Any]:
    """Return a plain JSON-compatible copy for API/UI transport."""
    return dict(result)
