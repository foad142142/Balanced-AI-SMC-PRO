"""Independent SMC/Price Action proof engine; research-only, no execution."""
from __future__ import annotations
from dataclasses import dataclass
from typing import Iterable, Optional

WEIGHTS = {"htf": 20, "structure": 20, "sweep": 15, "fvg": 15,
           "displacement": 10, "local_trend": 10, "order_block": 10}

@dataclass(frozen=True)
class Candle:
    time: str
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0

    @classmethod
    def from_mapping(cls, row):
        c = cls(str(row.get("time", row.get("open_time", ""))),
                *(float(row[k]) for k in ("open", "high", "low", "close")),
                float(row.get("volume", 0)))
        if not (c.low <= min(c.open, c.close) <= max(c.open, c.close) <= c.high):
            raise ValueError("invalid_ohlc_range")
        return c

def ema(values: list[float], period: int) -> list[Optional[float]]:
    if period < 1: raise ValueError("period_must_be_positive")
    out: list[Optional[float]] = [None] * len(values)
    if len(values) < period: return out
    seed = sum(values[:period]) / period
    out[period - 1] = seed
    alpha = 2.0 / (period + 1)
    for i in range(period, len(values)):
        seed = values[i] * alpha + seed * (1 - alpha)
        out[i] = seed
    return out

def atr(candles: list[Candle], period: int = 14) -> Optional[float]:
    if len(candles) < period + 1: return None
    trs = []
    for i in range(1, len(candles)):
        p, c = candles[i - 1], candles[i]
        trs.append(max(c.high-c.low, abs(c.high-p.close), abs(c.low-p.close)))
    return sum(trs[-period:]) / period

def analyze(candles: Iterable[Candle], htf_bias: str = "neutral",
            min_score: int = 81, swing_lookback: int = 20,
            atr_period: int = 14) -> dict:
    cs = list(candles)
    if htf_bias not in {"bullish", "bearish", "neutral"}:
        raise ValueError("htf_bias_must_be_bullish_bearish_or_neutral")
    if not 1 <= min_score <= 100: raise ValueError("min_score_out_of_range")
    if len(cs) < max(atr_period+2, swing_lookback+2, 22):
        return {"decision":"NO_TRADE","reason":"insufficient_history","score":0}
    last = cs[-1]
    prior = cs[-(swing_lookback+1):-1]
    prior_high, prior_low = max(x.high for x in prior), min(x.low for x in prior)
    av = atr(cs, atr_period)
    closes = [x.close for x in cs]
    e9, e21 = ema(closes,9)[-1], ema(closes,21)[-1]
    if av is None or av <= 0 or e9 is None or e21 is None:
        return {"decision":"NO_TRADE","reason":"indicator_unavailable","score":0}
    bull = {
        "htf": htf_bias == "bullish",
        "structure": last.close > prior_high,
        "sweep": last.low < prior_low and last.close > prior_low,
        "fvg": last.low > cs[-3].high,
        "displacement": last.close > last.open and last.close-last.open >= .5*av,
        "local_trend": e9 > e21 and last.close > e9,
        "order_block": cs[-2].close < cs[-2].open and last.close > cs[-2].high,
    }
    bear = {
        "htf": htf_bias == "bearish",
        "structure": last.close < prior_low,
        "sweep": last.high > prior_high and last.close < prior_high,
        "fvg": last.high < cs[-3].low,
        "displacement": last.close < last.open and last.open-last.close >= .5*av,
        "local_trend": e9 < e21 and last.close < e9,
        "order_block": cs[-2].close > cs[-2].open and last.close < cs[-2].low,
    }
    scores = {side: sum(WEIGHTS[k] for k, ok in flags.items() if ok)
              for side, flags in (("BUY",bull),("SELL",bear))}
    side = max(scores, key=scores.get)
    score = scores[side]
    flags = bull if side == "BUY" else bear
    if score < min_score or scores["BUY"] == scores["SELL"]:
        return {"decision":"NO_TRADE","reason":"score_or_direction_gate",
                "score":score,"buy_score":scores["BUY"],
                "sell_score":scores["SELL"],"evidence":flags}
    entry = last.close
    if side == "BUY":
        stop = min(last.low,prior_low)-.25*av
        risk = entry-stop
        targets = [entry+risk*r for r in (1,2,3)]
    else:
        stop = max(last.high,prior_high)+.25*av
        risk = stop-entry
        targets = [entry-risk*r for r in (1,2,3)]
    if risk <= 0: return {"decision":"NO_TRADE","reason":"invalid_risk_distance","score":score}
    return {"decision":side,"reason":"all_gates_passed","score":score,
            "buy_score":scores["BUY"],"sell_score":scores["SELL"],
            "evidence":flags,"entry":entry,"stop_loss":stop,
            "take_profits":targets,"risk_distance":risk,
            "time":last.time,"status":"SIGNAL_ONLY_NOT_AN_ORDER"}
