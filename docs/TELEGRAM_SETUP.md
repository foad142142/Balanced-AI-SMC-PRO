# Telegram control panel (paper mode)

## Current scope
Persian commands: /start, /status, /report, /help. This is currently a control/status shell only. It does not yet connect to live market data, create signals, or place orders.

## Security
- Keep the bot token in an environment variable; never commit it.
- Set TELEGRAM_ALLOWED_USER_IDS to the owner's numeric Telegram user ID.
- The bot refuses to start without an allowlist.
- BOT_MODE must be paper; any other value is rejected.
- Never share the token in chat or source control.

## Local launch
1. Install: python -m pip install -r requirements.txt
2. Set TELEGRAM_BOT_TOKEN and TELEGRAM_ALLOWED_USER_IDS.
3. Run: python run_telegram_bot.py

A persistent host is required for 24/7 availability. No paid hosting is configured or purchased.

## Next integration gates
1. Validated market-data adapter and stale-data checks.
2. Connect hierarchical H4/H1/M15/M5 decision engine.
3. Persist every paper signal and closed trade, including losses.
4. Calculate net results after fees, spread, slippage and futures funding.
5. Keep live execution disabled until independent out-of-sample and forward paper tests pass.
