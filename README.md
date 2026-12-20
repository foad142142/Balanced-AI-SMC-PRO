# Balanced AI-SMC PRO

Multi-timeframe SMC / Price Action research prototype.

## Engines
- `balanced_smc.engine`: original score-based detector retained for comparison.
- `balanced_smc.trader_sequence`: separate fail-closed sequence validator. Requires H4/H1 structure agreement, a chronological M15 sweep -> displacement/MSS -> FVG sequence, premium/discount location, and a later closed M5 structure trigger. It does not use an additive score to manufacture a signal.

## Run tests
```bash
python -m unittest discover -s tests -v
```

## Latest historical replay
The 60-day Coinbase Spot replay for BTC-USD and ETH-USD (2026-10-21 to 2026-12-20 UTC) completed successfully but produced zero candidate signals. See [the Persian replay report](docs/research/TRADER_SEQUENCE_60D_REPLAY_2026-12-20_FA.md). This is a no-signal result, not a profitability result.

## Safety and limitations
Research only. Neither engine is a trained AI model or a proven profitable strategy; neither places orders or connects to a broker/exchange. Supply CLOSED OHLC candles oldest first. If timestamps are supplied, they must be strictly increasing; the sequence validator requires M5 timestamps to prove its trigger follows the M15 confirmation. Missing timeframes, conflicting H4/H1 bias, incomplete setup sequence, or missing trigger result in no trade.

The new detector is a first rule-based implementation, not a complete institutional SMC model. Its dealing-range target is only a swing-range proxy; explicit previous-day/week and session liquidity pools, news/session filters, fees, spread, slippage, execution simulation, replay labels, and out-of-sample testing remain unimplemented. A candidate paper signal is not evidence of positive expectancy. Do not connect it to live execution.
