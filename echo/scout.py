"""Scout: deterministic screener. No LLM, so it costs nothing to run every minute.

Finds LONG candidates with (a) an up-day volume spike and/or (b) a breakout above the prior N-day high,
after liquidity/price/overextension filters. It nominates; the swarm and gate decide.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .config import Config
from .data import MarketData, features
from .schemas import Direction, Opportunity


@dataclass
class Hit:
    opportunity: Opportunity
    features: dict
    triggers: list[str]
    rank: float


@dataclass
class Scout:
    data: MarketData
    cfg: Config
    _seen: dict[str, datetime] = field(default_factory=dict)

    async def scan(self, now: datetime, exclude: set[str] | None = None) -> list[Hit]:
        sc, g = self.cfg.scout, self.cfg.gate
        exclude = exclude or set()
        todo = [s for s in sc.watchlist if s not in exclude and not self._cooling(s, now)]
        if not todo:
            return []
        bars = await self.data.daily_bars(todo, sc.lookback_days)
        hits: list[Hit] = []
        for sym in todo:
            try:
                price, ts = await self.data.latest_trade(sym)
            except Exception:
                continue  # no price, no candidate
            if (now - ts).total_seconds() > g.max_input_age_sec:
                continue  # stale (market closed / illiquid): the gate would reject it anyway
            f = features(bars.get(sym, []), price)
            if f is None or price < sc.min_price or f["avg_dollar_volume_20d"] < sc.min_avg_dollar_volume:
                continue
            if f["rsi14"] is not None and f["rsi14"] > sc.max_rsi:
                continue  # overextended: don't chase
            trig: list[str] = []
            if f["volume_ratio"] and f["volume_ratio"] >= sc.volume_spike_x and price > f["today_open"]:
                trig.append(f"volume_spike({f['volume_ratio']:.1f}x)")
            if price > f["prior_20d_high"]:
                trig.append(f"breakout_20d(+{f['pct_vs_prior_20d_high']:.2f}%)")
            if not trig:
                continue
            opp = Opportunity(asset=sym, direction=Direction.LONG, trigger="+".join(trig),
                              entry_price=price, price_timestamp=ts)
            hits.append(Hit(opp, f, trig, len(trig) * 10 + (f["volume_ratio"] or 0)))
        hits.sort(key=lambda h: h.rank, reverse=True)
        hits = hits[: sc.max_opportunities]
        for h in hits:
            self._seen[h.opportunity.asset] = now
        return hits

    def _cooling(self, sym: str, now: datetime) -> bool:
        t = self._seen.get(sym)
        return bool(t and now - t < timedelta(minutes=self.cfg.scout.cooldown_min))
