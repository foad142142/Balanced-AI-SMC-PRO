"""Download 90-day-capable public candles and run hierarchical BTC/ETH MTF research."""
from __future__ import annotations
import argparse, json, math
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from balanced_smc.public_data import fetch_klines_history
from balanced_smc.mtf_backtest import run_hierarchical_backtest

FRAMES = {"M5":"5m", "M15":"15m", "H1":"1h", "H4":"4h"}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=25920,
                        help="M5 candles (25920 is approximately 90 days)")
    parser.add_argument("--fee-rate", type=float, default=0.0005)
    parser.add_argument("--slippage-bps-per-side", type=float, default=2.0)
    parser.add_argument("--output", default="reports/hierarchical_backtests")
    args = parser.parse_args()
    if not 35 <= args.limit <= 30000:
        parser.error("--limit must be between 35 and 30000 M5 candles")
    out = Path(args.output); out.mkdir(parents=True, exist_ok=True)
    # Fetch equivalent history on every timeframe so HTF context spans the
    # same period instead of silently truncating H1/M15 to the latest 1000 bars.
    frame_counts = {
        "M5": args.limit,
        "M15": math.ceil(args.limit / 3),
        "H1": math.ceil(args.limit / 12),
        "H4": math.ceil(args.limit / 48),
    }
    for symbol in ("BTCUSDT", "ETHUSDT"):
        data = {tf: fetch_klines_history(symbol, interval, frame_counts[tf])
                for tf, interval in FRAMES.items()}
        report = run_hierarchical_backtest(
            data, fee_rate=args.fee_rate,
            slippage_bps_per_side=args.slippage_bps_per_side)
        report.update({"market":symbol, "data_source":"Binance Spot public klines",
                       "candle_counts":{tf:len(rows) for tf,rows in data.items()},
                       "first_m5_open_time_ms":data["M5"][0]["open_time"],
                       "last_m5_open_time_ms":data["M5"][-1]["open_time"]})
        path = out / f"{symbol}_HIERARCHICAL_MTF.json"
        path.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
        s=report["summary"]
        print(f"{symbol}: {s['trade_count']} trades | WR {s['win_rate_pct']:.1f}% | "
              f"net {s['net_r']:.3f}R | PF {s['profit_factor']} | DD {s['max_drawdown_r']:.3f}R")

if __name__ == "__main__":
    main()
