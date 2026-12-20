"""Five-fold walk-forward and cost-sensitivity audit; research only."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from balanced_smc.public_data import fetch_klines_history
from balanced_smc.robustness import audit_candidate
from balanced_smc.strategy_benchmark import STRATEGIES, run_candidate_backtest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=10000)
    parser.add_argument("--folds", type=int, default=5)
    parser.add_argument("--fee-rate", type=float, default=0.0005)
    parser.add_argument("--base-slippage-bps", type=float, default=2.0)
    parser.add_argument("--stress-slippage-bps", type=float, default=10.0)
    parser.add_argument("--min-trades", type=int, default=30)
    parser.add_argument("--min-positive-folds", type=int, default=3)
    parser.add_argument("--max-drawdown-r", type=float, default=10.0)
    parser.add_argument("--output", default="reports/robustness_audit")
    args = parser.parse_args()
    if args.folds < 3 or args.limit < args.folds * 200:
        parser.error("--folds must be >=3 and --limit must provide at least 200 candles per fold")
    if args.stress_slippage_bps < args.base_slippage_bps:
        parser.error("stress slippage must be >= base slippage")
    if args.max_drawdown_r <= 0:
        parser.error("--max-drawdown-r must be positive")

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    for symbol in ("BTCUSDT", "ETHUSDT", "SOLUSDT"):
        candles = fetch_klines_history(symbol, "15m", args.limit)
        fold_size = len(candles) // args.folds
        per_strategy = {name: {"base": [], "stress": []} for name in STRATEGIES}
        fold_ranges = []
        for fold_index in range(args.folds):
            start = fold_index * fold_size
            end = (fold_index + 1) * fold_size if fold_index < args.folds - 1 else len(candles)
            fold = candles[start:end]
            if len(fold) <= 60:
                raise RuntimeError(f"Fold {fold_index + 1} too short for {symbol}")
            fold_ranges.append({
                "fold": fold_index + 1,
                "start_open_time_ms": fold[0]["open_time"],
                "end_open_time_ms": fold[-1]["open_time"],
                "candles": len(fold),
            })
            for name in STRATEGIES:
                for scenario, slippage in (
                    ("base", args.base_slippage_bps),
                    ("stress", args.stress_slippage_bps),
                ):
                    report = run_candidate_backtest(
                        fold, name, fee_rate=args.fee_rate,
                        slippage_bps_per_side=slippage, warmup=60,
                    )
                    per_strategy[name][scenario].append(report["trades"])

        candidates = []
        for name, scenarios in per_strategy.items():
            audit = audit_candidate(
                scenarios, min_trades=args.min_trades,
                min_positive_folds=args.min_positive_folds,
                max_drawdown_r=args.max_drawdown_r,
            )
            candidates.append({"strategy": name, **audit})
        candidates.sort(
            key=lambda item: (
                item["eligible"],
                item["base"]["aggregate"]["net_r"],
                item["base"]["aggregate"]["profit_factor"]
                if isinstance(item["base"]["aggregate"]["profit_factor"], (int, float)) else 0,
            ),
            reverse=True,
        )
        report = {
            "market": symbol,
            "timeframe": "M15",
            "data_source": "Binance Spot public klines",
            "candle_count": len(candles),
            "fold_count": args.folds,
            "folds": fold_ranges,
            "cost_model": {
                "fee_rate_per_side": args.fee_rate,
                "base_slippage_bps_per_side": args.base_slippage_bps,
                "stress_slippage_bps_per_side": args.stress_slippage_bps,
            },
            "minimum_trade_count": args.min_trades,
            "minimum_positive_folds": args.min_positive_folds,
            "maximum_drawdown_r": args.max_drawdown_r,
            "eligible_candidates": [x["strategy"] for x in candidates if x["eligible"]],
            "results": candidates,
            "limitations": [
                "Research-only; no live orders or production strategy changes.",
                "Five chronological folds are evaluation windows, not a trained model.",
                "Each fold starts flat and excludes its first 60 candles as indicator warmup.",
                "OHLC approximation; spread dynamics, market impact, partial fills and funding are excluded.",
                "Binance Spot only; no LBank Futures or Forex validation.",
                "Drawdown ceiling is a configurable research promotion guard, not a live risk limit.",
            ],
        }
        path = output / f"{symbol}_M15_ROBUSTNESS.json"
        path.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
        print(f"\n{symbol} M15 walk-forward audit")
        for item in candidates:
            base = item["base"]["aggregate"]
            stress = item["stress"]["aggregate"]
            checks = item["eligibility_checks"]
            print(
                f"{item['strategy']}: trades={base['trade_count']} "
                f"base net={base['net_r']:.2f}R PF={base['profit_factor']} "
                f"DD={base['max_drawdown_r']:.2f}R folds={item['base']['positive_folds']}/{args.folds}; "
                f"stress net={stress['net_r']:.2f}R PF={stress['profit_factor']} "
                f"DD={stress['max_drawdown_r']:.2f}R folds={item['stress']['positive_folds']}/{args.folds}; "
                f"eligible={item['eligible']} checks={checks}"
            )
        if not report["eligible_candidates"]:
            print("NO ROBUST CANDIDATE: keep paper-only; do not promote a strategy.")

    print("\nAudit complete. No production strategy or live execution was changed.")


if __name__ == "__main__":
    main()
