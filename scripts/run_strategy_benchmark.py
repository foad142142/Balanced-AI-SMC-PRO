"""Compare five strategies on shared M15 data with chronological train/OOS split."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from balanced_smc.public_data import fetch_klines_history
from balanced_smc.strategy_benchmark import compare_strategies


def summarize(trades):
    wins=[t for t in trades if t["net_r"]>0]
    losses=[t for t in trades if t["net_r"]<0]
    gross_win=sum(t["net_r"] for t in wins)
    gross_loss=-sum(t["net_r"] for t in losses)
    equity=peak=dd=0.0
    for t in trades:
        equity+=t["net_r"]; peak=max(peak,equity); dd=max(dd,peak-equity)
    n=len(trades)
    return {"trade_count":n,"wins":len(wins),"losses":len(losses),
            "win_rate_pct":100*len(wins)/n if n else 0.0,
            "net_r":sum(t["net_r"] for t in trades),
            "expectancy_r":sum(t["net_r"] for t in trades)/n if n else 0.0,
            "profit_factor":gross_win/gross_loss if gross_loss else ("Infinity" if gross_win else None),
            "max_drawdown_r":dd}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--limit",type=int,default=10000)
    p.add_argument("--fee-rate",type=float,default=.0005)
    p.add_argument("--slippage-bps",type=float,default=2.0)
    p.add_argument("--output",default="reports/strategy_benchmark")
    args=p.parse_args()
    out=Path(args.output); out.mkdir(parents=True,exist_ok=True)
    for symbol in ("BTCUSDT","ETHUSDT","SOLUSDT"):
        candles=fetch_klines_history(symbol,"15m",args.limit)
        report=compare_strategies(candles,fee_rate=args.fee_rate,
                                  slippage_bps_per_side=args.slippage_bps)
        split=int(len(candles)*.60)
        for item in report["results"]:
            trades=item["trades"]
            train=[t for t in trades if t["exit_index"]<split]
            oos=[t for t in trades if t["entry_index"]>=split]
            boundary=sum(t["entry_index"]<split<=t["exit_index"] for t in trades)
            item["train_60pct"]=summarize(train)
            item["untouched_oos_40pct"]=summarize(oos)
            item["boundary_trades_excluded"]=boundary
        report.update({"market":symbol,"timeframe":"M15","data_source":"Binance Spot public klines",
                       "candle_count":len(candles),"train_fraction":.60,"oos_fraction":.40,
                       "split_index":split,"first_open_time_ms":candles[0]["open_time"],
                       "last_open_time_ms":candles[-1]["open_time"],
                       "cost_model":{"fee_rate_per_side":args.fee_rate,
                                     "slippage_bps_per_side":args.slippage_bps},
                       "selection_rule":"Do not select by training results; compare untouched OOS net R, PF, drawdown and sample size."})
        path=out/f"{symbol}_M15_STRATEGY_COMPARISON.json"
        path.write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf-8")
        print(f"\\n{symbol} M15 ({len(candles)} candles; split={split})")
        for item in report["results"]:
            s=item["untouched_oos_40pct"]
            print(f"{item['strategy']}: OOS trades={s['trade_count']} WR={s['win_rate_pct']:.1f}% "
                  f"net={s['net_r']:.3f}R PF={s['profit_factor']} DD={s['max_drawdown_r']:.3f}R")

if __name__=="__main__": main()
