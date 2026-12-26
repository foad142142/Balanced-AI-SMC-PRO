# LBank Futures scheduled paper monitor

This monitor is research/paper-only. It reads public LBank V3 **linear futures**
candles and sends a Telegram alert only when a new qualifying paper setup appears.
It never submits orders and does not need an LBank API key.

## What it checks

- LBank V3 `POST /api/v3/market/kline`, with `category=linear`.
- Closed M5, M15, H1 and H4 candles only; stale or malformed data stops the run.
- Existing hierarchical SMC/price-action engine, minimum evidence score 80/100.
- Additional Wilder ADX(14) gate: both H1 and M15 must be at least 20.
- Telegram alert is suppressed while the same direction remains continuously active.
  A NO TRADE state resets the alert latch, so a later fresh setup can alert again.
- No exchange trading endpoint, API key, order placement, or leverage setting is used.

## Required GitHub Actions secrets

After the pull request has been reviewed and merged into the repository's default
branch, add these repository Actions secrets:

1. `TELEGRAM_BOT_TOKEN`: the token of the Telegram bot that should send alerts.
2. `TELEGRAM_CHAT_ID`: the private chat ID or group chat ID that should receive alerts.

Do not put either value in source files, commits, issues, or chat messages. The
workflow reads them only from GitHub Actions secrets. No LBank API credentials
are needed because the market-data endpoint is public.

Optional repository Actions variable:
- `MONITOR_SYMBOL`: a USDT linear contract, default `BTCUSDT`.

## Activation and limitations

- Scheduled workflows run from the repository's default branch. The five-minute
  schedule therefore becomes active only after the change reaches that branch.
- GitHub scheduled starts are best-effort and can be delayed; this is not a
  guaranteed real-time feed or 24/7 trading server.
- The alert-state file is persisted using the GitHub Actions cache. Cache eviction
  can reset duplicate suppression, so an occasional repeated alert is possible.
- First run after enabling the schedule may need a manual `workflow_dispatch`.
- The existing Telegram bot process in Floot is not changed by this workflow.
  These alerts are a separate scheduled workflow that talks directly to Telegram.
- This is not a profitability claim. Paper results, fees, funding, spread,
  slippage, and out-of-sample validation must be evaluated before any live use.

## Manual test

After merge and after adding the two secrets, open Actions → LBank Futures paper
monitor → Run workflow. Inspect the run log. A NO TRADE result is normal; it means
the filters did not all pass. Do not lower thresholds merely to force a signal.
