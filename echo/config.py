from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field


class _C(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SystemCfg(_C):
    mode: Literal["paper", "live", "backtest"] = "paper"
    starting_equity: float = Field(20.0, gt=0)
    long_only: bool = True


class GateCfg(_C):
    live_research_threshold: float = 85
    paper_research_threshold: float = 60
    risk_score_threshold: float = 70
    require_direction_agreement: bool = True
    agent_ttl_sec: float = 30
    max_input_age_sec: float = 60


class RiskCfg(_C):
    risk_per_trade_pct: float = Field(1.0, gt=0, le=5)
    max_position_pct: float = Field(50.0, gt=0, le=100)
    min_notional_usd: float = 1.0
    default_stop_loss_pct: float = 1.5
    slippage_protection_pct: float = 0.5


class BreakerCfg(_C):
    max_consecutive_losses: int = 3
    session_drawdown_limit_pct: float = 4.0
    max_drawdown_pct: float = 5.0
    cooldown_period_hours: float = 4.0


class LLMCfg(_C):
    provider: str = "anthropic"
    default_model: str = "claude-opus-5-5"
    effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"


class BrokerCfg(_C):
    provider: str = "alpaca"
    paper: bool = True  # live endpoint additionally requires env ECHO_ALLOW_LIVE_BROKER=yes
    fill_timeout_sec: float = 15
    poll_interval_sec: float = 0.5
    require_market_open: bool = True


class JournalCfg(_C):
    dir: str = "journal"


class Config(_C):
    system: SystemCfg = SystemCfg()
    gate: GateCfg = GateCfg()
    risk_management: RiskCfg = RiskCfg()
    circuit_breakers: BreakerCfg = BreakerCfg()
    llm: LLMCfg = LLMCfg()
    broker: BrokerCfg = BrokerCfg()
    journal: JournalCfg = JournalCfg()


def load_config(path: str | Path = "config.yaml") -> Config:
    data = yaml.safe_load(Path(path).read_text()) or {}
    return Config.model_validate(data)
