"""Deterministic OHLCV SMC/price-action analyzer. No exchange orders or live execution."""
from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Iterable, Mapping, Any
import math


SWEEP_RECENCY_BARS = 5
RANGE_EXPANSION_ATR_MULTIPLE = 1.0  # require a meaningful full-range expansion
OPPOSING_EVIDENCE_VETO_SCORE = 45  # two independent structural signals (BOS + FVG)


def _has_material_opposing_evidence(direction: str, opposing_score: int) -> bool:
    """Return whether contrary evidence is strong enough to veto a directional signal."""
    return direction != "NONE" and opposing_score >= OPPOSING_EVIDENCE_VETO_SCORE


@dataclass
class Analysis:
    direction: str
    score: int
    signal: str
    reasons: list[str]
    entry: float | None
    stop_loss: float | None
    take_profit_1: float | None
    take_profit_2: float | None
    timeframe: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def validate_candles(candles: Iterable[Mapping[str, float]]) -> list[dict[str, float]]:
    """Normalize finite OHLC rows; validate OHLC bounds and optional candle chronology."""
    rows = [dict(c) for c in candles]
    if len(rows) < 30:
        raise ValueError("At least 30 OHLC candles are required")

    has_open_time = ["open_time" in candle for candle in rows]
    if any(has_open_time) and not all(has_open_time):
        raise ValueError("open_time must be present on every candle or none")

    normalized: list[dict[str, float]] = []
    previous_open_time: float | None = None
    for i, candle in enumerate(rows):
        row: dict[str, float] = {}
        for key in ("open", "high", "low", "close"):
            try:
                value = float(candle[key])
            except (KeyError, TypeError, ValueError, OverflowError):
                raise ValueError(f"Invalid {key} in candle {i}") from None
            if not math.isfinite(value):
                raise ValueError(f"Invalid {key} in candle {i}")
            row[key] = value
        if row["high"] < max(row.values()) or row["low"] > min(row.values()):
            raise ValueError(f"Inconsistent OHLC values in candle {i}")

        if all(has_open_time):
            try:
                open_time = float(candle["open_time"])
            except (TypeError, ValueError, OverflowError):
                raise ValueError(f"Invalid open_time in candle {i}") from None
            if not math.isfinite(open_time):
                raise ValueError(f"Invalid open_time in candle {i}")
            if previous_open_time is not None and open_time <= previous_open_time:
                raise ValueError("Candles must be strictly ordered by open_time")
            previous_open_time = open_time

        normalized.append(row)
    return normalized


def _recent_liquidity_sweep(rows: list[dict[str, float]], side: str) -> tuple[int, int] | None:
    """Find the newest sweep, comparing it only with the 20 preceding candles."""
    start = max(20, len(rows) - SWEEP_RECENCY_BARS)
    for i in range(len(rows) - 1, start - 1, -1):
        prior = rows[i - 20:i]
        reference_high = max(c["high"] for c in prior)
        reference_low = min(c["low"] for c in prior)
        candle = rows[i]
        if side == "BUY" and candle["low"] < reference_low and candle["close"] > reference_low:
            return len(rows) - 1 - i, i
        if side == "SELL" and candle["high"] > reference_high and candle["close"] < reference_high:
            return len(rows) - 1 - i, i
    return None


def analyze(candles: Iterable[Mapping[str, float]], timeframe: str = "M15",
            minimum_score: int = 80) -> Analysis:
    """Analyze closed candles. Pass newest candle last; do not pass a forming candle."""
    if not isinstance(minimum_score, int) or not 0 <= minimum_score <= 100:
        raise ValueError("minimum_score must be an integer between 0 and 100")
    rows = validate_candles(candles)
    highs = [x["high"] for x in rows]
    lows = [x["low"] for x in rows]
    closes = [x["close"] for x in rows]
    last = rows[-1]
    tr = [max(rows[i]["high"] - rows[i]["low"],
              abs(rows[i]["high"] - closes[i-1]),
              abs(rows[i]["low"] - closes[i-1])) for i in range(1, len(rows))]
    atr = sum(tr[-14:]) / min(14, len(tr))
    if atr <= 0:
        atr = max(last["high"] - last["low"], 1e-9)

    # Confirmed local pivots: the candidate has two closed candles on either side.
    pivot_highs = [i for i in range(2, len(rows)-2)
                   if highs[i] > max(highs[i-2:i] + highs[i+1:i+3])]
    pivot_lows = [i for i in range(2, len(rows)-2)
                  if lows[i] < min(lows[i-2:i] + lows[i+1:i+3])]
    prior_high = highs[pivot_highs[-1]] if pivot_highs else max(highs[-20:-1])
    prior_low = lows[pivot_lows[-1]] if pivot_lows else min(lows[-20:-1])

    bullish_bos = closes[-1] > prior_high
    bearish_bos = closes[-1] < prior_low
    bullish_fvg = rows[-1]["low"] > rows[-3]["high"]
    bearish_fvg = rows[-1]["high"] < rows[-3]["low"]
    bull_sweep = _recent_liquidity_sweep(rows, "BUY")
    bear_sweep = _recent_liquidity_sweep(rows, "SELL")

    bull = (25 if bullish_bos else 0) + (20 if bullish_fvg else 0) + (25 if bull_sweep else 0)
    bear = (25 if bearish_bos else 0) + (20 if bearish_fvg else 0) + (25 if bear_sweep else 0)
    body = abs(last["close"] - last["open"])
    if last["close"] > last["open"] and body >= 0.5 * atr:
        bull += 15
    if last["close"] < last["open"] and body >= 0.5 * atr:
        bear += 15
    if last["high"] - last["low"] >= RANGE_EXPANSION_ATR_MULTIPLE * atr:
        bull += 15 if last["close"] > last["open"] else 0
        bear += 15 if last["close"] < last["open"] else 0
    bull, bear = min(100, bull), min(100, bear)
    direction, score = ("BUY", bull) if bull > bear else (
        ("SELL", bear) if bear > bull else ("NONE", max(bull, bear)))
    opposing_score = bear if direction == "BUY" else (bull if direction == "SELL" else 0)
    material_conflict = _has_material_opposing_evidence(direction, opposing_score)
    reasons = []
    if bullish_bos: reasons.append("Bullish structure break")
    if bearish_bos: reasons.append("Bearish structure break")
    if bullish_fvg: reasons.append("Bullish three-candle FVG")
    if bearish_fvg: reasons.append("Bearish three-candle FVG")
    if bull_sweep is not None:
        reasons.append(f"Sell-side liquidity sweep / reclaim ({bull_sweep[0]} bars ago)")
    if bear_sweep is not None:
        reasons.append(f"Buy-side liquidity sweep / rejection ({bear_sweep[0]} bars ago)")
    if last["close"] > last["open"] and body >= 0.5 * atr:
        reasons.append("Bullish displacement candle")
    if last["close"] < last["open"] and body >= 0.5 * atr:
        reasons.append("Bearish displacement candle")
    if last["high"] - last["low"] >= RANGE_EXPANSION_ATR_MULTIPLE * atr:
        reasons.append("Range expansion candle")
    if material_conflict:
        reasons.append(
            f"Conflicting opposite-side evidence ({opposing_score}/100; "
            f"veto threshold {OPPOSING_EVIDENCE_VETO_SCORE})"
        )
        return Analysis(direction, score, "NO_TRADE", reasons,
                        None, None, None, None, timeframe)
    if direction == "NONE" or score < minimum_score:
        return Analysis(direction, score, "NO_TRADE",
                        reasons + ["Score below threshold or conflicting evidence"],
                        None, None, None, None, timeframe)
    entry = last["close"]
    if direction == "BUY":
        sl = min(last["low"], entry - atr)
        risk = entry - sl
        return Analysis(direction, score, "PAPER_BUY", reasons, entry, sl,
                        entry + risk, entry + 2*risk, timeframe)
    sl = max(last["high"], entry + atr)
    risk = sl - entry
    return Analysis(direction, score, "PAPER_SELL", reasons, entry, sl,
                    entry - risk, entry - 2*risk, timeframe)


def analyze_multi_timeframe(data: Mapping[str, Iterable[Mapping[str, float]]],
                            minimum_score: int = 80) -> dict[str, dict[str, Any]]:
    """Analyze each supplied timeframe separately; does not fabricate missing data."""
    return {tf: analyze(candles, tf, minimum_score).to_dict()
            for tf, candles in data.items()}
