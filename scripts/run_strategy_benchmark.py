"""Compare six strategies on shared M15 data with chronological train/OOS split.

The untouched OOS segment is the selection basis. No live trading is performed.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from balanced_smc.public_data import fetch_klines_history
from balanced_smc.strategy_benchmark import compare_strategies


def summarize(trades: list[dict]) -> dict:
    wins = [trade for trade in trades if trade["net_r"] > 0]
    losses = [trade for trade in trades if trade["net_r"] < 0]
    gross_win = sum(trade["net_r"] for trade in wins)
    gross_loss = -sum(trade["net_r"] for trade in losses)
    equity = peak = drawdown = 0.0
    for trade in trades:
        equity += trade["net_r"]
        peak = max(peak, equity)
        drawdown = max(drawdown, peak - equity)
    count = len(trades)
    return {
        "trade_count": count,
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": 100 * len(wins) / count if count else 0.0,
        "net_r": sum(trade["net_r"] for trade in trades),
        "expectancy_r": sum(trade["net_r"] for trade in trades) / count if count else 0.0,
        "profit_factor": gross_win / gross_loss if gross_loss else ("Infinity" if gross_win else None),
        "max_drawdown_r": drawdown,
    }


def _pf_gt_one(value) -> bool:
    return isinstance(value, (int, float)) and value > 1.0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=10000)
    parser.add_argument("--fee-rate", type=float, default=0.0005)
    parser.add_argument("--slippage-bps", type=float, default=2.0)
    parser.add_argument("--min-oos-trades", type=int, default=30)
    parser.add_argument("--output", default="reports/strategy_benchmark")
    args = parser.parse_args()
    if args.limit < 500 or args.min_oos_trades < 1:
        parser.error("--limit must be >=500 and --min-oos-trades must be >=1")

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    for symbol in ("BTCUSDT", "ETHUSDT", "SOLUSDT"):
        candles = fetch_klines_history(symbol, "15m", args.limit)
        split = int(len(candles) * 0.60)
        if split < 100 or len(candles) - split < 100:
            raise RuntimeError(f"Insufficient data for chronological split: {symbol}")

        report = compare_strategies(
            candles, fee_rate=args.fee_rate,
            slippage_bps_per_side=args.slippage_bps,
        )
        eligible = []
        for item in report["results"]:
            trades = item["trades"]
            # Trades crossing the split are excluded from both samples.
            train = [trade for trade in trades if trade["exit_index"] < split]
            oos = [trade for trade in trades if trade["entry_index"] >= split]
            boundary = sum(
                trade["entry_index"] < split <= trade["exit_index"]
                for trade in trades
            )
            item["train_60pct"] = summarize(train)
            item["untouched_oos_40pct"] = summarize(oos)
            item["boundary_trades_excluded"] = boundary
            oos_summary = item["untouched_oos_40pct"]
            item["oos_eligible"] = (
                oos_summary["trade_count"] >= args.min_oos_trades
                and oos_summary["net_r"] > 0
                and _pf_gt_one(oos_summary["profit_factor"])
            )
            if item["oos_eligible"]:
                eligible.append(item["strategy"])

        # Rank strictly by OOS net R, never by full-period or training results.
        report["results"].sort(
            key=lambda item: (
                item["untouched_oos_40pct"]["net_r"],
                item["untouched_oos_40pct"]["profit_factor"]
                if isinstance(item["untouched_oos_40pct"]["profit_factor"], (int, float))
                else 0.0,
            ),
            reverse=True,
        )
        report.update({
            "market": symbol,
            "timeframe": "M15",
            "data_source": "Binance Spot public klines",
            "candle_count": len(candles),
            "train_fraction": 0.60,
            "oos_fraction": 0.40,
            "split_index": split,
            "first_open_time_ms": candles[0]["open_time"],
            "last_open_time_ms": candles[-1]["open_time"],
            "cost_model": {
                "fee_rate_per_side": args.fee_rate,
                "slippage_bps_per_side": args.slippage_bps,
            },
            "minimum_oos_trades_for_eligibility": args.min_oos_trades,
            "eligible_oos_candidates": eligible,
            "selection_rule": (
                "Eligibility requires untouched OOS net R > 0, PF > 1, and "
                "minimum trade count. Rank by OOS net R; do not select a "
                "strategy from in-sample performance alone."
            ),
            "limitations": [
                "Crypto spot only; no Forex or LBank execution data.",
                "OHLC approximation; no variable spread, funding, partial fills or market impact.",
                "A single chronological split is preliminary, not proof of robustness.",
            ],
        })
        path = output / f"{symbol}_M15_STRATEGY_COMPARISON.json"
        path.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
        print(f"\n{symbol} M15 ({len(candles)} candles; split={split})")
        for rank, item in enumerate(report["results"], 1):
            summary = item["untouched_oos_40pct"]
            print(
                f"{rank}. {item['strategy']}: OOS trades={summary['trade_count']} "
                f"WR={summary['win_rate_pct']:.1f}% net={summary['net_r']:.3f}R "
                f"PF={summary['profit_factor']} DD={summary['max_drawdown_r']:.3f}R "
                f"eligible={item['oos_eligible']}"
            )
        if not eligible:
            print("NO QUALIFIED STRATEGY: no candidate passed all OOS criteria.")


if __name__ == "__main__":
    main()
