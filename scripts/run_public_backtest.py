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
from balanced_smc.engine import analyze
from balanced_smc.public_data import fetch_klines

FRAMES = {"M5": "5m", "M15": "15m", "H1": "1h", "H4": "4h"}


def diagnose_signals(candles: list[dict], timeframe: str, warmup: int = 35) -> dict:
    """Measure score availability without changing the production threshold."""
    scores: list[int] = []
    directional = 0
    evidence_counts = {
        "bos": 0, "fvg": 0, "liquidity_sweep": 0,
        "displacement": 0, "range_expansion": 0,
    }
    best_evidence: list[str] = []
    for end in range(warmup, len(candles)):
        result = analyze(candles[:end + 1], timeframe=timeframe, minimum_score=0)
        scores.append(result.score)
        if result.direction in ("BUY", "SELL"):
            directional += 1
        evidence = result.reasons
        if any("structure break" in x for x in evidence): evidence_counts["bos"] += 1
        if any("FVG" in x for x in evidence): evidence_counts["fvg"] += 1
        if any("liquidity sweep" in x for x in evidence): evidence_counts["liquidity_sweep"] += 1
        if any("displacement candle" in x for x in evidence): evidence_counts["displacement"] += 1
        if any("Range expansion candle" in x for x in evidence): evidence_counts["range_expansion"] += 1
        if result.score == max(scores): best_evidence = evidence
    return {
        "evaluated_closed_candles": len(scores),
        "directional_setups": directional,
        "max_score": max(scores, default=0),
        "max_score_evidence": best_evidence,
        "evidence_occurrences": evidence_counts,
        "setups_at_score_60_plus": sum(1 for s in scores if s >= 60),
        "setups_at_score_70_plus": sum(1 for s in scores if s >= 70),
        "setups_at_score_80_plus": sum(1 for s in scores if s >= 80),
        "score_bands": {
            "0_19": sum(1 for s in scores if 0 <= s < 20),
            "20_39": sum(1 for s in scores if 20 <= s < 40),
            "40_59": sum(1 for s in scores if 40 <= s < 60),
            "60_79": sum(1 for s in scores if 60 <= s < 80),
            "80_100": sum(1 for s in scores if 80 <= s <= 100),
        },
    }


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
            report["signal_diagnostics"] = diagnose_signals(candles, frame)
            filename = f"{symbol}_{frame}.json"
            (out / filename).write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
            d = report["signal_diagnostics"]
            print(f"{symbol} {frame}: {len(candles)} candles, "
                  f"{report['summary']['trade_count']} trades, "
                  f"net R={report['summary']['net_r']:.3f}, "
                  f"PF={report['summary']['profit_factor']}, "
                  f"max score={d['max_score']}, score>=80={d['setups_at_score_80_plus']}")


if __name__ == "__main__":
    main()
