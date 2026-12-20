#!/usr/bin/env python3
"""Historical Coinbase Spot replay for the sequence-based SMC detector.

Downloads public 5m OHLCV, builds only fully closed 15m/1h/4h candles,
replays chronologically, enters at the next 5m open, and evaluates SL/TP
with conservative stop-first handling when both are touched in one candle.
Research only; no orders or credentials. The replay uses precomputed closed-bar
series and evaluates each eligible M5 close without forward candle access.
"""
from __future__ import annotations

import argparse
from bisect import bisect_right
import json
import math
import time
import urllib.parse
import urllib.request
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from balanced_smc.trader_sequence import analyze_trader_sequence

BASE = "https://api.exchange.coinbase.com/products"
INTERVAL_MS = 5 * 60 * 1000
LOOKBACK_BARS = {"M5": 240, "M15": 240, "H1": 160, "H4": 120}
COST_PER_SIDE = 0.0012  # 10 bps taker fee + 2 bps slippage, each side
MAX_HOLD_BARS = 288      # 24 hours on M5


def fetch_klines(product: str, days: int) -> list[dict]:
    """Fetch Coinbase Exchange public 5m candles in bounded 300-row windows."""
    end_ms = int(time.time() * 1000)
    start_ms = end_ms - days * 24 * 60 * 60 * 1000
    rows = []
    cursor = start_ms
    window_ms = 300 * INTERVAL_MS
    while cursor < end_ms:
        chunk_end = min(cursor + window_ms, end_ms)
        params = urllib.parse.urlencode({
            "granularity": 300,
            "start": datetime.fromtimestamp(cursor / 1000, timezone.utc).isoformat(),
            "end": datetime.fromtimestamp(chunk_end / 1000, timezone.utc).isoformat(),
        })
        req = urllib.request.Request(
            f"{BASE}/{product}/candles?{params}",
            headers={"User-Agent": "BalancedSMCResearch/1.0",
                     "Accept": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=30) as response:
            batch = json.loads(response.read().decode("utf-8"))
        if not isinstance(batch, list):
            raise RuntimeError(f"Unexpected Coinbase response for {product}: {batch}")
        for k in batch:
            # Coinbase candle format: [time, low, high, open, close, volume].
            open_ms = int(k[0]) * 1000
            rows.append({
                "open_time": open_ms, "open": float(k[3]),
                "high": float(k[2]), "low": float(k[1]),
                "close": float(k[4]), "volume": float(k[5]),
                "close_time": open_ms + INTERVAL_MS,
            })
        cursor = chunk_end
        time.sleep(0.12)
    now_ms = int(time.time() * 1000)
    unique = {r["open_time"]: r for r in rows
              if start_ms <= r["open_time"] and r["close_time"] < now_ms}
    return [unique[k] for k in sorted(unique)]


def aggregate(rows: list[dict], minutes: int, asof_close: int) -> list[dict]:
    width = minutes * 60 * 1000
    groups = {}
    for r in rows:
        bucket = (r["open_time"] // width) * width
        if bucket + width > asof_close:
            continue  # do not use a still-forming higher-timeframe candle
        g = groups.setdefault(bucket, {
            "open_time": bucket, "open": r["open"], "high": r["high"],
            "low": r["low"], "close": r["close"], "volume": 0.0,
            "close_time": bucket + width,
        })
        g["high"] = max(g["high"], r["high"])
        g["low"] = min(g["low"], r["low"])
        g["close"] = r["close"]
        g["volume"] += r["volume"]
    return [groups[k] for k in sorted(groups)]


def frame(rows: list[dict], tf: str, asof_close: int) -> list[dict]:
    mins = {"M5": 5, "M15": 15, "H1": 60, "H4": 240}[tf]
    if tf == "M5":
        selected = [r for r in rows if r["close_time"] <= asof_close]
    else:
        selected = aggregate(rows, mins, asof_close)
    selected = selected[-LOOKBACK_BARS[tf]:]
    return [{"open_time": r["close_time"], "open": r["open"],
             "high": r["high"], "low": r["low"], "close": r["close"]}
            for r in selected]


def evaluate_trade(rows: list[dict], signal_index: int, direction: str,
                   stop: float, target: float, entry_ref: float) -> dict | None:
    if signal_index + 1 >= len(rows):
        return None
    entry = rows[signal_index + 1]["open"]
    if not math.isfinite(entry) or entry <= 0:
        return None
    risk = entry - stop if direction == "BUY" else stop - entry
    if risk <= 0:
        return None
    exit_price = None
    outcome = "TIME_EXIT"
    last_index = min(len(rows) - 1, signal_index + MAX_HOLD_BARS)
    for j in range(signal_index + 1, last_index + 1):
        bar = rows[j]
        if direction == "BUY":
            stop_hit = bar["low"] <= stop
            target_hit = bar["high"] >= target
        else:
            stop_hit = bar["high"] >= stop
            target_hit = bar["low"] <= target
        if stop_hit:  # conservative if stop and target occur in same OHLC bar
            exit_price, outcome = stop, "LOSS"
            break
        if target_hit:
            exit_price, outcome = target, "WIN"
            break
    if exit_price is None:
        exit_price = rows[last_index]["close"]
    gross = (exit_price - entry) if direction == "BUY" else (entry - exit_price)
    costs = (entry + exit_price) * COST_PER_SIDE
    net_r = (gross - costs) / risk
    if net_r > 0 and outcome == "LOSS":
        outcome = "COST_ADJUSTED_WIN"
    elif net_r <= 0 and outcome == "WIN":
        outcome = "COST_ADJUSTED_LOSS"
    return {
        "signal_time": datetime.fromtimestamp(rows[signal_index]["close_time"]/1000, timezone.utc).isoformat(),
        "entry_time": datetime.fromtimestamp(rows[signal_index+1]["open_time"]/1000, timezone.utc).isoformat(),
        "direction": direction, "entry": entry, "stop": stop, "target": target,
        "exit": exit_price, "outcome": outcome, "net_r": round(net_r, 5),
        "bars_held": min(last_index, j if 'j' in locals() else last_index) - signal_index,
        "entry_reference_at_signal": entry_ref,
    }


def metrics(trades: list[dict]) -> dict:
    if not trades:
        return {"trades": 0, "win_rate_pct": None, "net_r": 0,
                "profit_factor": None, "expectancy_r": None, "max_drawdown_r": 0,
                "positive_months": 0, "months_observed": 0}
    vals = [t["net_r"] for t in trades]
    wins = sum(v for v in vals if v > 0)
    losses = -sum(v for v in vals if v < 0)
    equity = peak = dd = 0.0
    for v in vals:
        equity += v
        peak = max(peak, equity)
        dd = max(dd, peak - equity)
    monthly = defaultdict(float)
    for t in trades:
        month = t["signal_time"][:7]
        monthly[month] += t["net_r"]
    return {
        "trades": len(vals),
        "win_rate_pct": round(100 * sum(v > 0 for v in vals) / len(vals), 2),
        "net_r": round(sum(vals), 4),
        "profit_factor": round(wins / losses, 4) if losses else (None if wins == 0 else "inf"),
        "expectancy_r": round(sum(vals) / len(vals), 5),
        "max_drawdown_r": round(dd, 4),
        "positive_months": sum(v > 0 for v in monthly.values()),
        "months_observed": len(monthly),
        "monthly_net_r": {k: round(v, 4) for k, v in sorted(monthly.items())},
    }


def replay(symbol: str, rows: list[dict]) -> dict:
    trades = []
    rejected = defaultdict(int)
    execution_rejections = defaultdict(int)
    candidate_signals = 0
    last_trade_exit = -1
    # Precompute closed higher-timeframe bars once; use as-of indices to avoid
    # quadratic re-aggregation during chronological replay.
    end_time = rows[-1]["close_time"]
    series = {
        "M5": rows,
        "M15": aggregate(rows, 15, end_time),
        "H1": aggregate(rows, 60, end_time),
        "H4": aggregate(rows, 240, end_time),
    }
    close_times = {tf: [r["close_time"] for r in values]
                   for tf, values in series.items()}
    warmup = 40 * 48  # 40 H4 bars
    for i in range(warmup, len(rows) - 2):
        if i <= last_trade_exit:
            continue
        asof = rows[i]["close_time"]
        data = {}
        for tf, values in series.items():
            end = i + 1 if tf == "M5" else bisect_right(close_times[tf], asof)
            selected = values[max(0, end - LOOKBACK_BARS[tf]):end]
            data[tf] = [
                {"open_time": r["close_time"], "open": r["open"],
                 "high": r["high"], "low": r["low"], "close": r["close"]}
                for r in selected
            ]
        result = analyze_trader_sequence(data)
        status = result.get("status", "UNKNOWN")
        if status != "CANDIDATE_PAPER_SIGNAL":
            rejected[result.get("reason", status)] += 1
            continue
        candidate_signals += 1
        next_open = rows[i + 1]["open"]
        stop = float(result["structural_stop"])
        risk = next_open - stop if result["direction"] == "BUY" else stop - next_open
        if risk <= 0 or not math.isfinite(risk):
            execution_rejections["next_bar_open_invalidates_structural_risk"] += 1
            continue
        trade = evaluate_trade(rows, i, result["direction"], stop,
                               float(result["opposing_liquidity_target_proxy"]),
                               float(result["entry_reference"]))
        if trade is not None:
            trades.append(trade)
            last_trade_exit = min(len(rows)-1, i + trade["bars_held"])
        else:
            execution_rejections["trade_evaluation_returned_no_result"] += 1
    return {
        "symbol": symbol, "source": "Coinbase Exchange Spot public candles",
        "timeframe": "M5 execution; M15/H1/H4 resampled from closed M5 bars",
        "bars": len(rows),
        "start_utc": datetime.fromtimestamp(rows[0]["open_time"]/1000, timezone.utc).isoformat(),
        "end_utc": datetime.fromtimestamp(rows[-1]["close_time"]/1000, timezone.utc).isoformat(),
        "cost_assumption_each_side": COST_PER_SIDE,
        "max_holding_hours": 24,
        "candidate_signals_before_execution": candidate_signals,
        "execution_rejections": dict(execution_rejections),
        "metrics": metrics(trades),
        "rejection_reasons_top": sorted(
            ({"reason": k, "count": v} for k, v in rejected.items()),
            key=lambda x: x["count"], reverse=True)[:12],
        "trades": trades,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=60)
    parser.add_argument("--symbols", nargs="+", default=["BTC-USD", "ETH-USD"])
    parser.add_argument("--output", default="sequence_replay_results.json")
    args = parser.parse_args()
    if args.days < 30 or args.days > 180:
        raise SystemExit("--days must be between 30 and 180")
    results = []
    for symbol in args.symbols:
        rows = fetch_klines(symbol, args.days)
        if len(rows) < 40 * 48 + 100:
            raise RuntimeError(f"Insufficient historical data for {symbol}: {len(rows)} bars")
        results.append(replay(symbol, rows))
    payload = {
        "method": "chronological bar replay; next-bar-open entry; stop-first intrabar ambiguity",
        "limitations": [
            "Spot only; no futures funding or leverage.",
            "Fees/slippage are fixed assumptions, not historical broker fills.",
            "No spread/order-book/latency simulation.",
            "Detector's opposing-liquidity target remains a swing-range proxy.",
            "A single 60-day sample is not out-of-sample proof.",
        ],
        "results": results,
    }
    Path(args.output).write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps({"output": args.output, "symbols": [
        {"symbol": r["symbol"], **r["metrics"]} for r in results
    ]}, indent=2))


if __name__ == "__main__":
    main()
