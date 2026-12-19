"""Research-only fair benchmark for independent OHLC strategy families, including advanced PA and SMC variants.

All signals are computed from closed candles. The simulator enters at the next
bar open, uses one position at a time, resolves stop/target ties stop-first,
and deducts round-trip fees plus configurable slippage. No live execution.
"""
from __future__ import annotations

from typing import Any, Callable, Iterable, Mapping
import math

from .engine import analyze, validate_candles

Signal = dict[str, Any]
Strategy = Callable[[list[dict[str, float]], int], Signal | None]


def _atr(rows: list[dict[str, float]], i: int, period: int = 14) -> float:
    start = max(1, i - period + 1)
    values = []
    for j in range(start, i + 1):
        prev = rows[j - 1]["close"]
        values.append(max(rows[j]["high"] - rows[j]["low"],
                          abs(rows[j]["high"] - prev),
                          abs(rows[j]["low"] - prev)))
    return sum(values) / len(values) if values else 0.0


def _ema(values: list[float], period: int) -> float:
    alpha = 2.0 / (period + 1)
    value = values[0]
    for item in values[1:]:
        value = alpha * item + (1 - alpha) * value
    return value


def trend_pullback(rows: list[dict[str, float]], i: int) -> Signal | None:
    if i < 60:
        return None
    closes = [r["close"] for r in rows[i-59:i+1]]
    ema20, ema50 = _ema(closes[-30:], 20), _ema(closes, 50)
    atr = _atr(rows, i)
    if atr <= 0:
        return None
    prev = rows[i-1]
    cur = rows[i]
    if closes[-1] > ema50 and prev["low"] <= ema20 + .25*atr and cur["close"] > cur["open"] and cur["close"] > prev["high"]:
        stop = min(cur["low"], ema20 - .5*atr)
        return {"side":"BUY", "stop":stop, "reason":"uptrend_pullback_reclaim"}
    if closes[-1] < ema50 and prev["high"] >= ema20 - .25*atr and cur["close"] < cur["open"] and cur["close"] < prev["low"]:
        stop = max(cur["high"], ema20 + .5*atr)
        return {"side":"SELL", "stop":stop, "reason":"downtrend_pullback_reject"}
    return None


def range_mean_reversion(rows: list[dict[str, float]], i: int) -> Signal | None:
    if i < 35:
        return None
    window = rows[i-20:i]
    hi, lo = max(x["high"] for x in window), min(x["low"] for x in window)
    width = hi-lo
    atr = _atr(rows, i)
    if width <= 0 or atr <= 0 or width > 5.0*atr:
        return None
    cur = rows[i]
    location = (cur["close"]-lo)/width
    body = abs(cur["close"]-cur["open"])
    if location <= .18 and cur["close"] > cur["open"] and cur["close"] > lo + .08*width and body >= .15*atr:
        return {"side":"BUY", "stop":min(cur["low"], lo-.15*atr), "reason":"range_low_rejection"}
    if location >= .82 and cur["close"] < cur["open"] and cur["close"] < hi - .08*width and body >= .15*atr:
        return {"side":"SELL", "stop":max(cur["high"], hi+.15*atr), "reason":"range_high_rejection"}
    return None


def breakout_retest(rows: list[dict[str, float]], i: int) -> Signal | None:
    if i < 30:
        return None
    prior = rows[i-20:i-1]
    hi, lo = max(x["high"] for x in prior), min(x["low"] for x in prior)
    atr = _atr(rows, i)
    if atr <= 0:
        return None
    cur = rows[i]
    # A prior close beyond the old range is required; current bar must retest
    # and close back on the breakout side.
    recent = rows[max(20, i-5):i]
    if any(x["close"] > hi for x in recent) and cur["low"] <= hi+.15*atr and cur["close"] > hi and cur["close"] > cur["open"]:
        return {"side":"BUY", "stop":min(cur["low"], hi-.5*atr), "reason":"bull_breakout_retest"}
    if any(x["close"] < lo for x in recent) and cur["high"] >= lo-.15*atr and cur["close"] < lo and cur["close"] < cur["open"]:
        return {"side":"SELL", "stop":max(cur["high"], lo+.5*atr), "reason":"bear_breakout_retest"}
    return None


def liquidity_sweep_reversal(rows: list[dict[str, float]], i: int) -> Signal | None:
    if i < 25:
        return None
    prior = rows[i-20:i]
    hi, lo = max(x["high"] for x in prior), min(x["low"] for x in prior)
    cur = rows[i]
    atr = _atr(rows, i)
    if atr <= 0:
        return None
    if cur["low"] < lo and cur["close"] > lo and cur["close"] > cur["open"] and (cur["close"]-cur["open"]) >= .15*atr:
        return {"side":"BUY", "stop":cur["low"]-.10*atr, "reason":"sell_side_sweep_reclaim"}
    if cur["high"] > hi and cur["close"] < hi and cur["close"] < cur["open"] and (cur["open"]-cur["close"]) >= .15*atr:
        return {"side":"SELL", "stop":cur["high"]+.10*atr, "reason":"buy_side_sweep_rejection"}
    return None


def smc_baseline(rows: list[dict[str, float]], i: int) -> Signal | None:
    if i < 35:
        return None
    result = analyze(rows[:i+1], timeframe="M15", minimum_score=80)
    if result.signal not in ("PAPER_BUY", "PAPER_SELL"):
        return None
    return {"side":result.direction, "stop":float(result.stop_loss), "reason":"current_smc_score80"}


def institutional_orderflow_proxy(rows: list[dict[str, float]], i: int) -> Signal | None:
    """OHLC-only proxy for institutional liquidity sweep + displacement.

    This is NOT real bank order flow: public OHLC candles do not expose order
    book, aggressor flow, hidden liquidity, or participant identity.
    """
    if i < 55:
        return None
    prior = rows[i-20:i]
    swing_high = max(x["high"] for x in prior)
    swing_low = min(x["low"] for x in prior)
    cur = rows[i]
    atr = _atr(rows, i, 20)
    if atr <= 0:
        return None
    body = abs(cur["close"] - cur["open"])
    full_range = max(cur["high"] - cur["low"], 1e-12)
    # Trend filter uses only candles available at signal close.
    closes = [x["close"] for x in rows[i-49:i+1]]
    ema50 = _ema(closes, 50)
    bullish_displacement = (cur["close"] > cur["open"] and body >= 0.8*atr
                            and (cur["high"]-cur["close"]) <= 0.25*full_range)
    bearish_displacement = (cur["close"] < cur["open"] and body >= 0.8*atr
                            and (cur["close"]-cur["low"]) <= 0.25*full_range)
    # Sweep/reclaim of prior range, then strong close in direction of reclaim.
    if cur["low"] < swing_low and cur["close"] > swing_low and cur["close"] > ema50 and bullish_displacement:
        return {"side":"BUY", "stop":cur["low"]-0.15*atr,
                "reason":"institutional_proxy_sellside_sweep_displacement"}
    if cur["high"] > swing_high and cur["close"] < swing_high and cur["close"] < ema50 and bearish_displacement:
        return {"side":"SELL", "stop":cur["high"]+0.15*atr,
                "reason":"institutional_proxy_buyside_sweep_displacement"}
    return None


def advanced_price_action(rows: list[dict[str, float]], i: int) -> Signal | None:
    """Trend-aligned price action: failed range break, reclaim, then confirmation."""
    if i < 60:
        return None
    prior_closes = [x["close"] for x in rows[i-59:i+1]]
    ema50 = _ema(prior_closes, 50)
    atr = _atr(rows, i, 14)
    if atr <= 0:
        return None
    # Look for a failed break in the last three completed candles. The reference
    # range is calculated strictly before the sweep candle.
    for k in range(i-1, max(i-4, 20)-1, -1):
        ref = rows[k-20:k]
        if len(ref) < 20:
            continue
        hi = max(x["high"] for x in ref)
        lo = min(x["low"] for x in ref)
        sweep = rows[k]
        confirm = rows[i]
        if (confirm["close"] > ema50 and sweep["low"] < lo
                and sweep["close"] > lo and confirm["close"] > sweep["high"]
                and confirm["close"] > confirm["open"]
                and abs(confirm["close"]-confirm["open"]) >= .35*atr):
            return {"side":"BUY", "stop":min(sweep["low"], confirm["low"])-.10*atr,
                    "reason":"pa_uptrend_failed_break_reclaim_confirmation"}
        if (confirm["close"] < ema50 and sweep["high"] > hi
                and sweep["close"] < hi and confirm["close"] < sweep["low"]
                and confirm["close"] < confirm["open"]
                and abs(confirm["close"]-confirm["open"]) >= .35*atr):
            return {"side":"SELL", "stop":max(sweep["high"], confirm["high"])+.10*atr,
                    "reason":"pa_downtrend_failed_break_reject_confirmation"}
    return None


def advanced_smc(rows: list[dict[str, float]], i: int) -> Signal | None:
    """SMC-style sweep -> displacement/structure shift -> FVG confirmation.

    This is an OHLC proxy, not actual institutional order-flow data.
    """
    if i < 60:
        return None
    atr = _atr(rows, i, 14)
    if atr <= 0:
        return None
    ema50 = _ema([x["close"] for x in rows[i-49:i+1]], 50)
    confirm = rows[i]
    # Sweep happened within the previous three closed candles. Its liquidity
    # reference uses only the 20 bars preceding that sweep.
    for k in range(i-1, i-4, -1):
        ref = rows[k-20:k]
        if len(ref) != 20:
            continue
        hi = max(x["high"] for x in ref)
        lo = min(x["low"] for x in ref)
        sweep = rows[k]
        bullish_fvg = confirm["low"] > rows[i-2]["high"]
        bearish_fvg = confirm["high"] < rows[i-2]["low"]
        bull_shift = (confirm["close"] > sweep["high"]
                      and confirm["close"] > confirm["open"]
                      and confirm["close"]-confirm["open"] >= .60*atr)
        bear_shift = (confirm["close"] < sweep["low"]
                      and confirm["close"] < confirm["open"]
                      and confirm["open"]-confirm["close"] >= .60*atr)
        if (sweep["low"] < lo and sweep["close"] > lo and
                confirm["close"] > ema50 and bull_shift and bullish_fvg):
            return {"side":"BUY", "stop":sweep["low"]-.15*atr,
                    "reason":"smc_sellside_sweep_displacement_structure_shift_fvg"}
        if (sweep["high"] > hi and sweep["close"] < hi and
                confirm["close"] < ema50 and bear_shift and bearish_fvg):
            return {"side":"SELL", "stop":sweep["high"]+.15*atr,
                    "reason":"smc_buyside_sweep_displacement_structure_shift_fvg"}
    return None


STRATEGIES: dict[str, Strategy] = {
    "trend_pullback": trend_pullback,
    "range_mean_reversion": range_mean_reversion,
    "breakout_retest": breakout_retest,
    "liquidity_sweep_reversal": liquidity_sweep_reversal,
    "smc_score80_baseline": smc_baseline,
    "institutional_orderflow_proxy": institutional_orderflow_proxy,
    "advanced_price_action": advanced_price_action,
    "advanced_smc": advanced_smc,
}


def run_candidate_backtest(
    candles: Iterable[Mapping[str, Any]], strategy_name: str,
    target_r: float = 2.0, fee_rate: float = 0.0005,
    slippage_bps_per_side: float = 2.0, warmup: int = 60,
) -> dict[str, Any]:
    """Run a single-position, next-open, cost-aware research backtest."""
    if strategy_name not in STRATEGIES:
        raise ValueError(f"Unknown strategy: {strategy_name}")
    if not math.isfinite(target_r) or target_r <= 0:
        raise ValueError("target_r must be finite and positive")
    if not math.isfinite(fee_rate) or not 0 <= fee_rate < .1:
        raise ValueError("fee_rate must be finite and in [0, .1)")
    if not math.isfinite(slippage_bps_per_side) or not 0 <= slippage_bps_per_side < 1000:
        raise ValueError("slippage_bps_per_side must be finite and in [0, 1000)")
    rows = validate_candles(candles)
    if len(rows) <= warmup:
        raise ValueError("Not enough candles for warmup")
    fn = STRATEGIES[strategy_name]
    trades: list[dict[str, Any]] = []
    rejected = {"no_setup":0, "invalid_gap_or_risk":0}
    i = warmup
    while i < len(rows)-1:
        signal = fn(rows, i)
        if signal is None:
            rejected["no_setup"] += 1
            i += 1
            continue
        side, stop = signal["side"], float(signal["stop"])
        entry_i, entry = i+1, float(rows[i+1]["open"])
        if (side == "BUY" and entry <= stop) or (side == "SELL" and entry >= stop):
            rejected["invalid_gap_or_risk"] += 1
            i += 1
            continue
        risk = entry-stop if side == "BUY" else stop-entry
        if not math.isfinite(risk) or risk <= 0:
            rejected["invalid_gap_or_risk"] += 1
            i += 1
            continue
        target = entry + target_r*risk if side == "BUY" else entry-target_r*risk
        exit_i, exit_price, reason = len(rows)-1, float(rows[-1]["close"]), "end_of_data"
        for j in range(entry_i, len(rows)):
            c = rows[j]
            gap = c["open"] <= stop if side == "BUY" else c["open"] >= stop
            if gap:
                exit_i, exit_price, reason = j, float(c["open"]), "stop_gap"
                break
            stop_hit = c["low"] <= stop if side == "BUY" else c["high"] >= stop
            target_hit = c["high"] >= target if side == "BUY" else c["low"] <= target
            if stop_hit:
                exit_i, exit_price, reason = j, stop, "stop_loss"
                break
            if target_hit:
                exit_i, exit_price, reason = j, target, "take_profit"
                break
        gross_r = (exit_price-entry)/risk if side == "BUY" else (entry-exit_price)/risk
        cost_r = (fee_rate + slippage_bps_per_side/10000.0) * (abs(entry)+abs(exit_price))/risk
        net_r = gross_r-cost_r
        trades.append({"side":side,"signal_index":i,"entry_index":entry_i,"exit_index":exit_i,
                       "entry":entry,"exit":exit_price,"stop":stop,"target":target,
                       "gross_r":gross_r,"cost_r":cost_r,"net_r":net_r,
                       "exit_reason":reason,"setup_reason":signal["reason"]})
        i = exit_i+1
    wins = sum(t["net_r"] > 0 for t in trades)
    losses = sum(t["net_r"] < 0 for t in trades)
    gross_wins = sum(t["net_r"] for t in trades if t["net_r"] > 0)
    gross_losses = -sum(t["net_r"] for t in trades if t["net_r"] < 0)
    equity = peak = max_dd = 0.0
    for t in trades:
        equity += t["net_r"]
        peak = max(peak,equity)
        max_dd = max(max_dd,peak-equity)
    count=len(trades)
    return {
        "strategy":strategy_name,"research_only":True,
        "summary":{"trade_count":count,"wins":wins,"losses":losses,
                   "win_rate_pct":100*wins/count if count else 0.0,
                   "net_r":sum(t["net_r"] for t in trades),
                   "expectancy_r":sum(t["net_r"] for t in trades)/count if count else 0.0,
                   "profit_factor":gross_wins/gross_losses if gross_losses else ("Infinity" if gross_wins else None),
                   "max_drawdown_r":max_dd,"rejections":rejected,
                   "fee_rate_per_side":fee_rate,"slippage_bps_per_side":slippage_bps_per_side,
                   "assumptions":["Closed candles only; next candle open entry.",
                                  "One position at a time; stop wins intrabar stop/target ties.",
                                  "Fees and configurable slippage deducted on entry and exit.",
                                  "Funding, spread dynamics, market impact and partial fills excluded."]},
        "trades":trades,
    }


def compare_strategies(candles: Iterable[Mapping[str, Any]], **kwargs: Any) -> dict[str, Any]:
    """Run every candidate on an identical candle sequence and cost model."""
    rows = list(candles)
    results = [run_candidate_backtest(rows, name, **kwargs) for name in STRATEGIES]
    results.sort(key=lambda x: (x["summary"]["net_r"], x["summary"]["profit_factor"] or 0), reverse=True)
    return {"research_only":True,"ranking_metric":"net_r_after_costs; win rate is secondary",
            "results":results}
