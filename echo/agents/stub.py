from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from ..schemas import AgentReport, Bias, RiskReport
from .base import AnalysisContext


class StubAgent:
    """Deterministic agent for tests and dry runs (no API calls, no cost)."""

    def __init__(self, role: str, bias: Bias = Bias.BULLISH, score: float = 90,
                 veto: str = "NO", stop_loss_pct: float = 1.5, delay: float = 0.0,
                 error: Exception | None = None, asset: str | None = None):
        self.role, self.bias, self.score, self.veto = role, bias, score, veto
        self.stop_loss_pct, self.delay, self.error, self.asset = stop_loss_pct, delay, error, asset

    async def analyze(self, ctx: AnalysisContext) -> AgentReport:
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        base = dict(agent_id=f"stub_{self.role}", role=self.role, timestamp=datetime.now(timezone.utc),
                    asset=self.asset or ctx.opportunity.asset, bias=self.bias,
                    confidence_score=self.score, reasoning="stub")
        if self.role == "risk":
            return RiskReport(**base, veto=self.veto, stop_loss_pct=self.stop_loss_pct)
        return AgentReport(**base)
