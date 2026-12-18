"""Download public BTC/ETH candles and produce research-only backtest reports.
# Re-run public historical validation whenever the signal engine changes.

Invoked by the public-backtest GitHub Actions workflow.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
from datetime import datetime, timedelta, timezone

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from balanced_smc.backtest import run_backtest
from balanced_smc.engine import analyze
from balanced_smc.public_data import fetch_klines_window

FRAMES = {"M5": "5m", "M15": "15m", "H1": "1h", "H4": "4h"}


def precompute_analyses(candles: list[dict], timeframe: str, warmup: int = 35):
    """Analyze each closed-candle prefix once and reuse it across scenarios."""
    results = [None] * len(candles)
    for end in range(warmup, len(candles)):
        results[end] = analyze(candles[:end + 1], timeframe=timeframe, minimum_score=80)
    return results


def diagnose_signals(candles: list[dict], timeframe: str, warmup: int = 35,
                     analysis_results=None) -> dict:
    """Measure score availability without changing the production threshold."""
    scores: list[int] = []
    directional = 0
    conflict_vetoes = 0
    evidence_counts = {
        "bos": 0, "fvg": 0, "liquidity_sweep": 0,
        "displacement": 0, "range_expansion": 0,
    }
    best_evidence: list[str] = []
    best_aligned: list[str] = []
    best_opposing: list[str] = []
    best_direction = "NONE"
    best_score = -1
    best_evidence_score = -1
    qualified_signals_at_80_plus = 0
    qualified_vetoes_at_80_plus = 0
    qualified_signal_components = {
        side: {"count": 0, "component_counts": {k: 0 for k in evidence_counts},
               "evidence_combinations": {}}
        for side in ("BUY", "SELL")
    }
    aligned_counts = {"BUY": {k: 0 for k in evidence_counts},
                      "SELL": {k: 0 for k in evidence_counts}}
    directional_cooccurrence = {
        "bullish_sweep": 0, "bearish_sweep": 0,
        "bullish_full_base": 0, "bearish_full_base": 0,
        "bullish_full_base_with_sweep": 0,
        "bearish_full_base_with_sweep": 0,
    }
    for end in range(warmup, len(candles)):
        window = candles[:end + 1]
        result = (analysis_results[end] if analysis_results is not None
                  else analyze(window, timeframe=timeframe, minimum_score=80))
        scores.append(result.score)
        if result.direction in ("BUY", "SELL"):
            directional += 1
        evidence = result.reasons
        has_conflict_veto = any("Conflicting opposite-side evidence" in x for x in evidence)
        conflict_vetoes += int(has_conflict_veto)
        if result.score >= 80:
            if result.signal in ("PAPER_BUY", "PAPER_SELL"):
                qualified_signals_at_80_plus += 1
                side = result.direction
                markers = {
                    "bos": "Bullish structure break" if side == "BUY" else "Bearish structure break",
                    "fvg": "Bullish three-candle FVG" if side == "BUY" else "Bearish three-candle FVG",
                    "liquidity_sweep": "Sell-side liquidity sweep" if side == "BUY" else "Buy-side liquidity sweep",
                    "displacement": "Bullish displacement candle" if side == "BUY" else "Bearish displacement candle",
                    "range_expansion": "Range expansion candle",
                }
                present = []
                for key, marker in markers.items():
                    aligned_item = any(item.startswith(marker) for item in evidence)
                    if key == "range_expansion":
                        aligned_item = aligned_item and (
                            (side == "BUY" and window[-1]["close"] > window[-1]["open"])
                            or (side == "SELL" and window[-1]["close"] < window[-1]["open"])
                        )
                    if aligned_item:
                        present.append(key)
                        qualified_signal_components[side]["component_counts"][key] += 1
                bucket = qualified_signal_components[side]
                bucket["count"] += 1
                combination = "+".join(present) if present else "none"
                bucket["evidence_combinations"][combination] = (
                    bucket["evidence_combinations"].get(combination, 0) + 1
                )
            elif has_conflict_veto:
                qualified_vetoes_at_80_plus += 1
        # Count raw directional co-occurrence independently of the winning side.
        # A qualifying 80+ score can use different evidence combinations:
        # BOS+FVG+sweep+displacement or BOS+FVG+sweep+range expansion each score 85.
        bull_base = (
            "Bullish structure break" in evidence
            and "Bullish three-candle FVG" in evidence
            and "Bullish displacement candle" in evidence
            and "Range expansion candle" in evidence
            and window[-1]["close"] > window[-1]["open"]
        )
        bear_base = (
            "Bearish structure break" in evidence
            and "Bearish three-candle FVG" in evidence
            and "Bearish displacement candle" in evidence
            and "Range expansion candle" in evidence
            and window[-1]["close"] < window[-1]["open"]
        )
        bull_sweep = any("Sell-side liquidity sweep" in x for x in evidence)
        bear_sweep = any("Buy-side liquidity sweep" in x for x in evidence)
        directional_cooccurrence["bullish_sweep"] += int(bull_sweep)
        directional_cooccurrence["bearish_sweep"] += int(bear_sweep)
        directional_cooccurrence["bullish_full_base"] += int(bull_base)
        directional_cooccurrence["bearish_full_base"] += int(bear_base)
        directional_cooccurrence["bullish_full_base_with_sweep"] += int(bull_base and bull_sweep)
        directional_cooccurrence["bearish_full_base_with_sweep"] += int(bear_base and bear_sweep)
        # Count evidence only when it supports the scored direction. The engine's
        # reasons list can contain bullish and bearish evidence simultaneously.
        if result.direction in ("BUY", "SELL"):
            aligned = []
            opposing = []
            for item in evidence:
                is_buy = item.startswith("Bullish") or item.startswith("Sell-side liquidity")
                is_sell = item.startswith("Bearish") or item.startswith("Buy-side liquidity")
                if item == "Range expansion candle":
                    is_buy = window[-1]["close"] > window[-1]["open"]
                    is_sell = window[-1]["close"] < window[-1]["open"]
                target = aligned if ((result.direction == "BUY" and is_buy) or
                                     (result.direction == "SELL" and is_sell)) else opposing
                if is_buy or is_sell:
                    target.append(item)
            if result.direction == "BUY":
                for key, marker in (("bos", "Bullish structure break"),
                                    ("fvg", "Bullish three-candle FVG"),
                                    ("liquidity_sweep", "Sell-side liquidity sweep"),
                                    ("displacement", "Bullish displacement candle"),
                                    ("range_expansion", "Range expansion candle")):
                    if any(item.startswith(marker) for item in evidence) and (key != "range_expansion" or window[-1]["close"] > window[-1]["open"]):
                        aligned_counts["BUY"][key] += 1
            else:
                for key, marker in (("bos", "Bearish structure break"),
                                    ("fvg", "Bearish three-candle FVG"),
                                    ("liquidity_sweep", "Buy-side liquidity sweep"),
                                    ("displacement", "Bearish displacement candle"),
                                    ("range_expansion", "Range expansion candle")):
                    if any(item.startswith(marker) for item in evidence) and (key != "range_expansion" or window[-1]["close"] < window[-1]["open"]):
                        aligned_counts["SELL"][key] += 1
            if result.score > best_score:
                best_score = result.score
                best_direction = result.direction
                best_aligned = aligned
                best_opposing = opposing
        if any("structure break" in x for x in evidence): evidence_counts["bos"] += 1
        if any("FVG" in x for x in evidence): evidence_counts["fvg"] += 1
        if any("liquidity sweep" in x for x in evidence): evidence_counts["liquidity_sweep"] += 1
        if any("displacement candle" in x for x in evidence): evidence_counts["displacement"] += 1
        if any("Range expansion candle" in x for x in evidence): evidence_counts["range_expansion"] += 1
        if result.score > best_evidence_score:
            best_evidence_score = result.score
            best_evidence = list(evidence)
    return {
        "evaluated_closed_candles": len(scores),
        "directional_setups": directional,
        "directional_candidates": directional,
        "qualified_signals_at_80_plus": qualified_signals_at_80_plus,
        "qualified_signal_components": qualified_signal_components,
        "qualified_vetoes_at_80_plus": qualified_vetoes_at_80_plus,
        "conflict_vetoes": conflict_vetoes,
        "max_score": max(scores, default=0),
        "max_score_evidence": best_evidence,
        "max_score_direction": best_direction,
        "max_score_aligned_evidence": best_aligned,
        "max_score_opposing_evidence": best_opposing,
        "aligned_evidence_occurrences": aligned_counts,
        "directional_cooccurrence": directional_cooccurrence,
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
    parser.add_argument("--days", type=int, default=30, help="shared UTC calendar window in days (7-180)")
    parser.add_argument("--fee-rate", type=float, default=0.0005, help="fee per side; default 5 bps")
    parser.add_argument("--symbol", choices=("BTCUSDT", "ETHUSDT"), help="run one market only")
    parser.add_argument("--timeframe", choices=tuple(FRAMES), help="run one timeframe only")
    parser.add_argument("--output", default="reports/public_backtests", help="output directory")
    args = parser.parse_args()
    if not 7 <= args.days <= 180:
        parser.error("--days must be between 7 and 180")
    now_utc = datetime.now(timezone.utc)
    end_utc = now_utc.replace(hour=0, minute=0, second=0, microsecond=0)
    start_utc = end_utc - timedelta(days=args.days)
    start_ms = int(start_utc.timestamp() * 1000)
    end_ms = int(end_utc.timestamp() * 1000) - 1
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    scenarios = {
        "both": None,
        "buy_only": {"BUY"},
        "sell_only": {"SELL"},
    }
    symbols = (args.symbol,) if args.symbol else ("BTCUSDT", "ETHUSDT")
    frames = {args.timeframe: FRAMES[args.timeframe]} if args.timeframe else FRAMES
    for symbol in symbols:
        for frame, interval in frames.items():
            candles = fetch_klines_window(symbol, interval, start_ms, end_ms)
            full_analyses = precompute_analyses(candles, frame)
            signal_diagnostics = diagnose_signals(candles, frame, analysis_results=full_analyses)
            for scenario, directions in scenarios.items():
                report = run_backtest(
                    candles, timeframe=frame, fee_rate=args.fee_rate,
                    allowed_directions=directions,
                    precomputed_results=full_analyses,
                )
                report["market"] = symbol
                report["data_source"] = "Binance Spot public market-data endpoint"
                report["candle_count"] = len(candles)
                report["requested_window_start_utc"] = start_utc.isoformat()
                report["requested_window_end_utc"] = end_utc.isoformat()
                report["actual_window_start_utc"] = datetime.fromtimestamp(candles[0]["open_time"] / 1000, timezone.utc).isoformat()
                report["actual_window_end_utc"] = datetime.fromtimestamp(candles[-1]["open_time"] / 1000, timezone.utc).isoformat()
                report["first_open_time_ms"] = candles[0]["open_time"]
                report["last_open_time_ms"] = candles[-1]["open_time"]
                report["research_scenario"] = scenario
                report["allowed_directions"] = sorted(directions) if directions else ["BUY", "SELL"]
                report["signal_diagnostics"] = signal_diagnostics
                filename = f"{symbol}_{frame}_{scenario}.json"
                (out / filename).write_text(
                    json.dumps(report, indent=2, allow_nan=False), encoding="utf-8"
                )
                summary = report["summary"]
                print(f"{symbol} {frame} {scenario}: "
                      f"{summary['trade_count']} trades, "
                      f"net R={summary['net_r']:.3f}, "
                      f"PF={summary['profit_factor']}, "
                      f"win rate={summary['win_rate_pct']:.1f}%")

            # Chronological holdout: no strategy tuning on the final 30% of candles.
            # The first 35 candles of the holdout slice are context only, so the
            # first evaluated signal is formed inside the holdout period.
            split_index = int(len(candles) * 0.70)
            periods = {
                "train_70": candles[:split_index],
                "holdout_30": candles[split_index - 35:],
            }
            for period_name, period_candles in periods.items():
                period_analyses = precompute_analyses(period_candles, frame)
                period_diagnostics = diagnose_signals(
                    period_candles, frame, analysis_results=period_analyses
                )
                for scenario, directions in scenarios.items():
                    report = run_backtest(
                        period_candles, timeframe=frame, fee_rate=args.fee_rate,
                        allowed_directions=directions,
                        precomputed_results=period_analyses,
                    )
                    report["market"] = symbol
                    report["data_source"] = "Binance Spot public market-data endpoint"
                    report["candle_count"] = len(period_candles)
                    report["requested_window_start_utc"] = start_utc.isoformat()
                    report["requested_window_end_utc"] = end_utc.isoformat()
                    report["actual_window_start_utc"] = datetime.fromtimestamp(period_candles[0]["open_time"] / 1000, timezone.utc).isoformat()
                    report["actual_window_end_utc"] = datetime.fromtimestamp(period_candles[-1]["open_time"] / 1000, timezone.utc).isoformat()
                    report["first_open_time_ms"] = period_candles[0]["open_time"]
                    report["last_open_time_ms"] = period_candles[-1]["open_time"]
                    report["research_scenario"] = scenario
                    report["allowed_directions"] = sorted(directions) if directions else ["BUY", "SELL"]
                    report["evaluation_period"] = period_name
                    report["signal_diagnostics"] = period_diagnostics
                    filename = f"{symbol}_{frame}_{period_name}_{scenario}.json"
                    (out / filename).write_text(
                        json.dumps(report, indent=2, allow_nan=False), encoding="utf-8"
                    )
                    summary = report["summary"]
                    print(f"{symbol} {frame} {period_name} {scenario}: "
                          f"{summary['trade_count']} trades, "
                          f"net R={summary['net_r']:.3f}, "
                          f"PF={summary['profit_factor']}, "
                          f"win rate={summary['win_rate_pct']:.1f}%")


if __name__ == "__main__":
    main()
