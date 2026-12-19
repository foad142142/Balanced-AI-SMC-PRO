# Telegram control panel (research/paper mode)

## Current commands
- `/start` — welcome and command list
- `/status` — runtime and connection status
- `/report` — closed paper-trade ledger: win rate, net R, profit factor and max drawdown
- `/scan BTCUSDT` — time-aligned H4/H1/M15/M5 analysis using closed Binance Spot candles; requires all four frames to agree and the weighted score to pass 80
- `/benchmark BTCUSDT M15` — compare the six research strategy families on the latest 500 candles, using a modeled fee and slippage assumption
- `/help` — command list

The scan and benchmark commands currently support Binance Spot USDT crypto pairs only. They do not connect to Forex/MT5 or LBank. Scan results are research candidates, not personalized trade instructions. The Telegram bot does not place live orders.

## Security
- Keep the bot token in an environment variable; never commit it.
- Set `TELEGRAM_ALLOWED_USER_IDS` to the owner's numeric Telegram user ID.
- The bot refuses to start without an allowlist.
- `BOT_MODE` must be `paper`; any other value is rejected.
- Never share the token in chat or source control.

## Local launch
1. Install: `python -m pip install -r requirements.txt`
2. Set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_ALLOWED_USER_IDS`.
3. Run: `python run_telegram_bot.py`

A persistent host is required for 24/7 availability. No paid hosting is configured or purchased.

## Research validation
The strategy benchmark workflow compares six strategies on shared BTC/ETH/SOL M15 public candles, uses a chronological 60% training / 40% untouched out-of-sample split, deducts modeled fees and slippage, and ranks candidates strictly by out-of-sample net R. Eligibility requires positive OOS net R, Profit Factor above 1 and at least 30 OOS trades. A single split is preliminary and not proof of durable profitability.

## Next integration gates
1. Validate results across additional periods and market regimes.
2. Add LBank market data and MT5/Forex data adapters.
3. Persist every paper signal and closed trade, including losses, with costs applied.
4. Run forward paper trading and compare live fills/spreads to backtest assumptions.
5. Keep live execution disabled until independent out-of-sample and forward paper tests pass.
