# Research Execution and Duplicate-Run Policy

## Purpose
Prevent repeated experiments, preserve Floot/build/test resources, and make every reported result traceable. This policy applies to strategy research, backtests, paper-trading validation, and project-level test runs.

## Mandatory preflight
Before starting any run:
1. Search the existing experiment journal and prior run artifacts.
2. Build a canonical run fingerprint from:
   - strategy name and immutable strategy/code version (commit SHA);
   - market, symbol, timeframe, and data source;
   - exact dataset identity (provider snapshot/version and SHA-256 of the normalized input file);
   - date range and candle/session rules;
   - parameters and signal threshold;
   - fee, spread, slippage, funding/borrow assumptions;
   - backtest engine version and validation protocol.
3. If the fingerprint already has a completed result, reuse that result and its artifact. Do not rerun.
4. If an identical run is currently running, wait for/reuse its result. Do not start a parallel duplicate.
5. Run only when the fingerprint is new, a relevant input changed, or the previous run failed and the failure has a documented fix.

## What counts as a new experiment
A run is new only if at least one material input above changes. A changed note, prompt wording, report format, or repeated request is not a new experiment. Changing strategy logic, data snapshot, market/timeframe, cost assumptions, or validation protocol is material and must create a new fingerprint.

## Required journal record
Every run must record:
- experiment_id and fingerprint (SHA-256);
- created_at, status (PLANNED/RUNNING/PASSED/FAILED/REJECTED);
- hypothesis and predeclared acceptance/rejection criteria;
- commit SHA, strategy version, engine version;
- market/symbol/timeframe, data identity and date range;
- parameters, costs, and validation protocol;
- run command/workflow ID and artifact/report location;
- key metrics, failure reason, reviewer decision, and next action.

Append new records; never overwrite or silently discard rejected/failed trials. Mark superseded records and link the replacement experiment.

## Test execution policy
- Do not rerun the full suite for a documentation-only change.
- For a code change, run the smallest relevant test set once, then the full suite only when shared/core behavior or integration boundaries changed.
- Reuse successful CI results for the exact same commit SHA and workflow configuration.
- Do not launch parallel copies of the same test job.
- A failed run may be retried only after identifying a cause or recording a justified infrastructure retry.
- Never spend Floot build/test credits on repeated unchanged runs. Check prior logs/artifacts first and obtain approval before any action likely to incur cost.

## Decision gates for trading research
A high score alone never authorizes deployment. Report sample size, expectancy/profit factor, drawdown, out-of-sample and walk-forward performance, parameter stability, and realistic execution costs. Keep holdout data sealed until the protocol is fixed. Reject or mark NOT_EVALUABLE when evidence is insufficient. Paper validation and independent review are required before any live-capital decision.

## Default operating rule
**One hypothesis -> one predeclared protocol -> one run per unique fingerprint -> reuse the result -> at most two justified revisions -> accept, reject, or stop.**
