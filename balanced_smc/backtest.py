"""Candle-by-candle historical backtest for the SMC research engine.

Supports a chronological holdout start index for out-of-sample evaluation.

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

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _reversal_confirmed(rows: list[dict[str, float]], index: int, side: str,
                       lookback: int, confirmations: int) -> bool:
    """Require consecutive closes beyond prior-bar extremes; no future data."""
    if index < lookback + confirmations:
        return False
    for offset in range(confirmations):
        current = index - confirmations + 1 + offset
        prior = rows[current-lookback:current]
        if side == "BUY":
            if rows[current]["close"] >= min(c["low"] for c in prior):
                return False
        else:
            if rows[current]["close"] <= max(c["high"] for c in prior):
                return False
    return True


def run_backtest(candles: Iterable[Mapping[str, float]], timeframe: str = "M15",
                 minimum_score: int = 80, warmup: int = 35,
                 target_r: float = 2.0, fee_rate: float = 0.0,
                 exit_mode: str = "fixed", reversal_lookback: int = 3,
                 reversal_confirmations: int = 2,
                 reversal_min_adverse_r: float = 0.5,
                 start_index: int | None = None) -> dict[str, Any]:
    """Run a single-position backtest on ordered, closed OHLC candles.

    fee_rate is the proportional fee per side (0.0005 = 5 bps).
    exit_mode="fixed" preserves the baseline. "reversal_aware" adds a
    close-confirmed opposing-structure exit. "reversal_guarded" additionally
    requires a configurable minimum adverse move measured in initial-risk units.
    Spread, funding, partial fills and market impact are not modeled.
    """
    if not isinstance(minimum_score, int) or not 0 <= minimum_score <= 100:
        raise ValueError("minimum_score must be an integer between 0 and 100")
    if not isinstance(warmup, int) or warmup < 30:
        raise ValueError("warmup must be an integer of at least 30")
    if not math.isfinite(float(target_r)) or target_r <= 0:
        raise ValueError("target_r must be finite and positive")
    if not math.isfinite(float(fee_rate)) or fee_rate < 0 or fee_rate >= 0.1:
        raise ValueError("fee_rate must be finite and in [0, 0.1)")
    if exit_mode not in {"fixed", "reversal_aware", "reversal_guarded"}:
        raise ValueError("invalid exit_mode")
    if not math.isfinite(float(reversal_min_adverse_r)) or reversal_min_adverse_r <= 0:
        raise ValueError("reversal_min_adverse_r must be finite and positive")
    if not isinstance(reversal_lookback, int) or reversal_lookback < 2:
        raise ValueError("reversal_lookback must be an integer >= 2")
    if not isinstance(reversal_confirmations, int) or reversal_confirmations < 1:
        raise ValueError("reversal_confirmations must be an integer >= 1")
    rows = validate_candles(candles)
    if len(rows) <= warmup:
        raise ValueError("Need more than warmup candles")
    evaluation_start = warmup if start_index is None else start_index
    if not isinstance(evaluation_start, int) or evaluation_start < warmup or evaluation_start >= len(rows) - 1:
        raise ValueError("start_index must be an integer from warmup through the penultimate candle")

    trades: list[Trade] = []
    i = evaluation_start
    while i < len(rows) - 1:
        result = analyze(rows[:i+1], timeframe, minimum_score)
        if result.signal not in ("PAPER_BUY", "PAPER_SELL"):
            i += 1
            continue

        side = result.direction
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
            reversal_ok = (
                exit_mode in {"reversal_aware", "reversal_guarded"}
                and _reversal_confirmed(rows, j, side,
                                        reversal_lookback,
                                        reversal_confirmations)
            )
            adverse_r = ((entry - candle["close"]) / risk if side == "BUY"
                         else (candle["close"] - entry) / risk)
            guarded_ok = (
                exit_mode == "reversal_aware"
                or (exit_mode == "reversal_guarded"
                    and adverse_r >= reversal_min_adverse_r)
            )
            if reversal_ok and guarded_ok:
                exit_i, exit_price, reason = j, candle["close"], "reversal_exit"
                break

        gross_r = ((exit_price-entry)/risk) if side == "BUY" else ((entry-exit_price)/risk)
        fee_r = float(fee_rate) * (abs(entry) + abs(exit_price)) / risk
        net_r = gross_r - fee_r
        trades.append(Trade(side, i, entry_i, exit_i, entry, exit_price,
                            stop, target, net_r, reason))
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
    return {
        "timeframe": timeframe,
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
            "exit_mode": exit_mode,
            "reversal_min_adverse_r": float(reversal_min_adverse_r),
            "evaluation_start_index": evaluation_start,
            "reversal_exit_count": sum(t.exit_reason == "reversal_exit" for t in trades),
            "assumptions": [
                "Signal uses closed candles only; entry is next candle open.",
                "A stop gap fills at the candle open; intrabar stop/target ties resolve stop-first.",
                "Reversal-aware mode requires consecutive closes beyond prior-bar extremes; stop and target have priority.",
                "Spread, funding, partial fills and market impact are excluded."
            ]
        }
    }
