# Research Execution and Duplicate-Run Policy

## Purpose
Prevent repeated experiments, preserve Floot/build/test resources, and make every reported result traceable. This policy applies to strategy research, backtests, paper-trading validation, and project-level test runs.

## Executable duplicate guard
The public backtest runner now performs this preflight automatically for every market/timeframe using the persistent SQLite registry. GitHub Actions restores and saves the registry and report cache between runs. For manual research jobs, use:

```bash
python -m balanced_smc.research_registry preflight research_manifest.json
# Run the experiment only when the decision is RUN_NEW.
python -m balanced_smc.research_registry finish 1 --status PASSED --result results/experiment-1.json
```

The preflight command prints one JSON decision:
- `RUN_NEW`: this fingerprint has not been run; it is now atomically reserved as RUNNING.
- `REUSE`: a completed result already exists; use its recorded result path and do not rerun.
- `BLOCK_DUPLICATE_RUNNING`: an identical run is already reserved; do not launch another.
- `BLOCK_FAILED_RETRY`: a previous identical run failed; diagnose it before retrying.
- Exit code 3/4 blocks duplicate or unapproved failed retries. Exit code 0 is not a claim that the experiment passed; it only means the preflight decision was emitted.

A failed run can be retried only after a documented fix:
```bash
python -m balanced_smc.research_registry preflight research_manifest.json --retry-failed --fix-note "Fixed the documented data parsing defect"
```
Use the returned experiment ID with `finish` exactly once after the run. Here `PASSED` means the experiment completed and its report was produced; it does not mean the strategy was profitable or passed deployment criteria. Use `FAILED`, `REJECTED`, or `NOT_EVALUABLE` honestly; never mark a run PASSED merely because the command completed.

The registry is local to the machine/workspace where its SQLite database resides. The public-backtest workflows persist it with a branch/PR-scoped Actions cache and serialize the relevant workflow group. Separate machines or workflows with separate caches cannot block one another; keep a single canonical registry for any future parallel research workers. Do not delete the registry to bypass a duplicate decision.

## Mandatory preflight identity
The example manifest at `research_manifest.example.json` shows the required fields. The SHA-256 fingerprint is calculated from strategy-source fingerprint (only engine, backtest, data adapter and runner code), market/symbol/timeframe, data source and dataset identity, date range, parameters, cost assumptions, validation protocol, and engine version. Any material change creates a new experiment; report-format or prompt wording changes do not.

## Required journal record
Every run must retain:
- experiment ID and fingerprint;
- created/updated timestamps and status;
- hypothesis and predeclared acceptance/rejection criteria (include these in manifest metadata);
- Git commit SHA, strategy-source fingerprint and engine version;
- market/symbol/timeframe, data identity and date range;
- parameters, costs, and validation protocol;
- command/workflow ID and artifact/report location;
- key metrics, failure reason, reviewer decision, and next action.

Append new records; never overwrite or silently discard rejected/failed trials. Mark superseded records and link the replacement experiment.

## Test and resource policy
- Do not rerun the full suite for a documentation-only change.
- For a code change, run the smallest relevant test set once, then the full suite only when shared/core behavior or integration boundaries changed.
- Reuse successful CI results for the exact same commit SHA and workflow configuration.
- Do not launch parallel copies of the same test job.
- A failed run may be retried only after identifying a cause or recording a justified infrastructure retry.
- Never spend Floot build/test credits on repeated unchanged runs. Check prior logs/artifacts first and obtain approval before any action likely to incur cost.

## Trading research decision gates
A high score alone never authorizes deployment. Report sample size, expectancy/profit factor, drawdown, out-of-sample and walk-forward performance, parameter stability, and realistic execution costs. Keep holdout data sealed until the protocol is fixed. Reject or mark NOT_EVALUABLE when evidence is insufficient. Paper validation and independent review are required before any live-capital decision.

## Default operating rule
**One hypothesis -> one predeclared protocol -> one run per unique fingerprint -> reuse the result -> at most two justified revisions -> accept, reject, or stop.**
