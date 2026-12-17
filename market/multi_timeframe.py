"""Multi-timeframe SMC confluence across H4, H1, M15 and M5."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

from market.lbank import Candle
from market.smc import Analysis, analyze

TIMEFRAME_WEIGHTS = {"4h": 0.30, "1h": 0.30, "15m": 0.25, "5m": 0.15}
REQUIRED_TIMEFRAMES = tuple(TIMEFRAME_WEIGHTS)


@dataclass(frozen=True)
class MultiTimeframeAnalysis:
    bias: str
    score: int
    signal: str | None
    timeframe_results: Mapping[str, Analysis]
    aligned_timeframes: tuple[str, ...]
    notes: tuple[str, ...]


def analyze_multi_timeframe(
    candles_by_timeframe: Mapping[str, Sequence[Candle]],
    signal_threshold: int = 80,
) -> MultiTimeframeAnalysis:
    """Require directional agreement on all four frames before signaling."""
    if not 0 <= signal_threshold <= 100:
        raise ValueError("signal_threshold must be between 0 and 100")
    missing = [tf for tf in REQUIRED_TIMEFRAMES if tf not in candles_by_timeframe]
    if missing:
        raise ValueError("Missing required timeframes: " + ", ".join(missing))

    results = {
        tf: analyze(candles_by_timeframe[tf], signal_threshold=100)
        for tf in REQUIRED_TIMEFRAMES
    }
    directions = [results[tf].bias for tf in REQUIRED_TIMEFRAMES]
    aligned = directions[0] in ("bullish", "bearish") and all(
        direction == directions[0] for direction in directions
    )
    weighted_score = round(sum(
        results[tf].score * TIMEFRAME_WEIGHTS[tf] for tf in REQUIRED_TIMEFRAMES
    ))
    bias = directions[0] if aligned else "mixed"
    notes = [
        f"{tf}: {results[tf].bias}, {results[tf].score}/100"
        for tf in REQUIRED_TIMEFRAMES
    ]
    if not aligned:
        notes.append("No signal: H4, H1, M15 and M5 are not all aligned")
    elif weighted_score < signal_threshold:
        notes.append("No signal: weighted confluence is below threshold")
    signal = bias.upper() if aligned and weighted_score >= signal_threshold else None
    return MultiTimeframeAnalysis(
        bias=bias,
        score=weighted_score,
        signal=signal,
        timeframe_results=results,
        aligned_timeframes=REQUIRED_TIMEFRAMES if aligned else (),
        notes=tuple(notes),
    )
