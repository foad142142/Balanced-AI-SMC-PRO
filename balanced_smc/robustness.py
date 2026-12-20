"""Walk-forward and execution-cost robustness diagnostics for research backtests."""
from __future__ import annotations

from typing import Any, Iterable, Mapping
import math


def summarize_trades(trades: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    rows = list(trades)
    wins = [float(t["net_r"]) for t in rows if float(t["net_r"]) > 0]
    losses = [float(t["net_r"]) for t in rows if float(t["net_r"]) < 0]
    gross_win, gross_loss = sum(wins), -sum(losses)
    equity = peak = max_drawdown = 0.0
    for trade in rows:
        equity += float(trade["net_r"])
        peak = max(peak, equity)
        max_drawdown = max(max_drawdown, peak - equity)
    count = len(rows)
    return {
        "trade_count": count,
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": 100.0 * len(wins) / count if count else 0.0,
        "net_r": sum(float(t["net_r"]) for t in rows),
        "expectancy_r": sum(float(t["net_r"]) for t in rows) / count if count else 0.0,
        "profit_factor": gross_win / gross_loss if gross_loss else ("Infinity" if gross_win else None),
        "max_drawdown_r": max_drawdown,
        "average_win_r": gross_win / len(wins) if wins else 0.0,
        "average_loss_r": -gross_loss / len(losses) if losses else 0.0,
    }


def _profit_factor_above_one(value: Any) -> bool:
    return value == "Infinity" or (isinstance(value, (int, float)) and value > 1.0)


def audit_candidate(
    fold_trades: Mapping[str, list[list[Mapping[str, Any]]]],
    min_trades: int = 30,
    min_positive_folds: int = 3,
    max_drawdown_r: float = 10.0,
) -> dict[str, Any]:
    """Compare chronological folds at base/stressed costs and apply a DD guard.

    max_drawdown_r is a research promotion ceiling, not a position-sizing rule.
    """
    if "base" not in fold_trades or "stress" not in fold_trades:
        raise ValueError("Both base and stress cost scenarios are required")
    if not isinstance(min_trades, int) or min_trades < 1:
        raise ValueError("min_trades must be a positive integer")
    if not isinstance(min_positive_folds, int) or min_positive_folds < 1:
        raise ValueError("min_positive_folds must be a positive integer")
    if not math.isfinite(float(max_drawdown_r)) or max_drawdown_r <= 0:
        raise ValueError("max_drawdown_r must be finite and positive")

    result: dict[str, Any] = {}
    for scenario in ("base", "stress"):
        folds = fold_trades[scenario]
        flat = [trade for fold in folds for trade in fold]
        fold_summaries = [summarize_trades(fold) for fold in folds]
        result[scenario] = {
            "aggregate": summarize_trades(flat),
            "folds": fold_summaries,
            "positive_folds": sum(item["net_r"] > 0 for item in fold_summaries),
        }
    base = result["base"]
    stress = result["stress"]
    base_agg = base["aggregate"]
    stress_agg = stress["aggregate"]
    result["eligibility_checks"] = {
        "base_minimum_trades": base_agg["trade_count"] >= min_trades,
        "stress_minimum_trades": stress_agg["trade_count"] >= min_trades,
        "base_positive_net_and_pf": base_agg["net_r"] > 0 and _profit_factor_above_one(base_agg["profit_factor"]),
        "stress_positive_net_and_pf": stress_agg["net_r"] > 0 and _profit_factor_above_one(stress_agg["profit_factor"]),
        "base_positive_folds": base["positive_folds"] >= min_positive_folds,
        "stress_positive_folds": stress["positive_folds"] >= min_positive_folds,
        "base_drawdown_within_limit": base_agg["max_drawdown_r"] <= max_drawdown_r,
        "stress_drawdown_within_limit": stress_agg["max_drawdown_r"] <= max_drawdown_r,
    }
    result["eligible"] = all(result["eligibility_checks"].values())

    base_trades = [trade for fold in fold_trades["base"] for trade in fold]
    result["base_by_direction"] = {
        side: summarize_trades([t for t in base_trades if t["side"] == side])
        for side in ("BUY", "SELL")
    }
    result["promotion_rule"] = (
        f"At least {min_trades} trades in both cost scenarios; positive net R and PF > 1 "
        f"under base and stressed costs; at least {min_positive_folds} positive folds "
        f"under both cost scenarios; max drawdown <= {max_drawdown_r:.2f}R in both."
    )
    return result
