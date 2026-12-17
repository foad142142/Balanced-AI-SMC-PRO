"""Download public BTC/ETH candles and produce research-only backtest reports.

Invoked by the public-backtest GitHub Actions workflow.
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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=1000, help="closed candles per market/timeframe (35-1000)")
    parser.add_argument("--fee-rate", type=float, default=0.0005, help="fee per side; default 5 bps")
    parser.add_argument("--output", default="reports/public_backtests", help="output directory")
    args = parser.parse_args()
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    for symbol in ("BTCUSDT", "ETHUSDT"):
        for frame, interval in FRAMES.items():
            candles = fetch_klines(symbol, interval, args.limit)
            report = run_backtest(candles, timeframe=frame, fee_rate=args.fee_rate)
            report["market"] = symbol
            report["data_source"] = "Binance Spot public market-data endpoint"
            report["candle_count"] = len(candles)
            report["first_open_time_ms"] = candles[0]["open_time"]
            report["last_open_time_ms"] = candles[-1]["open_time"]
            filename = f"{symbol}_{frame}.json"
            (out / filename).write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
            print(f"{symbol} {frame}: {len(candles)} candles, "
                  f"{report['summary']['trade_count']} trades, "
                  f"net R={report['summary']['net_r']:.3f}, "
                  f"PF={report['summary']['profit_factor']}")


if __name__ == "__main__":
    main()
