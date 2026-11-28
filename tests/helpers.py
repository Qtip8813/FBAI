from datetime import datetime, timedelta, timezone

from echo.config import Config, load_config
from echo.gate import GateInputs
from echo.schemas import AgentReport, Bias, Direction, Opportunity, RiskReport

NOW = datetime(2026, 11, 28, 15, 0, tzinfo=timezone.utc)


def cfg(**system) -> Config:
    c = load_config("config.yaml")
    if system:
        c = c.model_copy(update={"system": c.system.model_copy(update=system)})
    return c


def opp(**kw) -> Opportunity:
    d = dict(asset="SPY", direction=Direction.LONG, trigger="volume spike", entry_price=100.0, price_timestamp=NOW)
    return Opportunity(**{**d, **kw})


def rep(role, score=90, bias=Bias.BULLISH, age=0, asset="SPY", **kw):
    base = dict(agent_id=f"t_{role}", role=role, timestamp=NOW - timedelta(seconds=age), asset=asset,
                bias=bias, confidence_score=score)
    if role == "risk":
        return RiskReport(**base, veto=kw.get("veto", "NO"), stop_loss_pct=kw.get("stop", 1.5))
    return AgentReport(**base)


def inputs(tech=90, macro=90, sent=90, risk=80, **kw) -> GateInputs:
    reports = {"quant": rep("quant", tech), "macro": rep("macro", macro),
               "sentiment": rep("sentiment", sent), "risk": rep("risk", risk)}
    d = dict(opportunity=opp(), now=NOW, reports=reports, current_price=100.0)
    return GateInputs(**{**d, **kw})
