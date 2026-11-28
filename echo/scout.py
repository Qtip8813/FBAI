"""Scout: deterministic screener. No LLM, so it costs nothing to run every minute.

Finds LONG candidates with (a) an up-day volume spike and/or (b) a breakout above the prior N-day high,
after liquidity/price/overextension filters. It nominates; the swarm and gate decide.
Every scan also records `last_table`: one row per watchlist symbol with the reason it was or wasn't picked.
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
    day: str = ""
    day_count: int = 0
    last_table: list[dict] = field(default_factory=list)

    # persistence -------------------------------------------------------
    def export(self) -> dict:
        return {"seen": {k: v.isoformat() for k, v in self._seen.items()}, "day": self.day, "day_count": self.day_count}

    def load(self, d: dict) -> None:
        self._seen = {k: datetime.fromisoformat(v) for k, v in d.get("seen", {}).items()}
        self.day, self.day_count = d.get("day", ""), d.get("day_count", 0)

    # scan --------------------------------------------------------------
    async def scan(self, now: datetime, exclude: set[str] | None = None) -> list[Hit]:
        sc, g = self.cfg.scout, self.cfg.gate
        exclude = exclude or set()
        today = now.date().isoformat()
        if self.day != today:
            self.day, self.day_count = today, 0
        table: dict[str, dict] = {s: {"symbol": s, "status": "pending"} for s in sc.watchlist}
        self.last_table = list(table.values())

        todo = []
        for s in sc.watchlist:
            if s in exclude:
                table[s]["status"] = "held"
            elif self._cooling(s, now):
                table[s]["status"] = "cooldown"
            else:
                todo.append(s)
        if not todo:
            return []
        bars = await self.data.daily_bars(todo, sc.lookback_days)
        hits: list[Hit] = []
        for sym in todo:
            row = table[sym]
            try:
                price, ts = await self.data.latest_trade(sym)
            except Exception:
                row["status"] = "no price"
                continue
            row["price"] = round(price, 2)
            f = features(bars.get(sym, []), price)
            if f:
                row.update(volume_ratio=f["volume_ratio"], rsi14=f["rsi14"],
                           vs_20d_high=f["pct_vs_prior_20d_high"], atr_pct=f["atr14_pct"])
            if (now - ts).total_seconds() > g.max_input_age_sec:
                row["status"] = "stale price"  # market closed / illiquid: the gate would reject it anyway
                continue
            if f is None:
                row["status"] = "no history"
                continue
            if price < sc.min_price:
                row["status"] = "price too low"
                continue
            if f["avg_dollar_volume_20d"] < sc.min_avg_dollar_volume:
                row["status"] = "illiquid"
                continue
            if f["rsi14"] is not None and f["rsi14"] > sc.max_rsi:
                row["status"] = "overextended"  # don't chase
                continue
            trig: list[str] = []
            if f["volume_ratio"] and f["volume_ratio"] >= sc.volume_spike_x and price > f["today_open"]:
                trig.append(f"volume_spike({f['volume_ratio']:.1f}x)")
            if price > f["prior_20d_high"]:
                trig.append(f"breakout_20d(+{f['pct_vs_prior_20d_high']:.2f}%)")
            if not trig:
                row["status"] = "no trigger"
                continue
            row["status"] = "TRIGGER " + "+".join(trig)
            opp = Opportunity(asset=sym, direction=Direction.LONG, trigger="+".join(trig),
                              entry_price=price, price_timestamp=ts)
            hits.append(Hit(opp, f, trig, len(trig) * 10 + (f["volume_ratio"] or 0)))
        hits.sort(key=lambda h: h.rank, reverse=True)
        room = max(0, sc.max_candidates_per_day - self.day_count)
        if room == 0 and hits:
            for h in hits:
                table[h.opportunity.asset]["status"] = "daily budget reached"
        hits = hits[: min(sc.max_opportunities, room)]
        for h in hits:
            self._seen[h.opportunity.asset] = now
        self.day_count += len(hits)
        self.last_table = list(table.values())
        return hits

    def _cooling(self, sym: str, now: datetime) -> bool:
        t = self._seen.get(sym)
        return bool(t and now - t < timedelta(minutes=self.cfg.scout.cooldown_min))
