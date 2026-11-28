from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from ..schemas import AgentReport, Opportunity


@dataclass
class AnalysisContext:
    opportunity: Opportunity
    # Deterministic features computed by OUR code (bars, indicators). LLMs never fetch data.
    market_data: dict = field(default_factory=dict)
    # Untrusted third-party text (headlines, posts). Rendered inside delimiters, treated as data.
    untrusted_text: list[str] = field(default_factory=list)
    # Reports from earlier agents (the Risk Sentinel reviews these).
    prior_reports: list[AgentReport] = field(default_factory=list)


class Agent(Protocol):
    role: str  # "quant" | "macro" | "sentiment" | "risk"

    async def analyze(self, ctx: AnalysisContext) -> AgentReport: ...
