import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from echo.agents.stub import StubAgent
from echo.data import Bar, features
from echo.indicators import atr, rsi, sma
from echo.orchestrator import Echo
from echo.runner import cycle
from echo.scout import Scout
from echo.schemas import Action
from tests.helpers import cfg

NOW = datetime.now(timezone.utc)


def bars(n=40, last_vol=3_000_000, last_close=103.0, last_open=100.0):
    # zig-zag closes so RSI is realistic (a perfectly flat series followed by a jump pins RSI at 100)
    out = [Bar(NOW - timedelta(days=n - i), 100, 101, 99, 100 + (0.5 if i % 2 else -0.5), 1_000_000) for i in range(n - 1)]
    out.append(Bar(NOW, last_open, last_close + 0.5, last_open - 0.5, last_close, last_vol))
    return out


class FakeData:
    def __init__(self, table, prices=None, age=0):
        self.table, self.prices, self.age, self.shift = table, prices or {}, age, timedelta(0)

    async def daily_bars(self, symbols, days): return {s: self.table[s] for s in symbols if s in self.table}
    async def latest_trade(self, s):
        if s not in self.prices: raise KeyError(s)
        return self.prices[s], NOW + self.shift - timedelta(seconds=self.age)
    async def news(self, s, limit=8): return [f"{s} beats estimates"]


def scout_cfg(**kw):
    c = cfg(mode="live")
    return c.model_copy(update={"scout": c.scout.model_copy(update={"watchlist": ["AAA", "BBB"], **kw})})


def scan(data, c=None, exclude=None):
    c = c or scout_cfg()
    return asyncio.run(Scout(data, c).scan(NOW, exclude))


def test_indicators():
    assert sma([1, 2, 3, 4], 2) == 3.5 and sma([1], 2) is None
    assert rsi(list(range(1, 30))) == 100.0           # only gains
    assert rsi([10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 0.5, 0.4, 0.3, 0.2, 0.1]) < 1
    assert atr([2] * 20, [1] * 20, [1.5] * 20) == pytest.approx(1.0)


def test_features_and_short_history():
    f = features(bars(), 103.0)
    assert f["volume_ratio"] == 3.0 and f["prior_20d_high"] == 101 and f["sma20"] > 100
    assert features(bars(10), 100) is None


def test_scout_finds_volume_spike_and_breakout():
    hits = scan(FakeData({"AAA": bars()}, {"AAA": 103.0}))
    assert len(hits) == 1 and hits[0].opportunity.asset == "AAA"
    assert any("volume_spike" in t for t in hits[0].triggers) and any("breakout" in t for t in hits[0].triggers)


def test_scout_filters():
    flat = bars(last_vol=1_000_000, last_close=100.0)
    assert scan(FakeData({"AAA": flat}, {"AAA": 100.0})) == []                       # no trigger
    assert scan(FakeData({"AAA": bars()}, {"AAA": 103.0}, age=300)) == []             # stale price
    assert scan(FakeData({"AAA": bars()}, {"AAA": 103.0}), scout_cfg(min_price=500)) == []
    assert scan(FakeData({"AAA": bars()}, {"AAA": 103.0}), scout_cfg(min_avg_dollar_volume=1e12)) == []
    assert scan(FakeData({"AAA": bars()}, {})) == []                                  # no price feed
    assert scan(FakeData({"AAA": bars()}, {"AAA": 103.0}), exclude={"AAA"}) == []     # already held


def test_scout_cooldown_and_cap():
    d = FakeData({"AAA": bars(), "BBB": bars()}, {"AAA": 103.0, "BBB": 103.0})
    s = Scout(d, scout_cfg(max_opportunities=1))
    assert len(asyncio.run(s.scan(NOW))) == 1
    d.shift = timedelta(minutes=5)
    assert len(asyncio.run(s.scan(NOW + d.shift))) == 1   # other symbol; first is cooling
    d.shift = timedelta(minutes=6)
    assert asyncio.run(s.scan(NOW + d.shift)) == []        # both cooling


def test_scout_skips_overextended():
    up = [Bar(NOW - timedelta(days=40 - i), 100 + i, 101 + i, 99 + i, 100 + i, 1_000_000) for i in range(39)]
    up.append(Bar(NOW, 140, 150, 139, 148, 3_000_000))
    assert scan(FakeData({"AAA": up}, {"AAA": 148.0})) == []   # RSI pinned at 100


def test_cycle_end_to_end_uses_scout_features_and_news():
    seen = {}

    class Spy(StubAgent):
        async def analyze(self, ctx):
            seen[self.role] = ctx
            return await super().analyze(ctx)

    c = scout_cfg()
    data = FakeData({"AAA": bars()}, {"AAA": 103.0})

    async def price(_): return 103.0
    agents = {r: Spy(r) for r in ("quant", "macro", "sentiment", "risk")}
    out = asyncio.run(cycle(Scout(data, c), Echo(c, agents, price), data))
    assert len(out) == 1 and out[0][0].action is Action.LIVE
    assert seen["quant"].market_data["volume_ratio"] == 3.0
    assert seen["macro"].untrusted_text == ["AAA beats estimates"]
