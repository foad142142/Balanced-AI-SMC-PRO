# Balanced AI-SMC PRO

Telegram-based, read-only crypto market analysis prototype. The current branch includes secure bot access, public LBank market data, and an initial deterministic SMC analysis engine.

## Current features

- Telegram bot token loaded from `TELEGRAM_BOT_TOKEN`.
- Access restricted to numeric Telegram user IDs in `ALLOWED_TELEGRAM_USER_IDS`; an empty allowlist denies everyone.
- Public LBank spot and linear-futures ticker and candle data.
- Telegram commands: `/start`, `/price`, `/candles`, and `/analyze`.
- Initial SMC rules: confirmed swing highs/lows, BOS/CHoCH break classification, three-candle Fair Value Gaps, and swing-derived support/resistance levels.
- Analysis score from 0–100; a directional signal is withheld unless score reaches 80.
- Unit tests for authorization, LBank response handling, and SMC primitives.

## Telegram commands

- `/price BTCUSDT spot` — latest spot price and 24-hour change.
- `/price BTCUSDT linear` — latest linear-futures price and 24-hour change.
- `/candles BTCUSDT 15m spot` — latest five spot candles.
- `/candles BTCUSDT 5m linear` — latest five linear-futures candles.
- `/analyze BTCUSDT 15m spot` — fetches up to 300 public candles and returns the rule-based SMC summary.
- `/analyze ETHUSDT 1h linear` — example linear-futures analysis.

The analysis command accepts a symbol, a supported LBank interval, and `spot` or `linear`. Defaults are BTCUSDT, 15m, and spot. The SMC engine requires at least five chronologically ordered candles; meaningful pivot confirmation requires more history.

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
- The score threshold of 80/100 is a filtering rule, not a guarantee of accuracy or returns.
- Tests mock HTTP responses. Passing CI does not prove live LBank connectivity, Telegram bot operation, or trading performance.
- Forex data, MT5, multi-timeframe confluence, news filters, paper-trading ledger, backtesting, and adaptive optimization are not implemented yet.
