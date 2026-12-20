"""Single-run five-fold validation of the independent proof engine on public BTC/ETH/SOL candles."""
from __future__ import annotations
import argparse, hashlib, json, os
from bisect import bisect_right
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from balanced_smc.proof_engine import Candle, analyze, ema
from balanced_smc.public_data import fetch_klines_history
from balanced_smc.robustness import audit_candidate

def bias_at(rows, close_times, e9, e21, decision_ms):
    idx=bisect_right(close_times,decision_ms)-1
    if idx < 20: return "neutral"
    if e9[idx] is None or e21[idx] is None: return "neutral"
    if e9[idx] > e21[idx] and rows[idx]["close"] > e9[idx]: return "bullish"
    if e9[idx] < e21[idx] and rows[idx]["close"] < e9[idx]: return "bearish"
    return "neutral"

def backtest_fold(m15,h1,h4,start,end,slippage_bps,fee_rate=.0005,spread_bps=2.0):
    h1_close=[int(x["open_time"])+3600000 for x in h1]
    h4_close=[int(x["open_time"])+14400000 for x in h4]
    h1c=[float(x["close"]) for x in h1]; h4c=[float(x["close"]) for x in h4]
    h1e9,h1e21=ema(h1c,9),ema(h1c,21)
    h4e9,h4e21=ema(h4c,9),ema(h4c,21)
    trades=[]; i=start+60
    while i < end-1:
        decision_ms=int(m15[i]["open_time"])+900000
        b1=bias_at(h1,h1_close,h1e9,h1e21,decision_ms)
        b4=bias_at(h4,h4_close,h4e9,h4e21,decision_ms)
        bias=b1 if b1==b4 else "neutral"
        hist=[Candle.from_mapping(x) for x in m15[max(0,i-80):i+1]]
        signal=analyze(hist,htf_bias=bias,min_score=81)
        if signal["decision"] not in ("BUY","SELL"):
            i+=1; continue
        side=signal["decision"]; entry_i=i+1; entry=float(m15[entry_i]["open"])
        stop=float(signal["stop_loss"])
        if (side=="BUY" and entry<=stop) or (side=="SELL" and entry>=stop):
            i+=1; continue
        risk=entry-stop if side=="BUY" else stop-entry
        target=entry+2*risk if side=="BUY" else entry-2*risk
        exit_i=end-1; exit_price=float(m15[exit_i]["close"]); reason="end_of_fold"
        for j in range(entry_i,end):
            c=m15[j]
            if (side=="BUY" and c["open"]<=stop) or (side=="SELL" and c["open"]>=stop):
                exit_i=j; exit_price=float(c["open"]); reason="stop_gap"; break
            stop_hit=c["low"]<=stop if side=="BUY" else c["high"]>=stop
            target_hit=c["high"]>=target if side=="BUY" else c["low"]<=target
            if stop_hit:
                exit_i=j; exit_price=stop; reason="stop_loss"; break
            if target_hit:
                exit_i=j; exit_price=target; reason="take_profit"; break
        gross=(exit_price-entry)/risk if side=="BUY" else (entry-exit_price)/risk
        per_side=fee_rate+(spread_bps+slippage_bps)/10000.0
        net=gross-per_side*(abs(entry)+abs(exit_price))/risk
        trades.append({"side":side,"net_r":net,"gross_r":gross,"entry":entry,
                       "exit":exit_price,"stop_loss":stop,"take_profit":target,
                       "signal_time_ms":decision_ms,"exit_reason":reason,
                       "score":signal["score"],"htf_bias":bias})
        i=exit_i+1
    return trades

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--limit",type=int,default=10000)
    p.add_argument("--folds",type=int,default=5)
    p.add_argument("--min-trades",type=int,default=30)
    p.add_argument("--output",default="reports/proof_engine_audit")
    a=p.parse_args()
    if a.limit < a.folds*300 or a.folds<3: p.error("need >=300 M15 candles per fold and at least 3 folds")
    out=Path(a.output); out.mkdir(parents=True,exist_ok=True)
    reports=[]
    for symbol in ("BTCUSDT","ETHUSDT","SOLUSDT"):
        m15=fetch_klines_history(symbol,"15m",a.limit)
        h1=fetch_klines_history(symbol,"1h",max(35,(a.limit+3)//4))
        h4=fetch_klines_history(symbol,"4h",max(35,(a.limit+15)//16))
        raw=json.dumps({"m15":m15,"h1":h1,"h4":h4},sort_keys=True,separators=(",",":"),allow_nan=False).encode()
        data_hash=hashlib.sha256(raw).hexdigest()
        code=(Path(__file__).read_bytes()+ (ROOT/"balanced_smc/proof_engine.py").read_bytes())
        code_hash=hashlib.sha256(code).hexdigest()
        fold_size=len(m15)//a.folds
        fold_trades={"base":[],"stress":[]}; ranges=[]
        for f in range(a.folds):
            start=f*fold_size
            end=(f+1)*fold_size if f<a.folds-1 else len(m15)
            ranges.append({"fold":f+1,"start_ms":m15[start]["open_time"],
                           "end_ms":m15[end-1]["open_time"],"candles":end-start})
            for scenario,slip in (("base",2.0),("stress",10.0)):
                fold_trades[scenario].append(backtest_fold(
                    m15,h1,h4,start,end,slippage_bps=slip))
        audit=audit_candidate(fold_trades,min_trades=a.min_trades,min_positive_folds=3)
        report={"market":symbol,"timeframe":"M15","data_source":"Binance Spot public klines",
                "strategy":"independent_proof_engine_v1","minimum_score":81,
                "higher_timeframe_bias":"H1 and H4 EMA9/EMA21; both must agree; closed bars only",
                "target":"2R","folds":ranges,"dataset_sha256":data_hash,
                "code_sha256":code_hash,"github_commit":os.getenv("GITHUB_SHA"),
                "cost_model":{"fee_per_side_bps":5,"spread_per_side_bps":2,
                              "base_slippage_per_side_bps":2,"stress_slippage_per_side_bps":10},
                "audit":audit,
                "limitations":["Research only; no orders or production promotion.",
                    "Spot candles are not LBank Futures execution data; funding is excluded.",
                    "Fixed spread/slippage assumptions; OHLC stop-first tie handling.",
                    "M15 entries use H1/H4 directional bias; no M5 entry trigger.",
                    "Five chronological folds start flat; prior bars are used only for warmup and HTF context."]}
        path=out/f"{symbol}_PROOF_ENGINE.json"
        path.write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf-8")
        reports.append(report)
        b=audit["base"]["aggregate"]; s=audit["stress"]["aggregate"]
        print(f"{symbol}: base trades={b['trade_count']} net={b['net_r']:.3f}R PF={b['profit_factor']} folds={audit['base']['positive_folds']}/{a.folds}; stress net={s['net_r']:.3f}R PF={s['profit_factor']} folds={audit['stress']['positive_folds']}/{a.folds}; eligible={audit['eligible']}")
    summary={"run_type":"single non-duplicated independent-engine audit","results":[
        {"market":r["market"],"eligible":r["audit"]["eligible"],
         "base":r["audit"]["base"]["aggregate"],"stress":r["audit"]["stress"]["aggregate"]}
        for r in reports],"eligible_markets":[r["market"] for r in reports if r["audit"]["eligible"]]}
    (out/"SUMMARY.json").write_text(json.dumps(summary,indent=2,allow_nan=False),encoding="utf-8")
    print("ELIGIBLE MARKETS:",summary["eligible_markets"] or "NONE")

if __name__=="__main__": main()
