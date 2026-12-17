# Balanced AI-SMC PRO

Multi-timeframe SMC / Price Action analysis prototype.

## Current implementation
- Deterministic OHLC candle validation and ATR calculation.
- Confirmed swing structure break (BOS), three-candle FVG, and liquidity sweep/reclaim checks.
- Evidence score with a default minimum threshold of 80/100.
- Paper-signal output only: entry, illustrative stop and 1R/2R targets.
- Multi-timeframe analysis for supplied M5/M15/H1/H4 candle sets.
- Unit tests for validation and no-trade behavior.

## Run tests
```bash
python -m unittest discover -s tests -v
```

## Safety and limitations
This is an initial deterministic research engine, not a trained AI model, not a profitable strategy claim, and not connected to a broker or exchange. It never places orders. Feed it closed OHLC candles with newest candle last. A score is a heuristic evidence score, not a probability of winning. Backtesting with fees, slippage, out-of-sample validation, news/session filters, and paper-trading are required before considering any live integration. Signals below 80 are rejected by default.
