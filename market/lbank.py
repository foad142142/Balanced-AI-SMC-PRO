"""Public LBank market-data client (no API credentials required)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import requests


BASE_URL = "https://www.lbank.info"
SUPPORTED_CATEGORIES = frozenset({"spot", "linear"})
SUPPORTED_INTERVALS = frozenset({
    "1m", "3m", "5m", "15m", "30m", "1h", "2h", "4h",
    "6h", "8h", "12h", "1d", "1w",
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


class LBankMarketData:
    """Read-only LBank market data client for spot and linear futures."""

    def __init__(self, base_url: str = BASE_URL, timeout: float = 10.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()

    @staticmethod
    def _validate(category: str, symbol: str, interval: str, limit: int) -> None:
        if category not in SUPPORTED_CATEGORIES:
            raise ValueError("category must be 'spot' or 'linear'")
        if not symbol or not symbol.strip():
            raise ValueError("symbol is required")
        if interval not in SUPPORTED_INTERVALS:
            raise ValueError(f"Unsupported interval: {interval}")
        if not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")

    @staticmethod
    def _extract_rows(payload: Any) -> list[dict[str, Any]]:
        if isinstance(payload, list):
            rows = payload
        elif isinstance(payload, dict):
            if payload.get("error_code") not in (None, 0, "0"):
                raise MarketDataError(
                    f"LBank error {payload.get('error_code')}: "
                    f"{payload.get('msg', 'request failed')}"
                )
            rows = payload.get("data", payload.get("result"))
        else:
            rows = None

        if not isinstance(rows, list):
            raise MarketDataError("Unexpected LBank kline response format")
        return rows

    @staticmethod
    def _to_candle(row: dict[str, Any]) -> Candle:
        try:
            # v3 market/kline returns named fields; legacy arrays are not accepted
            # here so schema changes fail visibly rather than mislabel OHLC values.
            return Candle(
                timestamp_ms=int(row["timestamp"]),
                open=float(row["open"]),
                high=float(row["high"]),
                low=float(row["low"]),
                close=float(row["close"]),
                volume=float(row["qty"]),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise MarketDataError("Invalid candle fields in LBank response") from exc

    def get_klines(
        self,
        symbol: str = "BTCUSDT",
        interval: str = "15m",
        category: str = "spot",
        limit: int = 300,
    ) -> list[Candle]:
        """Fetch recent candles. category='linear' selects futures market data."""
        self._validate(category, symbol, interval, limit)
        url = f"{self.base_url}/api/v3/market/kline"
        normalized_symbol = symbol.strip().replace("/", "").replace("_", "")
        if not normalized_symbol.isalnum():
            raise ValueError("symbol contains unsupported characters")
        if category == "spot":
            normalized_symbol = normalized_symbol.lower()
            if normalized_symbol.endswith("usdt"):
                normalized_symbol = normalized_symbol[:-4] + "_usdt"
        else:
            normalized_symbol = normalized_symbol.upper()
        params = {
            "category": category,
            "symbol": normalized_symbol,
            "interval": interval,
            "limit": limit,
        }
        try:
            response = self.session.post(url, data=params, timeout=self.timeout)
            response.raise_for_status()
            payload = response.json()
        except requests.RequestException as exc:
            raise MarketDataError(f"LBank market request failed: {exc}") from exc
        except ValueError as exc:
            raise MarketDataError("LBank returned invalid JSON") from exc

        rows = self._extract_rows(payload)
        candles = [self._to_candle(row) for row in rows]
        return sorted(candles, key=lambda candle: candle.timestamp_ms)
