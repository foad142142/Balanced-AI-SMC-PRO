"""Read-only LBank V3 public market data client."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import requests

BASE_URL = "https://openapi.lbank.com"
SUPPORTED_CATEGORIES = frozenset({"spot", "linear"})
SUPPORTED_INTERVALS = frozenset({
    "1m", "3m", "5m", "15m", "30m", "1h", "2h", "4h",
    "6h", "8h", "12h", "1d", "1w", "1o", "3o",
})


class MarketDataError(RuntimeError):
    """Raised when LBank returns an invalid or unsuccessful response."""


@dataclass(frozen=True)
class Candle:
    timestamp_ms: int
    open: float
    high: float
    low: float
    close: float
    volume: float


@dataclass(frozen=True)
class Ticker:
    symbol: str
    last_price: float
    change_24h_pct: float


class LBankMarketData:
    """Public spot and linear-futures data; no API key and no order methods."""

    def __init__(self, base_url: str = BASE_URL, timeout: float = 10.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()

    @staticmethod
    def _normalize_symbol(symbol: str, category: str) -> str:
        if not symbol or not symbol.strip():
            raise ValueError("symbol is required")
        compact = symbol.strip().replace("/", "").replace("_", "")
        if not compact.isalnum():
            raise ValueError("symbol contains unsupported characters")
        if category == "spot":
            compact = compact.lower()
            if compact.endswith("usdt"):
                return compact[:-4] + "_usdt"
            return compact
        return compact.upper()

    @staticmethod
    def _extract_list(payload: Any) -> list[dict[str, Any]]:
        if not isinstance(payload, dict):
            raise MarketDataError("Unexpected LBank response format")
        if payload.get("code") != 200:
            raise MarketDataError(
                f"LBank error {payload.get('code')}: "
                f"{payload.get('message', 'request failed')}"
            )
        data = payload.get("data")
        rows = data.get("list") if isinstance(data, dict) else data
        if not isinstance(rows, list):
            raise MarketDataError("Unexpected LBank data.list response format")
        return rows

    def _post(self, endpoint: str, payload: dict[str, Any]) -> Any:
        try:
            response = self.session.post(
                f"{self.base_url}/api/v3/market/{endpoint}",
                json=payload,
                headers={"Content-Type": "application/json"},
                timeout=self.timeout,
            )
            response.raise_for_status()
            return response.json()
        except requests.RequestException as exc:
            raise MarketDataError(f"LBank market request failed: {exc}") from exc
        except ValueError as exc:
            raise MarketDataError("LBank returned invalid JSON") from exc

    def get_klines(
        self,
        symbol: str = "BTCUSDT",
        interval: str = "15m",
        category: str = "spot",
        limit: int = 300,
    ) -> list[Candle]:
        if category not in SUPPORTED_CATEGORIES:
            raise ValueError("category must be 'spot' or 'linear'")
        if interval not in SUPPORTED_INTERVALS:
            raise ValueError(f"Unsupported interval: {interval}")
        if not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")

        rows = self._extract_list(self._post("kline", {
            "category": category,
            "symbol": self._normalize_symbol(symbol, category),
            "interval": interval,
            "limit": limit,
        }))
        candles = []
        try:
            for row in rows:
                candles.append(Candle(
                    timestamp_ms=int(row["timestamp"]),
                    open=float(row["open"]),
                    high=float(row["high"]),
                    low=float(row["low"]),
                    close=float(row["close"]),
                    volume=float(row["qty"]),
                ))
        except (KeyError, TypeError, ValueError) as exc:
            raise MarketDataError("Invalid candle fields in LBank response") from exc
        return sorted(candles, key=lambda candle: candle.timestamp_ms)

    async def get_ticker_async(self, symbol: str = "BTCUSDT", category: str = "spot") -> Ticker:
        import asyncio
        return await asyncio.to_thread(self.get_ticker, symbol, category)

    async def get_klines_async(self, symbol: str = "BTCUSDT", interval: str = "15m", category: str = "spot", limit: int = 300) -> list[Candle]:
        import asyncio
        return await asyncio.to_thread(self.get_klines, symbol, interval, category, limit)

    def get_ticker(self, symbol: str = "BTCUSDT", category: str = "spot") -> Ticker:
        if category not in SUPPORTED_CATEGORIES:
            raise ValueError("category must be 'spot' or 'linear'")
        rows = self._extract_list(self._post("tickers", {
            "category": category,
            "symbols": [self._normalize_symbol(symbol, category)],
        }))
        if not rows:
            raise MarketDataError("LBank returned no ticker for this symbol")
        row = rows[0]
        try:
            return Ticker(
                symbol=str(row["symbol"]),
                last_price=float(row["lastPrice"]),
                change_24h_pct=float(row["price24hPcnt"]) * 100,
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise MarketDataError("Invalid ticker fields in LBank response") from exc
