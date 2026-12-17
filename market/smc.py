"""Deterministic, testable Smart Money Concepts primitives.

This is rule-based market analysis, not machine-learning or financial advice.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

from market.lbank import Candle


@dataclass(frozen=True)
class Swing:
    index: int
    price: float
    kind: str  # "high" or "low"


@dataclass(frozen=True)
class FairValueGap:
    direction: str  # "bullish" or "bearish"
    lower: float
    upper: float
    formed_at: int


@dataclass(frozen=True)
class StructureBreak:
    direction: str  # "bullish" or "bearish"
    kind: str  # "BOS" or "CHoCH"
    level: float
    candle_index: int


@dataclass(frozen=True)
class FakeBreakout:
    direction: str  # reversal direction after a wick sweep
    level: float
    candle_index: int
    swept_extreme: float


@dataclass(frozen=True)
class Analysis:
    bias: str
    score: int
    signal: str | None
    swings: tuple[Swing, ...]
    breaks: tuple[StructureBreak, ...]
    fvgs: tuple[FairValueGap, ...]
    support: tuple[float, ...]
    resistance: tuple[float, ...]
    notes: tuple[str, ...]
    fake_breakouts: tuple[FakeBreakout, ...] = ()


def _validate(candles: Sequence[Candle]) -> None:
    if len(candles) < 5:
        raise ValueError("At least 5 candles are required")
    previous = -1
    for c in candles:
        if c.timestamp_ms <= previous:
            raise ValueError("Candles must be sorted by strictly increasing timestamp")
        previous = c.timestamp_ms
        if not (c.low <= min(c.open, c.close) <= max(c.open, c.close) <= c.high):
            raise ValueError("Invalid OHLC candle range")


def find_swings(candles: Sequence[Candle], left: int = 2, right: int = 2) -> list[Swing]:
    _validate(candles)
    if left < 1 or right < 1:
        raise ValueError("left and right must be >= 1")
    found: list[Swing] = []
    for i in range(left, len(candles) - right):
        window = candles[i-left:i+right+1]
        highs = [x.high for x in window]
        lows = [x.low for x in window]
        # Strict extrema avoid marking flat plateaus as multiple pivots.
        if candles[i].high == max(highs) and highs.count(candles[i].high) == 1:
            found.append(Swing(i, candles[i].high, "high"))
        if candles[i].low == min(lows) and lows.count(candles[i].low) == 1:
            found.append(Swing(i, candles[i].low, "low"))
    return sorted(found, key=lambda x: (x.index, x.kind))


def find_fvgs(candles: Sequence[Candle]) -> list[FairValueGap]:
    _validate(candles)
    gaps: list[FairValueGap] = []
    for i in range(2, len(candles)):
        first, third = candles[i-2], candles[i]
        if third.low > first.high:
            gaps.append(FairValueGap("bullish", first.high, third.low, i))
        elif third.high < first.low:
            gaps.append(FairValueGap("bearish", third.high, first.low, i))
    return gaps


def detect_structure_breaks(candles: Sequence[Candle], swings: Sequence[Swing]) -> list[StructureBreak]:
    _validate(candles)
    highs = [s for s in swings if s.kind == "high" and s.index < len(candles)-1]
    lows = [s for s in swings if s.kind == "low" and s.index < len(candles)-1]
    if not highs or not lows:
        return []
    last_high, last_low = highs[-1], lows[-1]
    # Classify a reversal break as CHoCH; continuation as BOS.
    prior_direction: str | None = None
    for a, b in zip(candles[:-1], candles[1:]):
        if b.close > a.high:
            prior_direction = "bullish"
        elif b.close < a.low:
            prior_direction = "bearish"
    latest = candles[-1]
    result = []
    if latest.close > last_high.price and candles[-2].close <= last_high.price:
        direction = "bullish"
        kind = "CHoCH" if prior_direction == "bearish" else "BOS"
        result.append(StructureBreak(direction, kind, last_high.price, len(candles)-1))
    if latest.close < last_low.price and candles[-2].close >= last_low.price:
        direction = "bearish"
        kind = "CHoCH" if prior_direction == "bullish" else "BOS"
        result.append(StructureBreak(direction, kind, last_low.price, len(candles)-1))
    return result


def detect_fake_breakouts(
    candles: Sequence[Candle], swings: Sequence[Swing],
    min_penetration_pct: float = 0.0005,
) -> list[FakeBreakout]:
    """Find wick sweeps that close back inside the latest confirmed swing level.

    Direction is the potential reversal direction. This is a rejection warning,
    not a confirmed reversal or standalone trading signal.
    """
    _validate(candles)
    if min_penetration_pct < 0:
        raise ValueError("min_penetration_pct must be non-negative")
    latest, previous = candles[-1], candles[-2]
    found: list[FakeBreakout] = []
    highs = [x for x in swings if x.kind == "high" and x.index < len(candles)-1]
    lows = [x for x in swings if x.kind == "low" and x.index < len(candles)-1]
    if highs:
        level = highs[-1].price
        penetration = (latest.high - level) / max(abs(level), 1e-12)
        if (latest.high > level and latest.close < level and previous.close <= level
                and penetration >= min_penetration_pct):
            found.append(FakeBreakout("bearish", level, len(candles)-1, latest.high))
    if lows:
        level = lows[-1].price
        penetration = (level - latest.low) / max(abs(level), 1e-12)
        if (latest.low < level and latest.close > level and previous.close >= level
                and penetration >= min_penetration_pct):
            found.append(FakeBreakout("bullish", level, len(candles)-1, latest.low))
    return found


def cluster_levels(
    candles: Sequence[Candle], swings: Sequence[Swing], tolerance_pct: float = 0.003
) -> tuple[list[float], list[float]]:
    _validate(candles)
    if tolerance_pct < 0:
        raise ValueError("tolerance_pct must be non-negative")
    price = candles[-1].close
    lows = sorted(s.price for s in swings if s.kind == "low" and s.price <= price)
    highs = sorted(s.price for s in swings if s.kind == "high" and s.price >= price)

    def cluster(values: Iterable[float]) -> list[float]:
        groups: list[list[float]] = []
        for value in values:
            if groups and abs(value - sum(groups[-1])/len(groups[-1])) / max(value, 1e-12) <= tolerance_pct:
                groups[-1].append(value)
            else:
                groups.append([value])
        return [round(sum(g)/len(g), 8) for g in groups]

    return cluster(lows), cluster(highs)


def analyze(candles: Sequence[Candle], signal_threshold: int = 80) -> Analysis:
    _validate(candles)
    if not 0 <= signal_threshold <= 100:
        raise ValueError("signal_threshold must be between 0 and 100")
    swings = find_swings(candles)
    breaks = detect_structure_breaks(candles, swings)
    fake_breakouts = detect_fake_breakouts(candles, swings)
    fvgs = find_fvgs(candles)
    support, resistance = cluster_levels(candles, swings)
    latest_break = breaks[-1] if breaks else None
    bias = latest_break.direction if latest_break else "neutral"
    score = 0
    notes: list[str] = []
    if latest_break:
        score += 45
        notes.append(f"{latest_break.kind} {latest_break.direction} break")
    opposing_fake = next((x for x in reversed(fake_breakouts) if x.direction != bias), None)
    if opposing_fake and bias != "neutral":
        score = max(0, score - 20)
        notes.append(f"Opposing {opposing_fake.direction} fake-breakout warning (-20)")
    for fake in fake_breakouts:
        notes.append(f"{fake.direction} fake breakout near {fake.level:g}; rejection only")
    aligned_gap = next((g for g in reversed(fvgs) if g.direction == bias), None)
    if aligned_gap and bias != "neutral":
        score += 25
        notes.append("Aligned fair value gap")
    if bias == "bullish" and support:
        score += 15
        notes.append("Swing support below price")
    elif bias == "bearish" and resistance:
        score += 15
        notes.append("Swing resistance above price")
    # A small candle-body confirmation; never enough on its own to create a signal.
    last = candles[-1]
    body = abs(last.close - last.open)
    spread = max(last.high - last.low, 1e-12)
    if (bias == "bullish" and last.close > last.open and body / spread >= 0.5) or (
        bias == "bearish" and last.close < last.open and body / spread >= 0.5
    ):
        score += 15
        notes.append("Directional candle confirmation")
    score = min(score, 100)
    signal = bias.upper() if bias != "neutral" and score >= signal_threshold else None
    if signal is None:
        notes.append("No signal: confluence below threshold or no confirmed structure break")
    return Analysis(
        bias=bias, score=score, signal=signal, swings=tuple(swings),
        breaks=tuple(breaks), fvgs=tuple(fvgs), support=tuple(support),
        resistance=tuple(resistance), notes=tuple(notes),
        fake_breakouts=tuple(fake_breakouts),
    )
