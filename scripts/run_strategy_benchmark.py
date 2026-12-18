"""Fetch identical public M15 candles and compare research strategy families."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from balanced_smc.public_data import fetch_klines_history
from balanced_smc.strategy_benchmark import compare_strategies


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--limit",type=int,default=3000)
    p.add_argument("--fee-rate",type=float,default=.0005)
    p.add_argument("--slippage-bps",type=float,default=2.0)
    p.add_argument("--output",default="reports/strategy_benchmark")
    args=p.parse_args()
    out=Path(args.output); out.mkdir(parents=True,exist_ok=True)
    for symbol in ("BTCUSDT","ETHUSDT"):
        candles=fetch_klines_history(symbol,"15m",args.limit)
        report=compare_strategies(candles,fee_rate=args.fee_rate,
                                  slippage_bps_per_side=args.slippage_bps)
        report.update({"market":symbol,"timeframe":"M15","data_source":"Binance Spot public klines",
                       "candle_count":len(candles),"first_open_time_ms":candles[0]["open_time"],
                       "last_open_time_ms":candles[-1]["open_time"]})
        path=out/f"{symbol}_M15_STRATEGY_COMPARISON.json"
        path.write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf-8")
        print(f"\\n{symbol} M15 ({len(candles)} candles)")
        for item in report["results"]:
            s=item["summary"]
            print(f"{item['strategy']}: trades={s['trade_count']} WR={s['win_rate_pct']:.1f}% "
                  f"net={s['net_r']:.3f}R PF={s['profit_factor']} DD={s['max_drawdown_r']:.3f}R")

if __name__=="__main__": main()
