# Balanced AI-SMC PRO

Multi-timeframe AI-SMC crypto analysis bot. This repository currently contains the secure starter foundation; market analysis and trading features are not implemented yet.

## Current foundation

- Telegram bot token is read from `TELEGRAM_BOT_TOKEN`.
- Access is restricted to numeric Telegram user IDs in `ALLOWED_TELEGRAM_USER_IDS`.
- An empty allowlist denies everyone (fail-closed).
- Secrets are excluded from Git; only `.env.example` is committed.
- Basic authorization tests are in `tests/test_auth.py`.

## Run locally

1. Use Python 3.10 or newer.
2. Install dependencies: `pip install -r requirements.txt`.
3. Copy `.env.example` to `.env` and set real values locally. Never commit `.env`.
4. Export the variables from `.env` in your shell, then run: `python -m bot.main`.
5. Run tests: `python -m unittest discover -s tests`.

Required variables:
- `TELEGRAM_BOT_TOKEN`: token created with Telegram's BotFather. Treat it as a password.
- `ALLOWED_TELEGRAM_USER_IDS`: comma-separated Telegram numeric user IDs allowed to use the bot.

## Authentication flow

1. The process loads the bot token and allowlist from environment variables.
2. The Telegram library uses the bot token to authenticate the bot to Telegram.
3. For `/start`, the handler reads the sender's Telegram numeric ID.
4. The authorization helper checks that ID against the allowlist.
5. Unknown users, missing IDs, and an empty allowlist are denied.

The bot token authenticates the bot; it is not a user access token. This starter issues no JWTs or custom session tokens because no separate web/API client exists yet.

## Security notes

- Never put real bot tokens, exchange API keys, passwords, or recovery codes in source files, issues, or chat.
- If a token is exposed, revoke/rotate it with the issuing service.
- Real trading and exchange credentials are not implemented.
- The initial prototype uses Telegram polling. Production webhook deployment needs HTTPS and a separately configured webhook secret.

## Public market data

A read-only LBank client is available in `market/lbank.py`. It supports spot and linear-futures K-line requests for documented intervals including 5m, 15m, 1h, and 4h. Public market data does not require exchange API keys. The client has request timeouts, input validation, response validation, and no order-placement methods.

Run local unit tests with `python -m unittest discover -s tests`. These tests mock HTTP responses; they do not verify live exchange connectivity.

## Scope boundary

## Telegram market commands

After configuring the bot token and your Telegram numeric user ID:

- `/price BTCUSDT spot` — latest spot price and 24-hour change.
- `/price BTCUSDT linear` — latest linear-futures price and 24-hour change.
- `/candles BTCUSDT 15m spot` — latest five spot candles.
- `/candles BTCUSDT 5m linear` — latest five linear-futures candles.

The commands use LBank's public V3 market endpoints at `https://openapi.lbank.com`. Public market data does not require API keys. The integration is read-only; it cannot place or cancel orders.

This is a starter scaffold, not a completed trading bot. It does not connect to an exchange, place orders, calculate SMC signals, or manage a wallet.
