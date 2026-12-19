# Strategy Benchmark Lab

Status: research-only. This plan does not change the production strategy, minimum signal score, or enable live execution.

## Objective

Stop repeatedly tuning one strategy without evidence. Compare independent strategy families on identical, chronological market data and identical execution assumptions. Select only strategies that demonstrate positive out-of-sample expectancy after costs and acceptable drawdown.

## Candidate strategy families

1. **Trend pullback continuation**
   - Regime: higher-timeframe trend and volatility filter.
   - Entry: pullback to a trend reference, followed by a confirmed continuation trigger.
   - Exit: invalidation-based stop and predefined reward/risk target; separately test a trailing/structure exit.

2. **Range mean reversion**
   - Regime: objectively detected low-trend / bounded range.
   - Entry: rejection near range extremes with confirmation; do not fade a confirmed breakout.
   - Exit: range midpoint/other side with volatility-aware stop.

3. **Breakout and retest**
   - Regime: compression followed by close outside a confirmed range.
   - Entry: retest and hold, not the initial breakout candle alone.
   - Exit: failed-retest invalidation and volatility-aware target.

4. **Liquidity sweep reversal**
   - Regime: sweep of a confirmed prior swing followed by reclaim and structural confirmation.
   - Entry: after confirmation, not on the sweep alone.
   - Exit: beyond sweep extreme; target opposing liquidity / fixed-R variants.

5. **Current hierarchical SMC baseline**
   - Preserve current H4/H1/M15/M5 alignment and score threshold as a comparator, not as the assumed winner.

## Fair-test protocol

- Use the same symbols, candle windows, timestamps, fees, spread/slippage assumptions, and position sizing for every candidate.
- No look-ahead: only closed candles; execute no earlier than the next available candle open.
- Chronological train / validation / untouched test partitions; add walk-forward folds.
- Record every eligible setup and every rejection reason, not just accepted trades.
- Report trade count, win rate, average win/loss, expectancy in R, net R, profit factor, max drawdown, exposure/time-in-market, and results by symbol, timeframe, direction, and market regime.
- Include realistic fees, spread and slippage. For futures, model funding; otherwise label it excluded.
- Run sensitivity checks around parameters. Reject strategies whose performance collapses under small reasonable changes.
- Avoid selecting a strategy solely by win rate or a tiny number of trades.

## Promotion gates

A candidate is not promoted because it wins one backtest. It must:
- have positive net expectancy after modeled costs on untouched out-of-sample data;
- show acceptable drawdown and adequate trade count across multiple folds;
- remain reasonably stable across symbols and parameter perturbations;
- beat a simple baseline after costs, or provide a clearly justified diversification benefit;
- pass unit tests and a reproducible report review.

If no candidate passes, the system returns NO_TRADE / research-only. Do not lower thresholds just to manufacture activity.

## Current known limitations to resolve before ranking

- Existing hierarchical backtest does not model spread, slippage, funding, partial fills, or market impact.
- Existing backtest has fixed stop/target logic; reversal-aware exit advantage is not yet demonstrated.
- Existing hierarchical engine requires all four timeframe directions to align, which may over-filter or delay entries.
- Existing score is a rule-based evidence sum, not a calibrated probability of winning.
- Existing results have small samples in prior tests; do not treat them as proof of edge.

## Deliverables

1. A common strategy interface returning timestamped research signals and explicit stop/target/invalidation.
2. A shared, no-look-ahead execution simulator and cost model.
3. Rejection-reason and regime diagnostics.
4. Per-candidate and comparative JSON/CSV reports.
5. A final decision: promote, keep researching, or reject each candidate with evidence.

No live orders, exchange credentials, or real-money execution are in scope.
