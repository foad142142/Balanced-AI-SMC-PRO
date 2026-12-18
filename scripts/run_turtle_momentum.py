"""Run slow Donchian momentum variants on multi-year public 4h candles."""
from __future__ import annotations
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from balanced_smc.public_data import fetch_klines_history
from balanced_smc.turtle_momentum import backtest_donchian_momentum


def stats(trades):
    wins=[t for t in trades if t["net_r"]>0]
    losses=[t for t in trades if t["net_r"]<0]
    gw=sum(t["net_r"] for t in wins)
    gl=-sum(t["net_r"] for t in losses)
    eq=peak=dd=0.0
    for t in trades:
        eq+=t["net_r"]; peak=max(peak,eq); dd=max(dd,peak-eq)
    n=len(trades)
    return {"trade_count":n,"wins":len(wins),"losses":len(losses),
            "win_rate_pct":100*len(wins)/n if n else 0.0,
            "net_r":sum(t["net_r"] for t in trades),
            "expectancy_r":sum(t["net_r"] for t in trades)/n if n else 0.0,
            "profit_factor":gw/gl if gl else ("Infinity" if gw else None),
            "max_drawdown_r":dd}


def main():
    out=ROOT/"reports"/"turtle_momentum_4h"
    out.mkdir(parents=True,exist_ok=True)
    all_reports=[]
    variants=[("slow_55d_20d",330,120),("medium_20d_10d",120,60)]
    for symbol in ("BTCUSDT","ETHUSDT","SOLUSDT"):
        candles=fetch_klines_history(symbol,"4h",10000)
        split=int(len(candles)*.60)
        variants_out=[]
        for name,entry,exit_ in variants:
            result=backtest_donchian_momentum(candles,entry_lookback=entry,exit_lookback=exit_)
            trades=result["trades"]
            train=[t for t in trades if t["exit_index"]<split]
            oos=[t for t in trades if t["entry_index"]>=split]
            boundary=sum(t["entry_index"]<split<=t["exit_index"] for t in trades)
            variants_out.append({"variant":name,"parameters":result["parameters"],
                                 "full_sample":result["summary"],
                                 "train_60pct":stats(train),
                                 "untouched_oos_40pct":stats(oos),
                                 "boundary_trades_excluded":boundary})
        report={"market":symbol,"timeframe":"4h","data_source":"Binance Spot public klines",
                "candle_count":len(candles),
                "first_open_time_ms":candles[0]["open_time"],
                "last_open_time_ms":candles[-1]["open_time"],
                "split_index":split,"train_fraction":.60,"oos_fraction":.40,
                "variants":variants_out,
                "selection_rule":"Choose only on untouched OOS net R, PF, drawdown and adequate trade count; no tuning on OOS."}
        (out/f"{symbol}_4H_TURTLE_MOMENTUM.json").write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf-8")
        all_reports.append(report)
        print(f"\\n{symbol}: {len(candles)} 4h candles")
        for item in variants_out:
            s=item["untouched_oos_40pct"]
            print(f"{item['variant']}: OOS n={s['trade_count']} WR={s['win_rate_pct']:.1f}% net={s['net_r']:.3f}R PF={s['profit_factor']} DD={s['max_drawdown_r']:.3f}R")
    print("Reports written to",out)


if __name__=="__main__":
    main()
