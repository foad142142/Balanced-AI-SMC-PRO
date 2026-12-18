"""Chronological holdout validation for signal thresholds and exit modes.

The final 30% of each downloaded series is untouched by in-sample evaluation.
All indicators are recomputed from candles available up to each signal bar.
Research only; no exchange orders are submitted.
The report is an exploratory holdout check, not a production approval.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from balanced_smc.backtest import run_backtest
from balanced_smc.public_data import fetch_klines

FRAMES = {"M5": "5m", "M15": "15m", "H1": "1h", "H4": "4h"}
THRESHOLDS = (80, 85, 90)
EXIT_MODES = ("fixed", "reversal_guarded")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=1000)
    parser.add_argument("--fee-rate", type=float, default=0.0005)
    parser.add_argument("--train-fraction", type=float, default=0.70)
    parser.add_argument("--output", default="reports/out_of_sample")
    args = parser.parse_args()
    if not 0.5 <= args.train_fraction <= 0.9:
        raise ValueError("train-fraction must be between 0.5 and 0.9")
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    results = []
    for symbol in ("BTCUSDT", "ETHUSDT"):
        for frame, interval in FRAMES.items():
            candles = fetch_klines(symbol, interval, args.limit)
            split = int(len(candles) * args.train_fraction)
            if split < 100 or len(candles) - split < 100:
                raise ValueError(f"Insufficient candles for chronological holdout: {symbol} {frame}")
            for threshold in THRESHOLDS:
                for exit_mode in EXIT_MODES:
                    report = run_backtest(
                        candles, timeframe=frame, minimum_score=threshold,
                        fee_rate=args.fee_rate, exit_mode=exit_mode,
                        reversal_min_adverse_r=0.5, start_index=split,
                    )
                    summary = report["summary"]
                    results.append({
                        "market": symbol, "timeframe": frame,
                        "threshold": threshold, "exit_mode": exit_mode,
                        "train_candles": split,
                        "holdout_candles": len(candles) - split,
                        "holdout_start_open_time_ms": candles[split]["open_time"],
                        "summary": summary,
                        "trades": report["trades"],
                    })
                    print(
                        f"{symbol} {frame} score>={threshold} {exit_mode}: "
                        f"n={summary['trade_count']} netR={summary['net_r']:.3f} "
                        f"PF={summary['profit_factor']} DD={summary['max_drawdown_r']:.3f}"
                    )
    payload = {
        "method": "chronological single holdout",
        "train_fraction": args.train_fraction,
        "thresholds": list(THRESHOLDS),
        "exit_modes": list(EXIT_MODES),
        "fee_rate_per_side": args.fee_rate,
        "data_source": "Binance Spot public OHLCV",
        "limitations": [
            "Only the final chronological holdout segment is scored; no random shuffling.",
            "Small holdout trade counts make results exploratory, not statistically conclusive.",
            "Spread, funding, market impact and partial fills are not modeled.",
            "Thresholds are compared without selecting or deploying a winner automatically.",
        ],
        "results": results,
    }
    (out / "chronological_holdout.json").write_text(
        json.dumps(payload, indent=2, allow_nan=False), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
