"""Research-only Donchian time-series momentum system for 4h crypto candles.

Classic slow trend-following structure: enter on a 55-day breakout, exit on
a 20-day opposite-channel break, and protect with a 2x ATR trailing stop.
No live execution. All signals use closed candles and entries/exits use next
bar opens where applicable.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping


def _atr(rows: list[dict[str, float]], i: int, period: int = 20) -> float:
    start = max(1, i - period + 1)
    tr = []
    for j in range(start, i + 1):
        prev = rows[j - 1]["close"]
        tr.append(max(rows[j]["high"] - rows[j]["low"],
                      abs(rows[j]["high"] - prev),
                      abs(rows[j]["low"] - prev)))
    return sum(tr) / len(tr) if tr else 0.0


def _max_high(rows: list[dict[str, float]], start: int, end: int) -> float:
    return max(r["high"] for r in rows[start:end])


def _min_low(rows: list[dict[str, float]], start: int, end: int) -> float:
    return min(r["low"] for r in rows[start:end])


def backtest_donchian_momentum(
    candles: Iterable[Mapping[str, Any]],
    entry_lookback: int = 330,
    exit_lookback: int = 120,
    atr_period: int = 20,
    atr_multiple: float = 2.0,
    fee_rate_per_side: float = 0.0005,
    slippage_bps_per_side: float = 2.0,
) -> dict[str, Any]:
    """Backtest a 4h slow trend system; lookbacks 330/120 ~= 55/20 days."""
    rows = [dict(open=float(x["open"]), high=float(x["high"]),
                 low=float(x["low"]), close=float(x["close"]))
            for x in candles]
    if len(rows) < max(entry_lookback, exit_lookback, atr_period) + 3:
        raise ValueError("Not enough candles for configured lookbacks")
    if min(entry_lookback, exit_lookback, atr_period) < 2:
        raise ValueError("Lookbacks must be at least 2")
    if atr_multiple <= 0 or fee_rate_per_side < 0 or slippage_bps_per_side < 0:
        raise ValueError("Risk and cost parameters must be non-negative")
    trades: list[dict[str, Any]] = []
    i = max(entry_lookback, atr_period)
    while i < len(rows) - 1:
        prior_hi = _max_high(rows, i-entry_lookback, i)
        prior_lo = _min_low(rows, i-entry_lookback, i)
        signal_close = rows[i]["close"]
        atr = _atr(rows, i, atr_period)
        side = "LONG" if signal_close > prior_hi else ("SHORT" if signal_close < prior_lo else "")
        if not side or atr <= 0:
            i += 1
            continue

        entry_i = i + 1
        entry = rows[entry_i]["open"]
        initial_risk = atr_multiple * atr
        stop = entry - initial_risk if side == "LONG" else entry + initial_risk
        extreme = entry
        exit_i = len(rows) - 1
        exit_price = rows[-1]["close"]
        exit_reason = "end_of_data"

        j = entry_i
        while j < len(rows):
            bar = rows[j]
            # Stop calculated from information available before this bar.
            if side == "LONG":
                if bar["open"] <= stop:
                    exit_i, exit_price, exit_reason = j, bar["open"], "trailing_stop_gap"
                    break
                if bar["low"] <= stop:
                    exit_i, exit_price, exit_reason = j, stop, "trailing_stop"
                    break
            else:
                if bar["open"] >= stop:
                    exit_i, exit_price, exit_reason = j, bar["open"], "trailing_stop_gap"
                    break
                if bar["high"] >= stop:
                    exit_i, exit_price, exit_reason = j, stop, "trailing_stop"
                    break

            # Update trailing extreme only after the current bar's stop test.
            extreme = max(extreme, bar["high"]) if side == "LONG" else min(extreme, bar["low"])
            current_atr = _atr(rows, j, atr_period)
            if current_atr > 0:
                candidate = extreme - atr_multiple * current_atr if side == "LONG" else extreme + atr_multiple * current_atr
                stop = max(stop, candidate) if side == "LONG" else min(stop, candidate)

            # Channel exit is confirmed at close and executed at next bar open.
            if j < len(rows) - 1 and j >= exit_lookback:
                channel_hi = _max_high(rows, j-exit_lookback, j)
                channel_lo = _min_low(rows, j-exit_lookback, j)
                if (side == "LONG" and bar["close"] < channel_lo) or (side == "SHORT" and bar["close"] > channel_hi):
                    exit_i, exit_price, exit_reason = j + 1, rows[j+1]["open"], "donchian_exit"
                    break
            j += 1

        gross_r = (exit_price-entry)/initial_risk if side == "LONG" else (entry-exit_price)/initial_risk
        cost_r = (fee_rate_per_side + slippage_bps_per_side/10000.0) * (abs(entry)+abs(exit_price))/initial_risk
        net_r = gross_r - cost_r
        trades.append({
            "side": side, "signal_index": i, "entry_index": entry_i,
            "exit_index": exit_i, "entry": entry, "exit": exit_price,
            "initial_stop": entry-initial_risk if side == "LONG" else entry+initial_risk,
            "exit_reason": exit_reason, "gross_r": gross_r,
            "cost_r": cost_r, "net_r": net_r,
        })
        i = max(exit_i + 1, i + 1)

    wins = [t for t in trades if t["net_r"] > 0]
    losses = [t for t in trades if t["net_r"] < 0]
    gross_wins = sum(t["net_r"] for t in wins)
    gross_losses = -sum(t["net_r"] for t in losses)
    equity = peak = max_dd = 0.0
    for trade in trades:
        equity += trade["net_r"]
        peak = max(peak, equity)
        max_dd = max(max_dd, peak - equity)
    n = len(trades)
    return {
        "research_only": True,
        "parameters": {"entry_lookback_bars": entry_lookback,
                       "exit_lookback_bars": exit_lookback,
                       "atr_period": atr_period, "atr_multiple": atr_multiple,
                       "fee_rate_per_side": fee_rate_per_side,
                       "slippage_bps_per_side": slippage_bps_per_side},
        "summary": {
            "trade_count": n, "wins": len(wins), "losses": len(losses),
            "win_rate_pct": 100 * len(wins) / n if n else 0.0,
            "net_r": sum(t["net_r"] for t in trades),
            "expectancy_r": sum(t["net_r"] for t in trades) / n if n else 0.0,
            "profit_factor": gross_wins / gross_losses if gross_losses else ("Infinity" if gross_wins else None),
            "max_drawdown_r": max_dd,
        },
        "trades": trades,
        "limitations": [
            "4h Binance Spot OHLC proxy; no futures funding or borrow costs.",
            "Fees and fixed slippage are assumptions, not venue-specific fills.",
            "Stop/target intrabar ordering is conservative stop-first.",
            "A positive backtest is not proof of future profitability."
        ],
    }
