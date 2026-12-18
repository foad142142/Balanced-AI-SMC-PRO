"""Candle-by-candle historical backtest for the SMC research engine.

Signals use closed candles only and entries occur at the next candle open.
If stop and target are both touched in one candle, stop is assumed first.
A stop gapped through at candle open is filled at that open, not at the
unreachable stop price. This remains an OHLC-only approximation.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Iterable, Mapping, Any
import math
from .engine import analyze, validate_candles


@dataclass
class Trade:
    side: str
    signal_time_index: int
    entry_time_index: int
    exit_time_index: int
    entry: float
    exit: float
    stop_loss: float
    take_profit: float
    outcome_r: float
    exit_reason: str
    signal_score: int = 0
    signal_reasons: list[str] | None = None
    holding_bars: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def run_backtest(candles: Iterable[Mapping[str, float]], timeframe: str = "M15",
                 minimum_score: int = 80, warmup: int = 35,
                 target_r: float = 2.0, fee_rate: float = 0.0,
                 spread_bps: float = 0.0, slippage_bps: float = 0.0,
                 allowed_directions: set[str] | None = None,
                 precomputed_results: list[Any | None] | None = None) -> dict[str, Any]:
    """Run a single-position backtest on ordered, closed OHLC candles.

    fee_rate is the proportional fee per side (0.0005 = 5 bps).
    spread_bps is the full quoted spread in basis points; half is charged
    against each side. slippage_bps is adverse slippage per side.
    Funding, partial fills and market impact are not modeled.
    """
    if not isinstance(minimum_score, int) or not 0 <= minimum_score <= 100:
        raise ValueError("minimum_score must be an integer between 0 and 100")
    if not isinstance(warmup, int) or warmup < 30:
        raise ValueError("warmup must be an integer of at least 30")
    if not math.isfinite(float(target_r)) or target_r <= 0:
        raise ValueError("target_r must be finite and positive")
    if not math.isfinite(float(fee_rate)) or fee_rate < 0 or fee_rate >= 0.1:
        raise ValueError("fee_rate must be finite and in [0, 0.1)")
    for name, value in (("spread_bps", spread_bps), ("slippage_bps", slippage_bps)):
        if not math.isfinite(float(value)) or value < 0 or value >= 10000:
            raise ValueError(f"{name} must be finite and in [0, 10000)")
    if allowed_directions is not None and (
        not isinstance(allowed_directions, set)
        or not allowed_directions
        or not allowed_directions <= {"BUY", "SELL"}
    ):
        raise ValueError("allowed_directions must be None or a non-empty set containing only BUY and/or SELL")
    rows = validate_candles(candles)
    if len(rows) <= warmup:
        raise ValueError("Need more than warmup candles")

    if precomputed_results is not None and len(precomputed_results) != len(rows):
        raise ValueError("precomputed_results must match the candle count")

    trades: list[Trade] = []
    i = warmup
    while i < len(rows) - 1:
        result = (precomputed_results[i] if precomputed_results is not None
                  else analyze(rows[:i+1], timeframe, minimum_score))
        if result is None:
            raise ValueError(f"Missing precomputed analysis at candle index {i}")
        if result.signal not in ("PAPER_BUY", "PAPER_SELL"):
            i += 1
            continue

        side = result.direction
        if allowed_directions is not None and side not in allowed_directions:
            i += 1
            continue
        entry_i = i + 1
        entry = rows[entry_i]["open"]
        # Keep the structural stop produced by the signal. Re-centering it
        # around the next candle's open would silently widen/move the stop
        # after a price gap and can make historical results too optimistic.
        stop = float(result.stop_loss)
        if side == "BUY":
            # If the market opens at/below the planned stop, the setup is invalid
            # at entry; do not manufacture a fresh stop below the gap.
            if entry <= stop:
                i += 1
                continue
            risk = entry - stop
            target = entry + float(target_r) * risk
        else:
            if entry >= stop:
                i += 1
                continue
            risk = stop - entry
            target = entry - float(target_r) * risk
        if not math.isfinite(risk) or risk <= 0:
            i += 1
            continue

        exit_i = len(rows)-1
        exit_price = rows[exit_i]["close"]
        reason = "end_of_data"
        for j in range(entry_i, len(rows)):
            candle = rows[j]
            # A gap through the stop fills at the open, which is worse than stop.
            if side == "BUY" and candle["open"] <= stop:
                exit_i, exit_price, reason = j, candle["open"], "stop_gap"
                break
            if side == "SELL" and candle["open"] >= stop:
                exit_i, exit_price, reason = j, candle["open"], "stop_gap"
                break
            if side == "BUY":
                stop_hit, target_hit = candle["low"] <= stop, candle["high"] >= target
            else:
                stop_hit, target_hit = candle["high"] >= stop, candle["low"] <= target
            if stop_hit:
                exit_i, exit_price, reason = j, stop, "stop_loss"
                break
            if target_hit:
                exit_i, exit_price, reason = j, target, "take_profit"
                break

        gross_r = ((exit_price-entry)/risk) if side == "BUY" else ((entry-exit_price)/risk)
        fee_rate_total_per_side = (float(fee_rate) +
                                  (float(spread_bps) / 2.0 + float(slippage_bps)) / 10000.0)
        execution_cost_r = fee_rate_total_per_side * (abs(entry) + abs(exit_price)) / risk
        net_r = gross_r - execution_cost_r
        trades.append(Trade(side, i, entry_i, exit_i, entry, exit_price,
                            stop, target, net_r, reason,
                            int(getattr(result, "score", 0)),
                            list(getattr(result, "reasons", []) or []),
                            exit_i - entry_i + 1))
        i = exit_i + 1

    wins = sum(t.outcome_r > 0 for t in trades)
    losses = sum(t.outcome_r < 0 for t in trades)
    total_r = sum(t.outcome_r for t in trades)
    positive = sum(t.outcome_r for t in trades if t.outcome_r > 0)
    negative = -sum(t.outcome_r for t in trades if t.outcome_r < 0)
    profit_factor = positive / negative if negative else None
    equity = peak = max_drawdown_r = 0.0
    for trade in trades:
        equity += trade.outcome_r
        peak = max(peak, equity)
        max_drawdown_r = max(max_drawdown_r, peak-equity)
    def group_stats(items: list[Trade]) -> dict[str, Any]:
        gains = sum(t.outcome_r for t in items if t.outcome_r > 0)
        losses_r = -sum(t.outcome_r for t in items if t.outcome_r < 0)
        return {
            "trade_count": len(items),
            "wins": sum(t.outcome_r > 0 for t in items),
            "losses": sum(t.outcome_r < 0 for t in items),
            "net_r": sum(t.outcome_r for t in items),
            "profit_factor": gains / losses_r if losses_r else (None if not gains else None),
            "average_holding_bars": (sum(t.holding_bars for t in items) / len(items)) if items else 0.0,
        }

    by_side = {side: group_stats([t for t in trades if t.side == side]) for side in ("BUY", "SELL")}
    by_exit_reason = {reason: group_stats([t for t in trades if t.exit_reason == reason])
                      for reason in sorted({t.exit_reason for t in trades})}
    return {
        "timeframe": timeframe,
        "diagnostics": {"by_side": by_side, "by_exit_reason": by_exit_reason},
        "trades": [t.to_dict() for t in trades],
        "summary": {
            "trade_count": len(trades),
            "wins": wins,
            "losses": losses,
            "win_rate_pct": 100.0*wins/len(trades) if trades else 0.0,
            "net_r": total_r,
            "profit_factor": profit_factor,
            "profit_factor_status": "no_losses" if not negative and positive else (
                "no_trades_or_no_profit" if not negative else "finite"),
            "max_drawdown_r": max_drawdown_r,
            "fee_rate_per_side": float(fee_rate),
            "spread_bps_full": float(spread_bps),
            "slippage_bps_per_side": float(slippage_bps),
            "execution_cost_model": "fee per side + half-spread per side + adverse slippage per side",
            "assumptions": [
                "Signal uses closed candles only; entry is next candle open.",
                "A stop gap fills at the candle open; intrabar stop/target ties resolve stop-first.",
                "Funding, partial fills and market impact are excluded; spread and slippage are modeled as fixed per-side basis-point estimates."
            ]
        }
    }
