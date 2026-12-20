"""Execution-cost sensitivity and chronological walk-forward validation.

Walk-forward folds are fixed chronological holdouts. This module does not tune
parameters on the holdout and does not claim statistical independence.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence
import math

from .backtest import run_backtest


def apply_execution_costs(
    report: dict[str, Any],
    candles: Sequence[Mapping[str, float]],
    *,
    spread_bps: float = 2.0,
    slippage_bps: float = 2.0,
    funding_bps_per_8h: float = 0.0,
    fee_rate_per_side: float = 0.0005,
    funding_events: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Apply additional adverse round-trip costs to the existing net-R trades.

    Spread and slippage are modeled per side. Funding is charged by elapsed
    candle time, assuming 8h funding intervals; set it to zero for spot.
    """
    for name, value in (("spread_bps", spread_bps),
                        ("slippage_bps", slippage_bps),
                        ("fee_rate_per_side", fee_rate_per_side)):
        if not math.isfinite(float(value)) or value < 0:
            raise ValueError(f"{name} must be finite and non-negative")
    if not math.isfinite(float(funding_bps_per_8h)):
        raise ValueError("funding_bps_per_8h must be finite; negative rates are valid funding credits")
    trades = report.get("trades", [])
    for trade in trades:
        entry, exit_price = float(trade["entry"]), float(trade["exit"])
        stop = float(trade["stop_loss"])
        risk = abs(entry - stop)
        if risk <= 0:
            raise ValueError("Trade risk must be positive to calculate execution costs")
        # Backtest outcome_r already includes exchange fees; add spread/slippage
        # and (where applicable) funding as adverse costs in R units.
        spread_r = (entry + exit_price) * (spread_bps / 10000.0) / risk
        slippage_r = (entry + exit_price) * (slippage_bps / 10000.0) / risk
        elapsed_ms = 0
        if "open_time" in candles[trade["entry_time_index"]] and "open_time" in candles[trade["exit_time_index"]]:
            elapsed_ms = max(0, int(candles[trade["exit_time_index"]]["open_time"]) -
                             int(candles[trade["entry_time_index"]]["open_time"]))
        funding_sign = 1.0 if trade.get("side", "BUY") == "BUY" else -1.0
        if funding_events is not None:
            entry_time = int(candles[trade["entry_time_index"]]["open_time"])
            exit_time = int(candles[trade["exit_time_index"]]["open_time"])
            event_rates = [float(event["funding_rate"]) for event in funding_events
                           if entry_time < int(event["funding_time_ms"]) <= exit_time]
            if any(not math.isfinite(rate) for rate in event_rates):
                raise ValueError("Funding event rates must be finite")
            # LBank capitalRate is a decimal rate (e.g. 0.0001 = 1 bp).
            funding_r = funding_sign * entry * sum(event_rates) / risk
        else:
            funding_intervals = elapsed_ms / (8 * 60 * 60 * 1000)
            funding_r = (funding_sign * entry * (funding_bps_per_8h / 10000.0)
                         * funding_intervals / risk)
        trade["pre_execution_cost_r"] = trade["outcome_r"]
        trade["spread_cost_r"] = spread_r
        trade["slippage_cost_r"] = slippage_r
        trade["funding_cost_r"] = funding_r
        trade["outcome_r"] -= spread_r + slippage_r + funding_r

    outcomes = [float(t["outcome_r"]) for t in trades]
    wins = sum(x > 0 for x in outcomes)
    losses = sum(x < 0 for x in outcomes)
    gross_profit = sum(x for x in outcomes if x > 0)
    gross_loss = -sum(x for x in outcomes if x < 0)
    equity = peak = drawdown = 0.0
    for value in outcomes:
        equity += value
        peak = max(peak, equity)
        drawdown = max(drawdown, peak - equity)
    summary = report.setdefault("summary", {})
    summary.update({
        "trade_count": len(outcomes), "wins": wins, "losses": losses,
        "win_rate_pct": 100.0 * wins / len(outcomes) if outcomes else 0.0,
        "net_r": sum(outcomes),
        "profit_factor": gross_profit / gross_loss if gross_loss else (None if not gross_profit else None),
        "profit_factor_status": "finite" if gross_loss else ("no_losses" if gross_profit else "no_trades_or_no_profit"),
        "max_drawdown_r": drawdown,
        "execution_cost_model": {
            "fee_rate_per_side": fee_rate_per_side,
            "spread_bps_per_side": spread_bps,
            "slippage_bps_per_side": slippage_bps,
            "funding_bps_per_8h": funding_bps_per_8h,
            "funding_source": "timestamped_historical_events" if funding_events is not None else "constant_rate_scenario",
            "funding_event_count": len(funding_events) if funding_events is not None else None,
        },
        "assumptions": list(summary.get("assumptions", [])) + [
            "Additional spread and slippage are modeled adversely on entry and exit.",
            "Funding is a simplified elapsed-time charge; set to zero for spot.",
            "No order-book depth, partial fills or market impact model is available."
        ],
    })
    return report


def run_walk_forward(
    candles: Sequence[Mapping[str, float]],
    *,
    timeframe: str,
    folds: int = 3,
    warmup: int = 35,
    minimum_score: int = 80,
    target_r: float = 2.0,
    fee_rate: float = 0.0005,
    spread_bps: float = 2.0,
    slippage_bps: float = 2.0,
    funding_bps_per_8h: float = 0.0,
    funding_events: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Evaluate fixed rules on consecutive future-only test windows.

    Each fold receives only its preceding warmup candles plus its own test
    window. There is no parameter optimization or reuse of future candles.
    """
    if not isinstance(folds, int) or not 2 <= folds <= 10:
        raise ValueError("folds must be an integer from 2 to 10")
    if len(candles) <= warmup + folds * 10:
        raise ValueError("Not enough candles for requested walk-forward folds")
    usable = len(candles) - warmup
    fold_size = usable // folds
    results = []
    for fold in range(folds):
        test_start = warmup + fold * fold_size
        test_end = (warmup + (fold + 1) * fold_size) if fold < folds - 1 else len(candles)
        window_start = test_start - warmup
        window = list(candles[window_start:test_end])
        report = run_backtest(window, timeframe=timeframe, minimum_score=minimum_score,
                              warmup=warmup, target_r=target_r, fee_rate=fee_rate)
        # Events use absolute UTC timestamps, so the same event list can be
        # filtered against each fold's absolute entry/exit candle timestamps.
        apply_execution_costs(report, window, spread_bps=spread_bps,
                              slippage_bps=slippage_bps,
                              funding_bps_per_8h=funding_bps_per_8h,
                              fee_rate_per_side=fee_rate,
                              funding_events=funding_events)
        results.append({
            "fold": fold + 1,
            "test_start_index": test_start,
            "test_end_index_exclusive": test_end,
            "test_candles": test_end - test_start,
            "summary": report["summary"],
        })
    total_trades = sum(x["summary"]["trade_count"] for x in results)
    net_r = sum(x["summary"]["net_r"] for x in results)
    return {
        "method": "expanding_history_fixed_rules_sequential_holdouts",
        "fold_count": folds,
        "warmup_candles_per_fold": warmup,
        "parameter_tuning": False,
        "total_test_trades": total_trades,
        "total_test_net_r": net_r,
        "folds": results,
        "interpretation": "Research-only chronological holdout results; folds may share market regimes and are not independent statistical samples.",
    }
