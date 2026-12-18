"""Research-only walk-forward backtest for the hierarchical MTF engine."""
from __future__ import annotations

from typing import Any, Mapping, Iterable
from bisect import bisect_left
import math

from .multi_timeframe import analyze_hierarchical, DURATIONS_MS
from .engine import validate_candles


def run_hierarchical_backtest(
    data: Mapping[str, Iterable[Mapping[str, Any]]],
    minimum_score: int = 80,
    warmup: int = 35,
    target_r: float = 2.0,
    fee_rate: float = 0.0005,
    slippage_bps_per_side: float = 2.0,
) -> dict[str, Any]:
    """Evaluate each closed M5 bar; enter at next M5 open; one position at a time."""
    if not isinstance(warmup, int) or warmup < 30:
        raise ValueError("warmup must be an integer of at least 30")
    if not math.isfinite(float(target_r)) or target_r <= 0:
        raise ValueError("target_r must be finite and positive")
    if not math.isfinite(float(fee_rate)) or fee_rate < 0 or fee_rate >= 0.1:
        raise ValueError("fee_rate must be finite and in [0, 0.1)")
    if not math.isfinite(float(slippage_bps_per_side)) or slippage_bps_per_side < 0 or slippage_bps_per_side > 1000:
        raise ValueError("slippage_bps_per_side must be finite and in [0, 1000]")
    required = ("H4", "H1", "M15", "M5")
    if any(tf not in data for tf in required):
        raise ValueError("H4, H1, M15 and M5 data are required")
    frames = {tf: [dict(x) for x in data[tf]] for tf in required}
    for tf in required:
        # Validate OHLC and timestamp order/continuity once before the walk-forward loop.
        if len(frames[tf]) < 35:
            raise ValueError(f"{tf} requires at least 35 candles")
        times = [int(x["open_time"]) for x in frames[tf]]
        duration = DURATIONS_MS[tf]
        if any(b <= a for a, b in zip(times, times[1:])):
            raise ValueError(f"{tf} timestamps must be strictly increasing")
        if any(t % duration for t in times) or any(b-a != duration for a,b in zip(times,times[1:])):
            raise ValueError(f"{tf} timestamps must be aligned and contiguous")
        validate_candles(frames[tf])
    m5 = frames["M5"]
    if len(m5) <= warmup:
        raise ValueError("Need more than warmup M5 candles")

    # Start only once every higher timeframe has enough CLOSED candles.
    # Otherwise analyze_hierarchical receives a short early-history slice and
    # raises before it can make a valid decision. This is a data warm-up, not
    # a relaxation of the strategy's signal threshold.
    m5_decisions = [int(row["open_time"]) + DURATIONS_MS["M5"] for row in m5]
    first_valid_index = warmup
    for tf in ("M15", "H1", "H4"):
        closed_times = [int(row["open_time"]) + DURATIONS_MS[tf]
                        for row in frames[tf]]
        if len(closed_times) < 30:
            raise ValueError(f"{tf} requires at least 30 candles")
        first_valid_index = max(
            first_valid_index,
            bisect_left(m5_decisions, closed_times[29]),
        )

    trades: list[dict[str, Any]] = []
    evaluated = 0
    filter_counts = {
        "htf_bias_passed": 0, "entry_alignment_passed": 0,
        "m5_trigger_passed": 0, "weighted_score_passed": 0,
        "all_conditions_passed": 0,
    }
    rejection_counts: dict[str, int] = {}
    i = first_valid_index
    while i < len(m5) - 1:
        decision_ms = int(m5[i]["open_time"]) + DURATIONS_MS["M5"]
        history = {
            tf: ([x for x in frames[tf] if int(x["open_time"]) + DURATIONS_MS[tf] <= decision_ms]
                 if tf != "M5" else m5[:i+1])
            for tf in required
        }
        result = analyze_hierarchical(history, minimum_score=minimum_score)
        evaluated += 1
        diag = result.get("diagnostics", {})
        for key in filter_counts:
            filter_counts[key] += int(bool(diag.get(key, False)))
        for reason in diag.get("rejection_reasons", []):
            rejection_counts[reason] = rejection_counts.get(reason, 0) + 1
        if result["signal"] not in ("PAPER_BUY", "PAPER_SELL"):
            i += 1
            continue

        side = result["direction"]
        entry_i = i + 1
        entry = float(m5[entry_i]["open"])
        stop = float(result["stop_loss"])
        if side == "BUY":
            if entry <= stop:
                i += 1
                continue
            risk = entry - stop
            target = entry + target_r * risk
        else:
            if entry >= stop:
                i += 1
                continue
            risk = stop - entry
            target = entry - target_r * risk
        exit_i, exit_price, reason = len(m5)-1, float(m5[-1]["close"]), "end_of_data"
        for j in range(entry_i, len(m5)):
            candle = m5[j]
            if (side == "BUY" and candle["open"] <= stop) or (side == "SELL" and candle["open"] >= stop):
                exit_i, exit_price, reason = j, float(candle["open"]), "stop_gap"
                break
            stop_hit = candle["low"] <= stop if side == "BUY" else candle["high"] >= stop
            target_hit = candle["high"] >= target if side == "BUY" else candle["low"] <= target
            if stop_hit:
                exit_i, exit_price, reason = j, stop, "stop_loss"
                break
            if target_hit:
                exit_i, exit_price, reason = j, target, "take_profit"
                break
        gross_r = (exit_price-entry)/risk if side == "BUY" else (entry-exit_price)/risk
        total_cost_rate = fee_rate + slippage_bps_per_side / 10000.0
        net_r = gross_r - total_cost_rate*(abs(entry)+abs(exit_price))/risk
        trades.append({
            "side": side, "signal_index": i, "entry_index": entry_i,
            "exit_index": exit_i, "decision_time_ms": decision_ms,
            "entry": entry, "exit": exit_price, "stop_loss": stop,
            "take_profit": target, "net_r": net_r, "exit_reason": reason,
            "score": result["score"],
        })
        i = exit_i + 1

    wins = sum(t["net_r"] > 0 for t in trades)
    losses = sum(t["net_r"] < 0 for t in trades)
    gains = sum(t["net_r"] for t in trades if t["net_r"] > 0)
    loss_sum = -sum(t["net_r"] for t in trades if t["net_r"] < 0)
    equity = peak = max_dd = 0.0
    for trade in trades:
        equity += trade["net_r"]
        peak = max(peak, equity)
        max_dd = max(max_dd, peak-equity)
    return {
        "strategy": "hierarchical_H4_H1_M15_M5",
        "research_only": True,
        "evaluated_decisions": evaluated,
        "filter_diagnostics": {
            "passed_counts": filter_counts,
            "rejection_counts": rejection_counts,
        },
        "trades": trades,
        "summary": {
            "trade_count": len(trades), "wins": wins, "losses": losses,
            "win_rate_pct": 100.0*wins/len(trades) if trades else 0.0,
            "net_r": sum(t["net_r"] for t in trades),
            "profit_factor": gains/loss_sum if loss_sum else ("Infinity" if gains > 0 else None),
            "max_drawdown_r": max_dd, "fee_rate_per_side": fee_rate,
            "slippage_bps_per_side": slippage_bps_per_side,
            "assumptions": [
                "Only closed candles are evaluated; signals enter at next M5 open.",
                "Higher-timeframe bars are included only after their close.",
                "Intrabar stop/target ties resolve stop-first; stop gaps fill at open.",
                "Slippage is a fixed basis-point cost per side; dynamic spread, funding, partial fills and market impact are not modeled.",
            ],
        },
    }
