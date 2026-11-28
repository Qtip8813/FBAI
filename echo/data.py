"""Market data provider. Deterministic features are computed HERE, in code; LLM agents never fetch or compute data.

Free-tier caveat: Alpaca's default IEX feed covers a fraction of volume, so volume figures are IEX-only.
News headlines are third-party text and must be passed to agents as untrusted data.
"""
from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol

from alpaca.data.enums import DataFeed
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.historical.news import NewsClient
from alpaca.data.requests import NewsRequest, StockBarsRequest, StockLatestTradeRequest
from alpaca.data.timeframe import TimeFrame

from .indicators import atr, rsi, sma


@dataclass(frozen=True)
class Bar:
    ts: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float


class MarketData(Protocol):
    async def daily_bars(self, symbols: list[str], days: int) -> dict[str, list[Bar]]: ...
    async def latest_trade(self, symbol: str) -> tuple[float, datetime]: ...
    async def news(self, symbol: str, limit: int = 8) -> list[str]: ...


def features(bars: list[Bar], price: float) -> dict[str, Any] | None:
    """Features from DAILY bars; bars[-1] is the current (possibly partial) session. None if too little history."""
    if len(bars) < 22:
        return None
    cl, hi, lo = [b.close for b in bars], [b.high for b in bars], [b.low for b in bars]
    vol = [b.volume for b in bars]
    prior = bars[:-1]
    avg_vol = sum(b.volume for b in prior[-20:]) / 20
    high20 = max(b.high for b in prior[-20:])
    a = atr(hi, lo, cl)
    f = {
        "price": round(price, 4), "last_close": round(cl[-1], 4),
        "today_open": round(bars[-1].open, 4), "today_volume": vol[-1],
        "avg_volume_20d": round(avg_vol, 0),
        "volume_ratio": round(vol[-1] / avg_vol, 3) if avg_vol else None,
        "avg_dollar_volume_20d": round(sum(b.close * b.volume for b in prior[-20:]) / 20, 0),
        "prior_20d_high": round(high20, 4), "pct_vs_prior_20d_high": round((price / high20 - 1) * 100, 3),
        "sma20": round(sma(cl, 20), 4), "sma50": round(s, 4) if (s := sma(cl, 50)) else None,
        "rsi14": round(r, 2) if (r := rsi(cl)) is not None else None,
        "atr14": round(a, 4) if a else None, "atr14_pct": round(a / price * 100, 3) if a else None,
        "ret_5d_pct": round((cl[-1] / cl[-6] - 1) * 100, 3), "ret_20d_pct": round((cl[-1] / cl[-21] - 1) * 100, 3),
        "data_notes": "Daily bars only (no intraday). Volume is IEX-feed volume, today's bar may be partial.",
    }
    return f


class AlpacaData:
    def __init__(self, data_client: Any, news_client: Any, feed: DataFeed = DataFeed.IEX):
        self.data, self.news_client, self.feed = data_client, news_client, feed

    @classmethod
    def from_env(cls) -> "AlpacaData":
        k, s = os.environ.get("ALPACA_API_KEY"), os.environ.get("ALPACA_SECRET_KEY")
        if not k or not s:
            raise RuntimeError("ALPACA_API_KEY / ALPACA_SECRET_KEY not set")
        return cls(StockHistoricalDataClient(k, s), NewsClient(k, s))

    async def daily_bars(self, symbols: list[str], days: int = 100) -> dict[str, list[Bar]]:
        req = StockBarsRequest(symbol_or_symbols=symbols, timeframe=TimeFrame.Day, feed=self.feed,
                               start=datetime.now(timezone.utc) - timedelta(days=days))
        res = await asyncio.to_thread(self.data.get_stock_bars, req)
        return {s: [Bar(b.timestamp, b.open, b.high, b.low, b.close, b.volume) for b in bs]
                for s, bs in res.data.items()}

    async def latest_trade(self, symbol: str) -> tuple[float, datetime]:
        res = await asyncio.to_thread(self.data.get_stock_latest_trade,
                                      StockLatestTradeRequest(symbol_or_symbols=symbol, feed=self.feed))
        t = res[symbol]
        return float(t.price), t.timestamp

    async def news(self, symbol: str, limit: int = 8) -> list[str]:
        res = await asyncio.to_thread(self.news_client.get_news, NewsRequest(symbols=symbol, limit=limit))
        items = res.data.get("news", []) if hasattr(res, "data") else []
        return [f"[{n.created_at:%Y-%m-%d %H:%M}] {n.source}: {n.headline}"[:300] for n in items]
