"""Typed contracts between agents, gate, and risk engine.

Everything an LLM agent returns is parsed into these models. Anything that fails
validation is rejected (fail-closed); nothing downstream ever sees raw model text.
"""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Bias(str, Enum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"


class Direction(str, Enum):
    LONG = "LONG"
    SHORT = "SHORT"


class Action(str, Enum):
    REJECT = "REJECT"
    PAPER = "PAPER"
    LIVE = "LIVE"


class Code(str, Enum):
    FC_TIMEOUT = "FC_TIMEOUT"
    FC_SCHEMA = "FC_SCHEMA"
    FC_STALE = "FC_STALE"
    FC_DIRECTION = "FC_DIRECTION"
    FC_VETO = "FC_VETO"
    FC_SLIPPAGE = "FC_SLIPPAGE"
    FC_BREAKER = "FC_BREAKER"
    FC_BROKER = "FC_BROKER"
    FC_MODE = "FC_MODE"
    FC_AGENT_ERROR = "FC_AGENT_ERROR"
    FC_RISK_SCORE = "FC_RISK_SCORE"
    FC_LOW_SCORE = "FC_LOW_SCORE"
    PAPER_BELOW_LIVE = "PAPER_BELOW_LIVE"


class Reason(Strict):
    code: Code
    detail: str = ""


class Opportunity(Strict):
    """Output of the Scout: where to look, not a trade decision."""

    asset: str
    direction: Direction
    trigger: str
    entry_price: float = Field(gt=0)
    price_timestamp: datetime  # tz-aware


class AgentReport(Strict):
    agent_id: str
    role: str
    timestamp: datetime  # tz-aware, set by the harness, not by the model
    asset: str
    bias: Bias
    confidence_score: float = Field(ge=0, le=100)
    key_points: list[str] = Field(default_factory=list, max_length=10)
    reasoning: str = Field(default="", max_length=4000)


class RiskReport(AgentReport):
    veto: Literal["YES", "NO"]
    stop_loss_pct: float = Field(gt=0, le=10)


class OrderPlan(Strict):
    notional_usd: float
    stop_price: float
    stop_loss_pct: float
    risk_usd: float


class Decision(Strict):
    asset: str
    direction: Direction
    action: Action
    mode: str
    research_score: float | None = None
    risk_score: float | None = None
    reasons: list[Reason] = Field(default_factory=list)
    order: OrderPlan | None = None
    decided_at: datetime
    reports: list[AgentReport] = Field(default_factory=list)
