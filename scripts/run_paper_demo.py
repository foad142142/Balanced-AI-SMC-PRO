"""One-shot live-market-to-paper-demo runner. No real orders are possible."""
import argparse
import json

from balanced_smc.data_binance import fetch_closed_candles
from balanced_smc.engine import analyze
from balanced_smc.paper import PaperBroker


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--symbol", default="BTCUSDT")
    parser.add_argument("--timeframe", choices=["M5", "M15", "H1", "H4"], default="M15")
    parser.add_argument("--database", default="paper_trading.db")
    args = parser.parse_args()
    candles = fetch_closed_candles(args.symbol, args.timeframe)
    result = analyze(candles, timeframe=args.timeframe, minimum_score=80).to_dict()
    broker = PaperBroker(args.database)
    try:
        # Process exits first; then consider a new signal from the latest closed candle.
        closed = broker.process_candle(args.symbol, candles[-1])
        opened = broker.open_from_signal(args.symbol, result, candles[-1])
        print(json.dumps({"symbol": args.symbol, "timeframe": args.timeframe,
                          "analysis": result, "opened_trade_id": opened,
                          "closed_trade_ids": closed, "account": broker.snapshot()},
                         indent=2, ensure_ascii=False))
    finally:
        broker.close()


if __name__ == "__main__":
    main()
