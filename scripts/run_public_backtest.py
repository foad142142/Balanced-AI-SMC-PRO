"""Download public BTC/ETH candles and produce research-only backtest reports.
# Re-run public historical validation whenever the signal engine changes.

Invoked by the public-backtest GitHub Actions workflow.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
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
        result = analyze(window, timeframe=timeframe, minimum_score=0)
        scores.append(result.score)
        if result.direction in ("BUY", "SELL"):
            directional += 1
        evidence = result.reasons
        has_conflict_veto = any("Conflicting opposite-side evidence" in x for x in evidence)
        conflict_vetoes += int(has_conflict_veto)
        if result.score >= 80:
            if result.signal in ("PAPER_BUY", "PAPER_SELL"):
                qualified_signals_at_80_plus += 1
            elif has_conflict_veto:
                qualified_vetoes_at_80_plus += 1
        # Count raw directional co-occurrence independently of the winning side.
        # A score of 80 requires BOS + FVG + displacement + range expansion
        # (75 points) plus a same-direction liquidity sweep (25 points).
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
    parser.add_argument("--limit", type=int, default=1000,
                        help="closed candles per market/timeframe (35-1000)")
    parser.add_argument("--fee-rate", type=float, default=0.0005,
                        help="fee per side; default 5 bps")
    parser.add_argument("--output", default="reports/public_backtests",
                        help="output directory")
    parser.add_argument("--registry-db", default=".research/research_runs.sqlite3",
                        help="persistent duplicate-run registry database")
    args = parser.parse_args()
    if not 35 <= args.limit <= 1000:
        parser.error("--limit must be between 35 and 1000 (Binance public endpoint limit)")
    if args.fee_rate < 0 or args.fee_rate >= 0.1:
        parser.error("--fee-rate must be in [0, 0.1)")

    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    registry_db = Path(args.registry_db)
    manifest_dir = Path(".research/manifests")
    manifest_dir.mkdir(parents=True, exist_ok=True)
    git_commit = os.environ.get("BALANCED_CODE_COMMIT") or os.environ.get("GITHUB_SHA")
    if not git_commit:
        git_commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip()
    # Version only the files that materially define this research run. A docs,
    # workflow, or test-only commit must not force identical market tests again.
    strategy_sources = (
        "balanced_smc/engine.py",
        "balanced_smc/backtest.py",
        "balanced_smc/public_data.py",
        "scripts/run_public_backtest.py",
    )
    source_blobs = [
        subprocess.check_output(
            ["git", "rev-parse", f"HEAD:{path}"], cwd=ROOT, text=True
        ).strip()
        for path in strategy_sources
    ]
    code_commit = "strategy-source-sha256:" + hashlib.sha256(
        json.dumps(list(zip(strategy_sources, source_blobs)),
                   separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    for symbol in ("BTCUSDT", "ETHUSDT"):
        for frame, interval in FRAMES.items():
            candles = fetch_klines(symbol, interval, args.limit)
            dataset_bytes = json.dumps(
                candles, sort_keys=True, separators=(",", ":"), allow_nan=False
            ).encode("utf-8")
            dataset_hash = hashlib.sha256(dataset_bytes).hexdigest()
            manifest = {
                "strategy": "balanced_smc_v1",
                "code_commit": code_commit,
                "market": "crypto_spot",
                "symbol": symbol,
                "timeframe": frame,
                "data_source": "binance_spot_public_klines",
                "dataset_id": "sha256:" + dataset_hash,
                "date_start": str(candles[0]["open_time"]),
                "date_end": str(candles[-1]["open_time"]),
                "parameters": {
                    "minimum_score": 80,
                    "warmup": 35,
                    "target_r": 2.0,
                    "candle_limit": args.limit,
                },
                "costs": {
                    "fee_rate_per_side": args.fee_rate,
                    "slippage_bps": 0,
                    "spread_bps": 0,
                    "funding_bps": 0,
                },
                "protocol": "closed_candle_next_open_stop_first_v1",
                "engine_version": code_commit,
                "metadata": {
                    "hypothesis": "The fixed SMC/price-action rules produce positive net expectancy after modeled fees.",
                    "git_commit": git_commit,
                    "acceptance_criteria": "Evaluate sample size, expectancy, profit factor, drawdown and out-of-sample robustness; insufficient evidence is NOT_EVALUABLE.",
                    "data_sha256": dataset_hash,
                },
            }
            manifest_path = manifest_dir / f"{symbol}_{frame}_{dataset_hash[:16]}.json"
            manifest_path.write_text(
                json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8"
            )
            claim = _registry_command(registry_db, "preflight", str(manifest_path))
            filename = f"{symbol}_{frame}.json"
            report_path = out / f"{symbol}_{frame}_{dataset_hash[:16]}.json"

            if claim["decision"] == "REUSE":
                if not report_path.exists():
                    raise RuntimeError(
                        f"Registry says REUSE for {symbol} {frame}, but cached report "
                        f"is missing. Refusing to rerun duplicate work."
                    )
                print(f"{symbol} {frame}: REUSE experiment "
                      f"#{claim['experiment_id']} (no backtest rerun)")
                continue
            if claim["decision"] != "RUN_NEW":
                raise RuntimeError(f"Unexpected registry decision: {claim}")

            experiment_id = claim["experiment_id"]
            try:
                report = run_backtest(
                    candles, timeframe=frame, fee_rate=args.fee_rate
                )
                report["market"] = symbol
                report["data_source"] = "Binance Spot public market-data endpoint"
                report["candle_count"] = len(candles)
                report["first_open_time_ms"] = candles[0]["open_time"]
                report["last_open_time_ms"] = candles[-1]["open_time"]
                report["dataset_sha256"] = dataset_hash
                report["experiment_id"] = experiment_id
                report["experiment_fingerprint"] = claim["fingerprint"]
                report["signal_diagnostics"] = diagnose_signals(candles, frame)
                report_path.write_text(
                    json.dumps(report, indent=2, allow_nan=False), encoding="utf-8"
                )
                _registry_command(
                    registry_db, "finish", str(experiment_id),
                    "--status", "COMPLETED", "--result", str(report_path)
                )
                summary = report["summary"]
                diagnostics = report["signal_diagnostics"]
                print(f"{symbol} {frame}: NEW experiment #{experiment_id}, "
                      f"{len(candles)} candles, {summary['trade_count']} trades, "
                      f"net R={summary['net_r']:.3f}, PF={summary['profit_factor']}, "
                      f"max score={diagnostics['max_score']}, "
                      f"score>=80={diagnostics['setups_at_score_80_plus']}")
            except Exception as exc:
                _registry_command(
                    registry_db, "finish", str(experiment_id),
                    "--status", "FAILED", "--failure-note", str(exc)
                )
                raise

if __name__ == "__main__":
    main()
