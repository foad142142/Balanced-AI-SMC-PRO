"""Candle-by-candle historical backtest for the SMC research engine.

Signals are computed only from candles already closed. Entries occur at the
next candle open. If stop and target are both touched in one candle, stop is
assumed first (conservative OHLC-only handling).
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Iterable, Mapping, Any
from .engine import analyze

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

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

def run_backtest(candles: Iterable[Mapping[str, float]], timeframe: str = "M15",
                 minimum_score: int = 80, warmup: int = 35,
                 target_r: float = 2.0, fee_rate: float = 0.0) -> dict[str, Any]:
    """Run a single-position backtest on ordered, closed OHLC candles.

    fee_rate is the proportional fee per side (e.g. 0.0005 = 5 bps).
    This simple simulator excludes spread, funding, slippage and partial fills.
    """
    rows = [dict(c) for c in candles]
    if warmup < 30 or len(rows) <= warmup:
        raise ValueError("Need more than warmup candles; warmup must be at least 30")
    if target_r <= 0 or fee_rate < 0 or fee_rate >= 0.1:
        raise ValueError("target_r must be positive and fee_rate in [0, 0.1)")
    # Validate every candle using the same engine validation path.
    from .engine import _validate
    rows = _validate(rows)

    trades: list[Trade] = []
    i = warmup
    while i < len(rows) - 1:
        result = analyze(rows[:i+1], timeframe, minimum_score)
        if result.signal not in ("PAPER_BUY", "PAPER_SELL"):
            i += 1
            continue

        side = result.direction
        entry_i = i + 1
        entry = float(rows[entry_i]["open"])
        # Preserve signal risk distance; anchor stop/target to next-open fill.
        risk = abs(float(result.entry) - float(result.stop_loss))
        if risk <= 0:
            i += 1
            continue
        if side == "BUY":
            stop, target = entry-risk, entry+target_r*risk
        else:
            stop, target = entry+risk, entry-target_r*risk

        exit_i = len(rows)-1
        exit_price = float(rows[exit_i]["close"])
        reason = "end_of_data"
        for j in range(entry_i, len(rows)):
            candle = rows[j]
            if side == "BUY":
                stop_hit = float(candle["low"]) <= stop
                target_hit = float(candle["high"]) >= target
            else:
                stop_hit = float(candle["high"]) >= stop
                target_hit = float(candle["low"]) <= target
            if stop_hit:  # conservative tie-break if both levels touched
                exit_i, exit_price, reason = j, stop, "stop_loss"
                break
            if target_hit:
                exit_i, exit_price, reason = j, target, "take_profit"
                break

        gross_r = ((exit_price-entry)/risk) if side == "BUY" else ((entry-exit_price)/risk)
        # Approximate round-trip fee in R units, based on entry and exit notionals.
        fee_r = fee_rate * (abs(entry) + abs(exit_price)) / risk
        net_r = gross_r - fee_r
        trades.append(Trade(side, i, entry_i, exit_i, entry, exit_price,
                            stop, target, net_r, reason))
        i = exit_i + 1

    wins = sum(t.outcome_r > 0 for t in trades)
    losses = sum(t.outcome_r < 0 for t in trades)
    total_r = sum(t.outcome_r for t in trades)
    gross_positive = sum(t.outcome_r for t in trades if t.outcome_r > 0)
    gross_negative = -sum(t.outcome_r for t in trades if t.outcome_r < 0)
    profit_factor = (gross_positive / gross_negative) if gross_negative else (float("inf") if gross_positive else 0.0)
    equity = 0.0
    peak = 0.0
    max_drawdown_r = 0.0
    for trade in trades:
        equity += trade.outcome_r
        peak = max(peak, equity)
        max_drawdown_r = max(max_drawdown_r, peak-equity)
    return {
        "timeframe": timeframe,
        "trades": [t.to_dict() for t in trades],
        "summary": {
            "trade_count": len(trades),
            "wins": wins,
            "losses": losses,
            "win_rate_pct": (100.0*wins/len(trades)) if trades else 0.0,
            "net_r": total_r,
            "profit_factor": profit_factor,
            "max_drawdown_r": max_drawdown_r,
            "fee_rate_per_side": fee_rate,
            "assumptions": [
                "Signal uses closed candles only; entry is next candle open.",
                "Stop is assumed hit first when stop and target touch in the same candle.",
                "Spread, slippage, funding, partial fills and market impact are excluded."
            ]
        }
    }
