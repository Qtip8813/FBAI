"""One trading cycle: scout -> (per candidate) news -> swarm -> gate -> execute."""
from __future__ import annotations

from datetime import datetime, timezone

from .agents.base import AnalysisContext
from .data import MarketData
from .orchestrator import Echo
from .scout import Scout


async def cycle(scout: Scout, echo: Echo, data: MarketData) -> list:
    cfg = echo.cfg
    held: set[str] = set()
    if echo.broker:
        try:
            held = await echo.broker.open_symbols()
        except Exception:
            return []  # can't see positions => don't trade
        await echo.broker.reconcile()  # never leave a position unprotected
        if len(held) >= cfg.risk_management.max_open_positions:
            return []
    out = []
    for hit in await scout.scan(datetime.now(timezone.utc), exclude=held):
        try:
            news = await data.news(hit.opportunity.asset)
        except Exception:
            news = []  # macro agent will see no news and should say NEUTRAL
        ctx = AnalysisContext(opportunity=hit.opportunity, market_data=hit.features, untrusted_text=news)
        decision, result = await echo.run(hit.opportunity, ctx)
        out.append((decision, result))
        if result and result.ok:
            break  # one new position per cycle
    return out
