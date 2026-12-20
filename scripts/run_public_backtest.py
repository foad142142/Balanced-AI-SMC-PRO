"""Download public BTC/ETH candles and produce research-only backtest reports.
# Re-run public historical validation whenever the signal engine changes.
Invoked by the public-backtest GitHub Actions workflow.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from balanced_smc.backtest import run_backtest
from balanced_smc.engine import analyze
from balanced_smc.public_data import fetch_klines_range, fetch_lbank_funding_history
from balanced_smc.validation import apply_execution_costs, run_walk_forward

FRAMES = {"M5": "5m", "M15": "15m", "H1": "1h", "H4": "4h"}


def diagnose_signals(candles: list[dict], timeframe: str, warmup: int = 35) -> dict:
    """Measure score availability; directional bias is not itself a setup."""
    scores: list[int] = []
    directional_bias_candles = 0
    conflict_vetoes = 0
    qualified_signals_at_80_plus = 0
    qualified_vetoes_at_80_plus = 0
    for end in range(warmup, len(candles)):
        result = analyze(candles[:end + 1], timeframe=timeframe, minimum_score=0)
        scores.append(result.score)
        if result.direction in ("BUY", "SELL"):
            directional_bias_candles += 1
        has_conflict_veto = any("Conflicting opposite-side evidence" in x for x in result.reasons)
        conflict_vetoes += int(has_conflict_veto)
        if result.score >= 80:
            if result.signal in ("PAPER_BUY", "PAPER_SELL"):
                qualified_signals_at_80_plus += 1
            elif has_conflict_veto:
                qualified_vetoes_at_80_plus += 1
    bands = {
        "0_19": sum(0 <= s < 20 for s in scores),
        "20_39": sum(20 <= s < 40 for s in scores),
        "40_59": sum(40 <= s < 60 for s in scores),
        "60_79": sum(60 <= s < 80 for s in scores),
        "80_100": sum(80 <= s <= 100 for s in scores),
    }
    return {
        "evaluated_closed_candles": len(scores),
        "directional_bias_candles": directional_bias_candles,
        "qualified_signals_at_80_plus": qualified_signals_at_80_plus,
        "qualified_vetoes_at_80_plus": qualified_vetoes_at_80_plus,
        "conflict_vetoes": conflict_vetoes,
        "max_score": max(scores, default=0),
        "setups_at_score_80_plus": bands["80_100"],
        "score_bands": bands,
        "diagnostic_note": "Score-band counts are candle observations, not independent trades or statistically independent setups.",
    }


def _registry_command(db: Path, *args: str) -> dict:
    command = [sys.executable, "-m", "balanced_smc.research_registry",
               "--db", str(db), *args]
    completed = subprocess.run(command, cwd=ROOT, text=True,
                               capture_output=True, check=False)
    output = completed.stdout.strip().splitlines()
    if not output:
        raise RuntimeError("Research registry returned no decision: " + completed.stderr)
    try:
        decision = json.loads(output[-1])
    except json.JSONDecodeError as exc:
        raise RuntimeError("Research registry returned invalid output: " + completed.stdout) from exc
    if completed.returncode != 0:
        raise RuntimeError(f"Research registry blocked this run: {decision}")
    return decision


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=14,
                        help="same UTC calendar window for every symbol/timeframe (1-90)")
    parser.add_argument("--fee-rate", type=float, default=0.0005,
                        help="fee per side; default 5 bps")
    parser.add_argument("--spread-bps", type=float, default=2.0, help="modeled spread per side in basis points")
    parser.add_argument("--slippage-bps", type=float, default=2.0, help="modeled slippage per side in basis points")
    parser.add_argument("--funding-bps-per-8h", type=float, default=0.0, help="signed constant funding scenario per 8h; used only when historical funding is disabled")
    parser.add_argument("--funding-source", choices=("constant", "lbank"), default="constant", help="use constant scenario or timestamped LBank Linear Futures history; price candles remain Binance Spot proxies")
    parser.add_argument("--walk-forward-folds", type=int, default=3, help="chronological holdout folds (2-10)")
    parser.add_argument("--output", default="reports/public_backtests",
                        help="output directory")
    parser.add_argument("--registry-db", default=".research/research_runs.sqlite3",
                        help="persistent duplicate-run registry database")
    args = parser.parse_args()
    if not 1 <= args.days <= 90:
        parser.error("--days must be between 1 and 90")
    if not math.isfinite(args.fee_rate) or args.fee_rate < 0 or args.fee_rate >= 0.1:
        parser.error("--fee-rate must be finite and in [0, 0.1)")
    if any(not math.isfinite(x) or x < 0 for x in (args.spread_bps, args.slippage_bps)):
        parser.error("spread and slippage assumptions must be finite and non-negative")
    if not math.isfinite(args.funding_bps_per_8h):
        parser.error("--funding-bps-per-8h must be finite; signed rates are allowed")
    if not 2 <= args.walk_forward_folds <= 10:
        parser.error("--walk-forward-folds must be between 2 and 10")

    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    registry_db = Path(args.registry_db)
    manifest_dir = Path(".research/manifests")
    manifest_dir.mkdir(parents=True, exist_ok=True)
    git_commit = os.environ.get("BALANCED_CODE_COMMIT") or os.environ.get("GITHUB_SHA")
    if not git_commit:
        git_commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    strategy_sources = (
        "balanced_smc/engine.py", "balanced_smc/backtest.py",
        "balanced_smc/public_data.py", "balanced_smc/validation.py", "scripts/run_public_backtest.py",
    )
    source_blobs = [subprocess.check_output(
        ["git", "rev-parse", f"HEAD:{path}"], cwd=ROOT, text=True
    ).strip() for path in strategy_sources]
    code_commit = "strategy-source-sha256:" + hashlib.sha256(
        json.dumps(list(zip(strategy_sources, source_blobs)), separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    end_time_ms = int(time.time() * 1000)
    start_time_ms = end_time_ms - args.days * 86_400_000

    for symbol in ("BTCUSDT", "ETHUSDT"):
        for frame, interval in FRAMES.items():
            candles = fetch_klines_range(symbol, interval, start_time_ms, end_time_ms)
            funding_events = None
            if args.funding_source == "lbank":
                funding_events = fetch_lbank_funding_history(
                    symbol, int(candles[0]["open_time"]), int(candles[-1]["open_time"]))
            dataset_bytes = json.dumps({"candles": candles, "funding_events": funding_events}, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
            dataset_hash = hashlib.sha256(dataset_bytes).hexdigest()
            manifest = {
                "strategy": "balanced_smc_v1",
                "code_commit": code_commit,
                "market": "crypto_spot",
                "symbol": symbol,
                "timeframe": frame,
                "data_source": "binance_spot_public_klines+lbank_linear_funding" if funding_events is not None else "binance_spot_public_klines",
                "dataset_id": "sha256:" + dataset_hash,
                "date_start": str(candles[0]["open_time"]),
                "date_end": str(candles[-1]["open_time"]),
                "parameters": {"minimum_score": 80, "warmup": 35, "target_r": 2.0,
                               "window_days": args.days},
                "costs": {"fee_rate_per_side": args.fee_rate, "slippage_bps_per_side": args.slippage_bps,
                          "spread_bps_per_side": args.spread_bps, "funding_bps_per_8h": args.funding_bps_per_8h, "funding_source": args.funding_source},
                "protocol": "closed_candle_next_open_stop_first_costed_walk_forward_v1",
                "engine_version": code_commit,
                "metadata": {
                    "hypothesis": "The fixed SMC/price-action rules produce positive net expectancy after modeled fees.",
                    "git_commit": git_commit,
                    "acceptance_criteria": "Evaluate sample size, expectancy, profit factor, drawdown and out-of-sample robustness; insufficient evidence is NOT_EVALUABLE.",
                    "data_sha256": dataset_hash,
                },
            }
            manifest_path = manifest_dir / f"{symbol}_{frame}_{dataset_hash[:16]}.json"
            manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
            claim = _registry_command(registry_db, "preflight", str(manifest_path))
            report_path = out / f"{symbol}_{frame}_{dataset_hash[:16]}.json"
            if claim["decision"] == "REUSE":
                if not report_path.exists():
                    raise RuntimeError(f"Registry says REUSE for {symbol} {frame}, but cached report is missing. Refusing duplicate rerun.")
                print(f"{symbol} {frame}: REUSE experiment #{claim['experiment_id']} (no backtest rerun)")
                continue
            if claim["decision"] != "RUN_NEW":
                raise RuntimeError(f"Unexpected registry decision: {claim}")
            experiment_id = claim["experiment_id"]
            try:
                report = run_backtest(candles, timeframe=frame, fee_rate=args.fee_rate)
                report = apply_execution_costs(report, candles, spread_bps=args.spread_bps,
                    slippage_bps=args.slippage_bps, funding_bps_per_8h=args.funding_bps_per_8h,
                    fee_rate_per_side=args.fee_rate, funding_events=funding_events)
                report["walk_forward"] = run_walk_forward(candles, timeframe=frame,
                    folds=args.walk_forward_folds, fee_rate=args.fee_rate,
                    spread_bps=args.spread_bps, slippage_bps=args.slippage_bps,
                    funding_bps_per_8h=args.funding_bps_per_8h, funding_events=funding_events)
                report["market"] = symbol
                report["data_source"] = ("Binance Spot candles with LBank Linear Futures historical funding events (spot-price proxy; not LBank futures execution data)" if funding_events is not None else "Binance Spot public market-data endpoint")
                report["funding_events_count"] = len(funding_events) if funding_events is not None else 0
                report["candle_count"] = len(candles)
                report["first_open_time_ms"] = candles[0]["open_time"]
                report["last_open_time_ms"] = candles[-1]["open_time"]
                report["requested_window_days"] = args.days
                report["dataset_sha256"] = dataset_hash
                report["experiment_id"] = experiment_id
                report["experiment_fingerprint"] = claim["fingerprint"]
                report["signal_diagnostics"] = diagnose_signals(candles, frame)
                report_path.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
                _registry_command(registry_db, "finish", str(experiment_id),
                                  "--status", "PASSED", "--result", str(report_path))
                summary = report["summary"]
                diagnostics = report["signal_diagnostics"]
                print(f"{symbol} {frame}: NEW experiment #{experiment_id}, {len(candles)} candles, "
                      f"{summary['trade_count']} trades, net R={summary['net_r']:.3f}, "
                      f"PF={summary['profit_factor']}, score>=80 candles={diagnostics['setups_at_score_80_plus']}")
            except Exception as exc:
                _registry_command(registry_db, "finish", str(experiment_id),
                                  "--status", "FAILED", "--failure-note", str(exc))
                raise


if __name__ == "__main__":
    main()
