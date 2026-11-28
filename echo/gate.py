"""Deterministic execution gate. No LLM, no I/O, pure function: easy to test and audit.

PASS = veto==NO AND risk_score>=tau_risk AND research>=tau_live AND direction agreement
       AND no fail-closed condition AND mode==live

Risk is a gate, never a summand. Default outcome is REJECT.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from .config import Config
from .schemas import (
    Action, AgentReport, Bias, Code, Decision, Direction, Opportunity, Reason, RiskReport,
)

RESEARCH_ROLES = ("quant", "macro", "sentiment")
CLOCK_SKEW_TOLERANCE_SEC = 5.0


@dataclass
class GateInputs:
    opportunity: Opportunity
    now: datetime
    reports: dict[str, AgentReport] = field(default_factory=dict)  # role -> report
    failures: dict[str, Reason] = field(default_factory=dict)  # role -> why it is missing
    current_price: float | None = None  # None => data feed unreachable
    breaker_tripped: bool = False
    breaker_detail: str = ""


def research_score(tech: float, macro: float, sentiment: float) -> float:
    """0.5 * Tech + 0.5 * min(Macro, Sentiment)."""
    return 0.5 * tech + 0.5 * min(macro, sentiment)


def _stale(report: AgentReport, now: datetime, max_age: float) -> str | None:
    if report.timestamp.tzinfo is None:
        return "naive timestamp"
    age = (now - report.timestamp).total_seconds()
    if age > max_age:
        return f"{report.role} output {age:.0f}s old (max {max_age:.0f}s)"
    if age < -CLOCK_SKEW_TOLERANCE_SEC:
        return f"{report.role} timestamp {-age:.0f}s in the future"
    return None


def evaluate(inp: GateInputs, cfg: Config) -> Decision:
    g, opp = cfg.gate, inp.opportunity
    hard: list[Reason] = []  # any entry => REJECT
    notes: list[Reason] = []

    def decision(action: Action, rs: float | None, risk: float | None) -> Decision:
        return Decision(
            asset=opp.asset, direction=opp.direction, action=action, mode=cfg.system.mode,
            research_score=rs, risk_score=risk, reasons=hard + notes, decided_at=inp.now,
            reports=list(inp.reports.values()),
        )

    if inp.breaker_tripped:
        hard.append(Reason(code=Code.FC_BREAKER, detail=inp.breaker_detail))

    if opp.direction is Direction.SHORT and cfg.system.long_only:
        hard.append(Reason(code=Code.FC_DIRECTION, detail="long_only account; SHORT not permitted"))

    # Required agents present?
    for role in (*RESEARCH_ROLES, "risk"):
        if role not in inp.reports:
            hard.append(inp.failures.get(role) or Reason(code=Code.FC_TIMEOUT, detail=f"{role}: no report"))

    # Per-report integrity: asset match, freshness.
    for role, rep in inp.reports.items():
        if rep.asset != opp.asset:
            hard.append(Reason(code=Code.FC_SCHEMA, detail=f"{role} asset {rep.asset!r} != {opp.asset!r}"))
        why = _stale(rep, inp.now, g.max_input_age_sec)
        if why:
            hard.append(Reason(code=Code.FC_STALE, detail=why))

    if inp.current_price is None:
        hard.append(Reason(code=Code.FC_BROKER, detail="no current price (data feed unreachable)"))
    else:
        move = abs(inp.current_price - opp.entry_price) / opp.entry_price * 100
        if move > cfg.risk_management.slippage_protection_pct:
            hard.append(Reason(code=Code.FC_SLIPPAGE, detail=f"price moved {move:.2f}% from analysed entry"))
    price_age = (inp.now - opp.price_timestamp).total_seconds()
    if price_age > g.max_input_age_sec:
        hard.append(Reason(code=Code.FC_STALE, detail=f"entry price {price_age:.0f}s old"))

    # Without every required report the remaining checks are meaningless: stop here.
    have_all = all(r in inp.reports for r in (*RESEARCH_ROLES, "risk"))
    if not have_all:
        return decision(Action.REJECT, None, None)

    research = [inp.reports[r] for r in RESEARCH_ROLES]
    risk = inp.reports["risk"]
    if not isinstance(risk, RiskReport):
        hard.append(Reason(code=Code.FC_SCHEMA, detail="risk report missing veto/stop fields"))
        return decision(Action.REJECT, None, None)

    expected = Bias.BULLISH if opp.direction is Direction.LONG else Bias.BEARISH
    if g.require_direction_agreement:
        off = [r.role for r in research if r.bias is not expected]
        if off:
            hard.append(Reason(code=Code.FC_DIRECTION, detail=f"{off} not {expected.value}"))
        if risk.bias is Bias.NEUTRAL:
            hard.append(Reason(code=Code.FC_DIRECTION, detail="risk bias NEUTRAL"))

    if risk.veto == "YES":
        hard.append(Reason(code=Code.FC_VETO, detail=risk.reasoning[:200]))
    if risk.confidence_score < g.risk_score_threshold:
        hard.append(Reason(code=Code.FC_RISK_SCORE, detail=f"{risk.confidence_score} < {g.risk_score_threshold}"))

    tech, macro, sent = (inp.reports[r].confidence_score for r in RESEARCH_ROLES)
    score = research_score(tech, macro, sent)

    if hard:
        return decision(Action.REJECT, score, risk.confidence_score)
    if score < g.paper_research_threshold:
        hard.append(Reason(code=Code.FC_LOW_SCORE, detail=f"{score:.1f} < {g.paper_research_threshold}"))
        return decision(Action.REJECT, score, risk.confidence_score)
    if score < g.live_research_threshold:
        notes.append(Reason(code=Code.PAPER_BELOW_LIVE, detail=f"{score:.1f} < {g.live_research_threshold}"))
        return decision(Action.PAPER, score, risk.confidence_score)
    if cfg.system.mode != "live":
        notes.append(Reason(code=Code.FC_MODE, detail=f"mode={cfg.system.mode}"))
        return decision(Action.PAPER, score, risk.confidence_score)
    return decision(Action.LIVE, score, risk.confidence_score)
