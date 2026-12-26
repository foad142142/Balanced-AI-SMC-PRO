"""Scheduled LBank linear-futures monitor. Research/paper alerts only."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from urllib.request import Request, urlopen

from balanced_smc.lbank_data import fetch_linear_klines, SUPPORTED_INTERVALS
from balanced_smc.monitoring import calculate_adx, signal_state
from balanced_smc.multi_timeframe import analyze_hierarchical

FRAMES = {"H4": "4h", "H1": "1h", "M15": "15m", "M5": "5m"}


def _fresh(candles: list[dict], interval: str, now_ms: int) -> bool:
    duration = SUPPORTED_INTERVALS[interval]
    age = now_ms - (int(candles[-1]["open_time"]) + duration)
    return 0 <= age <= 3 * duration


def _send_telegram(token: str, chat_id: str, message: str) -> None:
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    body = json.dumps({
        "chat_id": chat_id,
        "text": message,
        "disable_web_page_preview": True,
    }).encode("utf-8")
    request = Request(url, data=body, headers={"Content-Type": "application/json"},
                      method="POST")
    with urlopen(request, timeout=20) as response:
        result = json.loads(response.read().decode("utf-8"))
    if not isinstance(result, dict) or result.get("ok") is not True:
        raise RuntimeError(f"Telegram rejected the alert: {result!r}")


def _format_alert(symbol: str, result: dict, adx_h1: float, adx_m15: float) -> str:
    direction = "خرید آزمایشی" if result["signal"] == "PAPER_BUY" else "فروش آزمایشی"
    return "\n".join([
        f"هشدار پژوهشی فیوچرز LBank — {symbol}",
        f"وضعیت: {direction}",
        f"امتیاز شواهد: {result['score']}/100 (حداقل 80)",
        f"ADX یک‌ساعته: {adx_h1:.1f} | ADX پانزده‌دقیقه: {adx_m15:.1f}",
        f"قیمت مرجع: {result['entry']:.8g}",
        f"حدضرر محاسباتی: {result['stop_loss']:.8g}",
        f"هدف اول: {result['take_profit_1']:.8g}",
        f"هدف دوم: {result['take_profit_2']:.8g}",
        "داده: کندل‌های بسته‌شده قرارداد خطی LBank",
        "این فقط هشدار دمو/پژوهشی است؛ هیچ سفارش واقعی ثبت نشده است.",
    ])


def run(symbol: str, state_file: Path) -> int:
    symbol = symbol.upper().strip()
    if not symbol.isalnum() or not symbol.endswith("USDT"):
        raise ValueError("MONITOR_SYMBOL must be a USDT linear contract such as BTCUSDT")
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        raise RuntimeError("Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID as GitHub Actions secrets")

    import time
    now_ms = int(time.time() * 1000)
    market_data: dict[str, list[dict]] = {}
    for timeframe, interval in FRAMES.items():
        candles = fetch_linear_klines(symbol, interval, 300, now_ms=now_ms)
        if not _fresh(candles, interval, now_ms):
            raise RuntimeError(f"Stale {timeframe} LBank candles; refusing to analyze")
        market_data[timeframe] = candles

    result = analyze_hierarchical(market_data, minimum_score=80)
    adx_h1 = calculate_adx(market_data["H1"], 14)
    adx_m15 = calculate_adx(market_data["M15"], 14)
    current_state = signal_state(result, adx_h1, adx_m15, minimum_adx=20.0)

    state_file.parent.mkdir(parents=True, exist_ok=True)
    try:
        previous = json.loads(state_file.read_text(encoding="utf-8"))
        previous_state = str(previous.get("last_state", "NO_TRADE"))
    except (OSError, ValueError, AttributeError):
        previous_state = "NO_TRADE"

    if current_state in ("PAPER_BUY", "PAPER_SELL") and current_state != previous_state:
        _send_telegram(token, chat_id, _format_alert(symbol, result, adx_h1, adx_m15))
        print(f"Sent new {current_state} paper alert for {symbol}.")
    elif current_state in ("PAPER_BUY", "PAPER_SELL"):
        print(f"Suppressed repeated {current_state} alert; state has not changed.")
    else:
        print(
            f"NO TRADE | score={result.get('score')} | "
            f"ADX H1={adx_h1:.2f} M15={adx_m15:.2f}"
        )

    state_file.write_text(json.dumps({
        "last_state": current_state,
        "symbol": symbol,
        "decision_time_ms": result.get("decision_time_ms"),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="LBank Futures paper signal monitor")
    parser.add_argument("--symbol", default=os.getenv("MONITOR_SYMBOL", "BTCUSDT"))
    parser.add_argument("--state-file", default="data/lbank_monitor_state.json")
    args = parser.parse_args()
    try:
        return run(args.symbol, Path(args.state_file))
    except Exception as exc:
        print(f"Monitor failed closed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
