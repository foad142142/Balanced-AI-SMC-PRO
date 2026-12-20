"""Persistent, long-only-per-symbol paper execution ledger. Never sends exchange orders."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Mapping


class PaperBroker:
    def __init__(self, database: str | Path = "paper_trading.db", initial_cash: float = 10_000.0,
                 risk_fraction: float = 0.01, fee_bps: float = 5.0, slippage_bps: float = 2.0):
        if initial_cash <= 0 or not 0 < risk_fraction <= 0.02:
            raise ValueError("initial_cash must be positive and risk_fraction in (0, 0.02]")
        if fee_bps < 0 or slippage_bps < 0:
            raise ValueError("cost assumptions cannot be negative")
        self.db = sqlite3.connect(str(database))
        self.db.row_factory = sqlite3.Row
        self.risk_fraction, self.fee_rate = risk_fraction, fee_bps / 10_000
        self.slippage_rate = slippage_bps / 10_000
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS account (
          id INTEGER PRIMARY KEY CHECK(id=1), cash REAL NOT NULL, initial_cash REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS trades (
          id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL, timeframe TEXT NOT NULL,
          side TEXT NOT NULL, status TEXT NOT NULL, opened_at TEXT NOT NULL, closed_at TEXT,
          entry REAL NOT NULL, stop REAL NOT NULL, target REAL NOT NULL, quantity REAL NOT NULL,
          entry_fee REAL NOT NULL, exit_price REAL, exit_fee REAL, pnl REAL, exit_reason TEXT,
          score INTEGER NOT NULL, reasons TEXT NOT NULL);
        """)
        self.db.execute("INSERT OR IGNORE INTO account(id,cash,initial_cash) VALUES(1,?,?)",
                        (initial_cash, initial_cash))
        self.db.commit()

    def _cash(self) -> float:
        return float(self.db.execute("SELECT cash FROM account WHERE id=1").fetchone()[0])

    def snapshot(self) -> dict[str, Any]:
        row = self.db.execute("SELECT cash,initial_cash FROM account WHERE id=1").fetchone()
        trades = self.db.execute("SELECT COUNT(*) n, SUM(CASE WHEN pnl>0 THEN 1 ELSE 0 END) wins, "
                                 "COALESCE(SUM(pnl),0) net FROM trades WHERE status='CLOSED'").fetchone()
        open_count = self.db.execute("SELECT COUNT(*) FROM trades WHERE status='OPEN'").fetchone()[0]
        return {"cash": row["cash"], "initial_cash": row["initial_cash"],
                "closed_trades": trades["n"], "wins": trades["wins"] or 0,
                "net_pnl": trades["net"], "open_positions": open_count}

    def open_from_signal(self, symbol: str, analysis: Mapping[str, Any],
                         candle: Mapping[str, Any]) -> int | None:
        signal = analysis.get("signal")
        side = "BUY" if signal == "PAPER_BUY" else "SELL" if signal == "PAPER_SELL" else None
        # This demo is backed by Binance Spot only; do not simulate unborrowed short sales.
        if side != "BUY" or int(analysis.get("score", 0)) < 80:
            return None
        entry, stop = float(analysis["entry"]), float(analysis["stop_loss"])
        target = float(analysis["take_profit_1"])
        if not all(map(lambda x: x > 0, (entry, stop, target))):
            return None
        if (side == "BUY" and not stop < entry < target) or (side == "SELL" and not target < entry < stop):
            return None
        if self.db.execute("SELECT 1 FROM trades WHERE symbol=? AND status='OPEN'", (symbol,)).fetchone():
            return None
        fill = entry * (1 + self.slippage_rate if side == "BUY" else 1 - self.slippage_rate)
        risk_per_unit = abs(fill - stop)
        equity = self._cash()
        # Risk-based sizing is capped by available spot cash; this prototype does not use leverage.
        risk_sized_qty = equity * self.risk_fraction / risk_per_unit
        cash_limited_qty = equity / (fill * (1 + self.fee_rate))
        qty = min(risk_sized_qty, cash_limited_qty)
        notional = qty * fill
        fee = notional * self.fee_rate
        if qty <= 0 or notional + fee > equity:
            return None
        # Reserve the full simulated notional plus entry fee; no real funds are involved.
        self.db.execute("UPDATE account SET cash=cash-? WHERE id=1", (notional + fee,))
        cur = self.db.execute(
            "INSERT INTO trades(symbol,timeframe,side,status,opened_at,entry,stop,target,quantity,"
            "entry_fee,score,reasons) VALUES(?,?,?,'OPEN',?,?,?,?,?,?,?,?)",
            (symbol, str(analysis.get("timeframe", "")), side, str(candle.get("close_time", candle.get("open_time", ""))),
             fill, stop, target, qty, fee, int(analysis["score"]), json.dumps(analysis.get("reasons", []))))
        self.db.commit()
        return int(cur.lastrowid)

    def process_candle(self, symbol: str, candle: Mapping[str, Any]) -> list[int]:
        """Close positions on SL/TP; if both touched in one bar, conservatively assume SL first."""
        closed = []
        rows = self.db.execute("SELECT * FROM trades WHERE symbol=? AND status='OPEN'", (symbol,)).fetchall()
        for trade in rows:
            high, low = float(candle["high"]), float(candle["low"])
            if trade["side"] == "BUY":
                reason = "STOP" if low <= trade["stop"] else "TARGET" if high >= trade["target"] else None
                raw_exit = trade["stop"] if reason == "STOP" else trade["target"]
                exit_price = raw_exit * (1 - self.slippage_rate)
                gross = (exit_price - trade["entry"]) * trade["quantity"]
            else:
                reason = "STOP" if high >= trade["stop"] else "TARGET" if low <= trade["target"] else None
                raw_exit = trade["stop"] if reason == "STOP" else trade["target"]
                exit_price = raw_exit * (1 + self.slippage_rate)
                gross = (trade["entry"] - exit_price) * trade["quantity"]
            if reason is None:
                continue
            fee = exit_price * trade["quantity"] * self.fee_rate
            net = gross - trade["entry_fee"] - fee
            # Release reserved entry notional and add gross P&L less exit fee.
            released_cash = trade["entry"] * trade["quantity"] + gross - fee
            self.db.execute("UPDATE account SET cash=cash+? WHERE id=1", (released_cash,))
            self.db.execute("UPDATE trades SET status='CLOSED',closed_at=?,exit_price=?,exit_fee=?,"
                            "pnl=?,exit_reason=? WHERE id=?",
                            (str(candle.get("close_time", candle.get("open_time", ""))),
                             exit_price, fee, net, reason, trade["id"]))
            closed.append(int(trade["id"]))
        self.db.commit()
        return closed

    def close(self) -> None:
        self.db.close()
