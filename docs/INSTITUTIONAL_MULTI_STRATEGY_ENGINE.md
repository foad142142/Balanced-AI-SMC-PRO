# Institutional Multi-Strategy Engine (IMSE)
## Research specification for Balanced AI-SMC PRO

Status: approved scope for research and staged implementation; not production-enabled.
Base: `main` at the time this research branch was created.
Compatibility: keep existing strategy behavior unchanged until a separately reviewed implementation passes validation.

## 1. Objectives and non-negotiable principles

- Improve signal quality and risk-adjusted net performance, not raw signal count.
- Prefer no-trade over low-quality or contradictory setups.
- Preserve the existing minimum signal score threshold of 80/100 as an initial gate; score is not a probability.
- Do not claim that any method is universally used by banks or guarantees institutional-grade performance.
- All new features are optional, independently testable modules with explicit data requirements.
- Never fabricate unavailable order-flow, order-book, liquidation, funding, open-interest, or news data.
- No new feature may change live execution until it passes unit tests, realistic backtests, out-of-sample evaluation, and paper trading.
- No paid data, infrastructure, deployment, or subscription without explicit user approval.
- Keep this research work separate from PR #8 and its public-data backtest.

## 2. Market and timeframe scope

Initial crypto research scope: BTC and ETH public spot candles, with extension to supported LBank Spot/Futures feeds only after source adapters and data quality checks are implemented. Forex/MT5 remains a later adapter, not an assumption of current support.

Multi-timeframe context:
- H4/H1: regime, directional context, major swing structure, higher-timeframe liquidity and zones.
- M15: setup formation, sweep/reclaim, structure shift, confluence.
- M5: entry confirmation, execution quality and early adverse-move monitoring.

Only fully closed candles may be used for candle-based signal confirmation unless a separately specified streaming feature is explicitly designed to use intrabar data. All timestamps must be normalized and candle ordering validated.

## 3. Analysis modules

### 3.1 Liquidity intelligence
- Equal highs/lows, prior session/day/week highs and lows, internal/external liquidity.
- Liquidity sweep, reclaim, failed breakout and stop-run-like price behavior.
- Track sweep recency, magnitude, reclaim quality and follow-through.
- Treat liquidity pools as inferred price areas, not known inventories of stop orders.

### 3.2 Market structure and SMC/ICT concepts
- Swing structure, BOS, CHoCH/MSS, displacement and trend transitions.
- FVG/imbalance, order blocks, breaker/mitigation blocks, premium/discount.
- Require objective definitions, deterministic swing rules and closed-bar confirmation.
- Avoid double-counting highly correlated evidence (e.g. BOS and displacement from the same candle).

### 3.3 Fibonacci confluence
- Retracement: 38.2%, 50%, 61.8%, 78.6%; extensions: 127.2%, 161.8%.
- Anchor only to objectively identified, confirmed swing legs; define invalidation and re-anchoring rules.
- Evaluate overlap with liquidity, FVG, order blocks and market structure.
- Fibonacci is confirmation/context only, never a standalone entry trigger.
- Test its incremental value against the identical baseline without Fibonacci.

### 3.4 Volume, execution flow and market profile
- Relative volume, volume expansion, price-volume divergence.
- Footprint, bid/ask delta, cumulative volume delta and volume imbalance only where trade-side classification is available and documented.
- Absorption and exhaustion hypotheses require subsequent price/structure confirmation.
- Volume Profile: POC, VAH, VAL, HVN/LVN; Market Profile/TPO where reliable time-at-price data exists.
- Anchored VWAP from deterministic events and session VWAP.
- Document provider differences and do not treat proxy metrics as exchange-wide truth.

### 3.5 Order-book and liquidity intelligence
- Depth imbalance across configurable levels, spread, depth resilience and replenishment.
- Track additions, cancellations and executed trades separately.
- Detect spoofing-like patterns only as suspicious behavior, never assert intent from a single snapshot.
- Cross-exchange comparison only after symbol mapping, timestamp alignment, unit normalization and venue-quality checks.
- Order-book snapshots are venue-specific and can change or disappear rapidly.

### 3.6 Derivatives positioning
- Funding rate, open interest, basis and liquidation data where the provider supports them.
- Use changes and divergences with price/volume; do not infer direction from a single funding or OI value.
- Liquidation heatmaps are provider estimates unless actual exchange liquidation events are supplied.
- Clearly label source, coverage, latency and missingness.

### 3.7 Regime and volatility intelligence
- Classify trending, ranging, compressed, expanding/high-volatility and transition regimes.
- Use ATR/realized volatility, range expansion, volatility percentile, spread and liquidity conditions.
- Select or disable strategy families by regime; abstain when regime confidence is low.
- Avoid thresholds fitted to the same test period used for reporting.

### 3.8 Sessions, news and macro risk
- Session context: Asia, London, New York and overlaps, with timezone/DST correctness.
- Economic calendar and relevant crypto-specific events only from timestamped, attributable sources.
- Configurable event blackout and post-event stabilization windows; do not assume all news has predictable direction.
- News feed failure or stale data must be visible and handled conservatively.

### 3.9 Cross-asset and cross-exchange context
- BTC/ETH market direction, relative strength, rolling correlation and volatility contagion.
- Correlation is dynamic; use rolling windows and avoid treating correlation as causation.
- Cross-exchange price/depth divergence requires synchronized timestamps and comparable instruments.

## 4. Signal scoring and confluence

Initial research score allocation (100 points; weights are hypotheses to validate, not calibrated probabilities):
- Market structure/regime alignment: 18
- Liquidity setup and sweep quality: 18
- Order flow/volume confirmation: 15
- FVG/order-block/imbalance zone quality: 14
- Multi-timeframe agreement: 10
- Fibonacci confluence: 5
- Session quality: 5
- News/volatility conditions: 5
- Entry quality and risk/reward feasibility: 10

Rules:
- Preserve the existing >=80 score gate as an initial research constraint.
- Add hard vetoes for invalid/stale data, excessive spread/slippage, unsafe volatility, contradictory higher-timeframe context, invalid stop placement, and unacceptable expected costs.
- Missing optional data is "unknown", not bullish/bearish confirmation; use explicit availability flags and a tested fallback mode.
- Prevent correlated evidence from being counted as independent confirmations.
- Log every feature value, source timestamp, score contribution, veto and final decision for auditability.
- Calibrate probability only if a separate calibration study supports it; never label raw score as win probability.

## 5. AI and adaptive strategy selection

- Regime classifier and signal-quality model may be evaluated (e.g. gradient-boosted trees) only against transparent rule-based baselines.
- Use explainability reports (e.g. SHAP) as diagnostics, not proof of causality.
- Adaptive optimizer may propose weights/strategy selection from training and paper-trading data.
- No online self-modification of live strategy, thresholds, leverage or risk limits.
- Use chronological train/validation/holdout splits, walk-forward tests, purging/embargo where labels overlap, and controls for multiple testing/backtest overfitting.
- Freeze candidate model and parameters before holdout evaluation.
- Version datasets, features, parameters and model artifacts; retain reproducible experiment manifests.

## 6. Smart Exit & Capital Protection Engine

This is a first-class independent risk subsystem and may override an entry score.

### Inputs
- Initial structural stop and maximum permitted loss.
- ATR/realized volatility and spread/slippage.
- Opposing BOS/CHoCH/MSS, failed reclaim, displacement and liquidity changes.
- Order-flow/volume reversal or absorption only when reliable data exists.
- Position PnL after estimated fees/funding and time in trade.

### Exit states
1. Normal: thesis remains valid; retain original risk controls.
2. Warning: early opposing evidence; stop new entries for the affected setup and tighten monitoring.
3. Confirmed deterioration: independent opposing evidence confirms thesis failure; test partial close versus full close.
4. Emergency: hard stop, invalid market/data state, excessive spread/volatility or exchange risk; execute the safest available exit procedure.
5. Profit protection: break-even after costs, structural/volatility trailing stop and optional partial take-profit.

### Safety requirements
- Hard maximum-loss stop remains active; AI cannot widen it or disable it.
- Stop updates must be monotonic in risk reduction (never move farther from market to increase risk).
- Include fees, funding, spread, slippage and gap-through-stop scenarios.
- Use idempotent order handling, position reconciliation, retry limits and explicit handling of partial fills/API outages.
- A failed exit request must trigger alerting and a documented fallback; do not falsely report a position as closed.
- Test long and short positions separately, including fast reversals and low-liquidity conditions.
- Compare fixed stop, ATR/structure adaptive stop, and reversal-aware exit. Track premature exits as well as loss reduction.

## 7. Risk supervisor and execution safeguards

- Position sizing from predefined risk budget and stop distance; leverage cap remains <=5 for futures per existing project requirement.
- Enforce maximum daily loss, maximum concurrent exposure, per-asset exposure and cooldown after stop/exit.
- No averaging down or martingale behavior unless separately specified and validated (default prohibited).
- Pre-trade checks: market status, data freshness, symbol precision, min quantity/notional, spread, depth and estimated slippage.
- Reconcile exchange positions/orders with internal state before and after each action.
- Separate signal generation from order execution; paper mode is default.
- Never store API secrets in source code, logs or reports.

## 8. Data adapters and graceful degradation

Potential sources/adapters, subject to availability, terms and user approval:
- Public candle/trade/order-book endpoints for supported venues.
- LBank Spot and Futures for intended later exchange integration.
- Public derivatives metrics only when their provenance and coverage are clear.
- Economic calendar/news feeds only after source reliability and cost review.

Every adapter must expose:
- provider, venue, instrument, timestamp, receive time, sequence if available;
- schema/version, units, freshness and quality status;
- retry/backoff and rate-limit handling;
- missing/stale/outlier detection and cross-source disagreement;
- explicit capability flags.

Do not silently substitute one venue's order book for another venue's execution data. If a feature's data is unavailable, disable that feature and use a separately tested reduced-data profile.

## 9. Backtesting and acceptance criteria

Run ablations and incremental tests:
1. Current baseline unchanged.
2. Each new module independently.
3. Core confluence combinations.
4. Full candidate engine.
5. Exit engine variants.
6. Reduced-data fallback mode.
7. Venue-specific execution/cost sensitivity.

Metrics:
- net return and net R after fees/funding/spread/slippage;
- profit factor, win rate, expectancy, trade count;
- maximum drawdown, downside deviation and recovery;
- average win/loss, tail loss, holding time;
- adverse/favorable excursion and premature-exit rate;
- fill rate, slippage, rejected/failed orders;
- performance by asset, timeframe, regime, session and direction.

Validation:
- Unit tests for each feature and edge cases.
- Deterministic integration tests and no-lookahead tests.
- Chronological out-of-sample and walk-forward evaluation.
- Purged/embargoed validation where appropriate.
- Parameter sensitivity and multiple-testing/overfitting review.
- Paper trading with realistic latency and fees before production consideration.

A module is retained only if it adds robust incremental value over the baseline across relevant holdout regimes and does not create unacceptable drawdown, tail risk or operational fragility. No fixed win-rate or profit-factor guarantee is made.

## 10. Staged implementation plan

Phase A — Audit existing code, data sources, current tests and PR #8 status. Do not mix PR #8's directional-ablation result with this research.
Phase B — Implement deterministic, candle-only modules first: regime, structure, liquidity, Fibonacci, volatility, session and basic volume.
Phase C — Add data adapters for trades/order book/derivatives only after source feasibility, licensing, rate limits and data quality are verified.
Phase D — Add scoring, hard vetoes, explainable logs and ablation harness.
Phase E — Implement Smart Exit & Capital Protection in paper/backtest only.
Phase F — Evaluate ML and adaptive optimizer against rule-based baselines.
Phase G — Paper trading, operational fault tests and independent review.
Phase H — Production consideration only after explicit approval and all acceptance gates pass.

## 11. Explicit exclusions / no assumptions

- No claim that all banks use the same strategy or that these tools reveal a bank's private positions.
- No paid data/services or infrastructure without approval.
- No unvalidated auto-trading or live model adaptation.
- No fabricated order-book, footprint, liquidation, funding, OI or news data.
- No promise of a specific win rate, profit factor or maximum achievable loss.
- This document records approved research scope; it does not claim that these modules are already implemented.
