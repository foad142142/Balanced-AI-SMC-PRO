# Balanced AI-SMC PRO

Telegram-based, read-only crypto market analysis prototype. The current branch includes secure bot access, public LBank market data, and an initial deterministic SMC analysis engine.

## Current features

- Telegram bot token loaded from `TELEGRAM_BOT_TOKEN`.
- Access restricted to numeric Telegram user IDs in `ALLOWED_TELEGRAM_USER_IDS`; an empty allowlist denies everyone.
- Public LBank spot and linear-futures ticker and candle data.
- Telegram commands: `/start`, `/price`, `/candles`, and `/analyze`.
- Initial SMC rules: confirmed swing highs/lows, BOS/CHoCH break classification, three-candle Fair Value Gaps, swing-derived support/resistance, and wick-sweep fake-breakout warnings.
- Single-timeframe analysis score from 0–100; the Telegram `/analyze` command now checks H4, H1, M15 and M5 together. A directional signal is withheld unless all four timeframes agree and weighted confluence reaches 80.
- Unit tests for authorization, LBank response handling, and SMC primitives.

## Telegram commands

- `/price BTCUSDT spot` — latest spot price and 24-hour change.
- `/price BTCUSDT linear` — latest linear-futures price and 24-hour change.
- `/candles BTCUSDT 15m spot` — latest five spot candles.
- `/candles BTCUSDT 5m linear` — latest five linear-futures candles.
- `/analyze BTCUSDT spot` — fetches up to 300 candles for each of H4, H1, M15 and M5, then returns the multi-timeframe SMC confluence.
- `/analyze ETHUSDT linear` — example linear-futures multi-timeframe analysis.

The multi-timeframe analysis command accepts a symbol and `spot` or `linear`. Defaults are BTCUSDT and spot. It fetches 300 candles per timeframe concurrently. A directional signal is emitted only when H4, H1, M15 and M5 all have the same directional structure bias and the weighted score (H4 30%, H1 30%, M15 25%, M5 15%) is at least 80/100. The underlying SMC engine requires at least five chronologically ordered candles per timeframe; meaningful pivot confirmation requires more history.

## Run locally

1. Use Python 3.10 or newer.
2. Install dependencies: `pip install -r requirements.txt`.
3. Copy `.env.example` to `.env` and set real values locally. Never commit `.env`.
4. Set `TELEGRAM_BOT_TOKEN` and `ALLOWED_TELEGRAM_USER_IDS` in the process environment.
5. Run: `python -m bot.main`.
6. Run tests: `PYTHONPATH=. python -m unittest discover -s tests -v`.

## Security and limitations

- Never put real bot tokens, exchange API keys, passwords, or recovery codes in source files, issues, or chat.
- Public LBank market data does not require API keys. The client has request timeouts and response validation.
- This integration is read-only: no order placement, cancellation, wallet, leverage, or private exchange API access exists.
- The SMC engine is deterministic rule-based analysis, not a trained AI model. Its scoring is an initial heuristic and is not evidence of profitability.
- Fake-breakout detection requires a wick to penetrate a confirmed swing by at least 0.05%, then close back inside while the previous close remained on the original side. It is a rejection warning, not proof of reversal; an opposing warning reduces the single-timeframe score by 20 points. These initial thresholds need backtesting.
- The score threshold of 80/100 is a filtering rule, not a guarantee of accuracy or returns.
- Tests mock HTTP responses. Passing CI does not prove live LBank connectivity, Telegram bot operation, or trading performance.
- Forex data, MT5, news filters, paper-trading ledger, backtesting, and adaptive optimization are not implemented yet. The current multi-timeframe confluence is a first deterministic implementation and has not been validated for profitability.
