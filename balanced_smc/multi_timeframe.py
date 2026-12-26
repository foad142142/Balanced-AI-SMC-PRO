"""Hierarchical, time-aligned multi-timeframe decision layer.

Research-only: produces paper signals and never places orders.
All timestamps are candle OPEN times in milliseconds. Input candles must be
closed, chronological OHLC rows with open_time; the caller must not include
forming candles. Higher-timeframe bars are selected only when their close
time is <= the M5 decision time (no look-ahead).
"""
from __future__ import annotations

from typing import Any, Mapping, Iterable
from .engine import analyze, validate_candles

DURATIONS_MS = {"M5": 5 * 60_000, "M15": 15 * 60_000,
                "H1": 60 * 60_000, "H4": 4 * 60 * 60_000}
WEIGHTS = {"H4": 0.30, "H1": 0.25, "M15": 0.25, "M5": 0.20}


def _prepare(rows: Iterable[Mapping[str, Any]], timeframe: str) -> list[dict[str, Any]]:
    if timeframe not in DURATIONS_MS:
        raise ValueError(f"Unsupported timeframe: {timeframe}")
    raw = [dict(row) for row in rows]
    if len(raw) < 30:
        raise ValueError(f"{timeframe} requires at least 30 candles")
    if any("open_time" not in row for row in raw):
        raise ValueError(f"{timeframe} candles must include open_time in milliseconds")
    times = []
    for row in raw:
        try:
            t = int(row["open_time"])
        except (TypeError, ValueError, OverflowError):
            raise ValueError(f"Invalid {timeframe} open_time") from None
        times.append(t)
    duration = DURATIONS_MS[timeframe]
    if any(b <= a for a, b in zip(times, times[1:])):
        raise ValueError(f"{timeframe} open_time must be strictly increasing")
    if any(t % duration != 0 for t in times):
        raise ValueError(f"{timeframe} open_time must align to its UTC candle boundary")
    if any(b - a != duration for a, b in zip(times, times[1:])):
        raise ValueError(f"{timeframe} open_time must be strictly increasing and contiguous with no missing intervals")
    # Keep timestamps alongside normalized OHLC; validate_candles checks bounds.
    normalized = validate_candles(raw)
    return [{**candle, "open_time": t} for candle, t in zip(normalized, times)]


def _closed_asof(rows: list[dict[str, Any]], timeframe: str,
                 decision_time_ms: int) -> list[dict[str, Any]]:
    duration = DURATIONS_MS[timeframe]
    return [row for row in rows if row["open_time"] + duration <= decision_time_ms]


def analyze_hierarchical(data: Mapping[str, Iterable[Mapping[str, Any]]],
                         minimum_score: int = 80) -> dict[str, Any]:
    """Evaluate H4 -> H1 -> M15 -> M5 using only bars closed by M5 close.

    H4 and H1 must agree on bias; M15 and M5 must agree with that bias.
    The weighted evidence score must meet minimum_score and M5's own engine
    signal must pass its threshold. Conflicts/insufficient history => NO_TRADE.
    """
    required = ("H4", "H1", "M15", "M5")
    missing = [tf for tf in required if tf not in data]
    if missing:
        return {"signal": "NO_TRADE", "direction": "NONE", "score": 0,
                "reasons": [f"Missing timeframe data: {', '.join(missing)}"]}
    if not isinstance(minimum_score, int) or not 0 <= minimum_score <= 100:
        raise ValueError("minimum_score must be an integer between 0 and 100")

    prepared = {tf: _prepare(data[tf], tf) for tf in required}
    m5_last = prepared["M5"][-1]
    decision_time = m5_last["open_time"] + DURATIONS_MS["M5"]
    snapshots: dict[str, list[dict[str, Any]]] = {}
    for tf in required:
        snapshots[tf] = (prepared[tf] if tf == "M5"
                         else _closed_asof(prepared[tf], tf, decision_time))
        if len(snapshots[tf]) < 30:
            return {"signal": "NO_TRADE", "direction": "NONE", "score": 0,
                    "decision_time_ms": decision_time,
                    "reasons": [f"Insufficient closed {tf} candles at M5 decision time"]}

    analyses = {tf: analyze(snapshots[tf], tf, minimum_score) for tf in required}
    directions = {tf: analyses[tf].direction for tf in required}
    score = round(sum(WEIGHTS[tf] * analyses[tf].score for tf in required))
    reasons = [
        f"{tf}: {directions[tf]} evidence {analyses[tf].score}/100"
        for tf in required
    ]
    bias = directions["H4"]
    aligned = bias in ("BUY", "SELL") and directions["H1"] == bias
    aligned = aligned and directions["M15"] == bias and directions["M5"] == bias
    if not aligned:
        reasons.append("Timeframe conflict: H4/H1 bias and M15/M5 trigger must align")
    if analyses["M5"].signal not in ("PAPER_BUY", "PAPER_SELL"):
        reasons.append("M5 entry trigger did not independently pass its signal threshold")
    if score < minimum_score:
        reasons.append(f"Weighted evidence below threshold ({score}/{minimum_score})")

    m5_trigger_passed = analyses["M5"].signal in ("PAPER_BUY", "PAPER_SELL")
    htf_bias_passed = bias in ("BUY", "SELL") and directions["H1"] == bias
    entry_alignment_passed = directions["M15"] == bias and directions["M5"] == bias
    score_passed = score >= minimum_score
    accepted = htf_bias_passed and entry_alignment_passed and score_passed and m5_trigger_passed
    trigger = analyses["M5"]
    diagnostics = {
        "htf_bias_passed": htf_bias_passed,
        "entry_alignment_passed": entry_alignment_passed,
        "m5_trigger_passed": m5_trigger_passed,
        "weighted_score_passed": score_passed,
        "all_conditions_passed": accepted,
        "directions": directions,
        "scores": {tf: analyses[tf].score for tf in required},
        "rejection_reasons": [
            name for name, passed in (
                ("htf_bias_conflict", htf_bias_passed),
                ("m15_m5_alignment", entry_alignment_passed),
                ("m5_independent_trigger", m5_trigger_passed),
                ("weighted_score_below_threshold", score_passed),
            ) if not passed
        ],
    }
    return {
        "signal": ("PAPER_BUY" if bias == "BUY" else "PAPER_SELL") if accepted else "NO_TRADE",
        "direction": bias if accepted else "NONE",
        "score": score,
        "decision_time_ms": decision_time,
        "diagnostics": diagnostics,
        "timeframes": {tf: analyses[tf].to_dict() for tf in required},
        "entry": trigger.entry if accepted else None,
        "stop_loss": trigger.stop_loss if accepted else None,
        "take_profit_1": trigger.take_profit_1 if accepted else None,
        "take_profit_2": trigger.take_profit_2 if accepted else None,
        "reasons": reasons,
        "research_only": True,
    }
