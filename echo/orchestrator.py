"""Echo loop: spawn research agents in parallel -> risk audit -> deterministic gate -> decision.

This version produces Decisions only. Order placement (Alpaca) is a separate step and will
only ever consume a Decision with action == LIVE.
"""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone

from pydantic import ValidationError

from .agents.base import Agent, AnalysisContext
from .config import Config
from .gate import RESEARCH_ROLES, GateInputs, evaluate
from .broker import AlpacaBroker, ExecutionResult
from .journal import Journal
from .risk_engine import BreakerState, size_position
from .vault import VaultWriter
from .schemas import Action, AgentReport, Code, Decision, Opportunity, Reason

PriceFn = Callable[[str], Awaitable[float]]


class Echo:
    def __init__(self, cfg: Config, agents: dict[str, Agent], price_fn: PriceFn,
                 breaker: BreakerState | None = None, journal: Journal | None = None,
                 broker: AlpacaBroker | None = None, vault: VaultWriter | None = None):
        missing = {*RESEARCH_ROLES, "risk"} - agents.keys()
        if missing:
            raise ValueError(f"missing required agents: {sorted(missing)}")
        self.cfg, self.agents, self.price_fn = cfg, agents, price_fn
        self.breaker = breaker or BreakerState.start(cfg.system.starting_equity)
        self.journal = journal
        self.broker = broker
        self.vault = vault
        self.equity_transform: Callable[[float], float] = lambda e: e

    async def _run(self, role: str, ctx: AnalysisContext) -> AgentReport | Reason:
        try:
            rep = await asyncio.wait_for(self.agents[role].analyze(ctx), self.cfg.gate.agent_ttl_sec)
        except asyncio.TimeoutError:
            return Reason(code=Code.FC_TIMEOUT, detail=f"{role} exceeded {self.cfg.gate.agent_ttl_sec}s")
        except (ValidationError, ValueError) as e:  # includes JSON/schema errors and refusals
            return Reason(code=Code.FC_SCHEMA, detail=f"{role}: {str(e)[:200]}")
        except Exception as e:  # network, auth, rate limit, anything else: still fail closed
            return Reason(code=Code.FC_AGENT_ERROR, detail=f"{role}: {type(e).__name__}: {str(e)[:200]}")
        return rep

    async def evaluate(self, opp: Opportunity, ctx: AnalysisContext | None = None) -> Decision:
        ctx = ctx or AnalysisContext(opportunity=opp)
        now = datetime.now(timezone.utc)
        tripped, why = self.breaker.tripped(now)

        # Phase 1-2: research cluster in parallel.
        results = await asyncio.gather(*(self._run(r, ctx) for r in RESEARCH_ROLES))
        reports: dict[str, AgentReport] = {}
        failures: dict[str, Reason] = {}
        for role, res in zip(RESEARCH_ROLES, results):
            (reports if isinstance(res, AgentReport) else failures)[role] = res

        # Phase 3: risk audit, only if research is complete and no breaker (don't pay for a doomed trade).
        if not failures and not tripped:
            ctx.prior_reports = list(reports.values())
            res = await self._run("risk", ctx)
            (reports if isinstance(res, AgentReport) else failures)["risk"] = res
        elif "risk" not in reports:
            failures.setdefault("risk", Reason(code=Code.FC_TIMEOUT, detail="risk not run: upstream failure"))

        try:
            price: float | None = await asyncio.wait_for(self.price_fn(opp.asset), 10)
        except Exception:
            price = None

        decision = evaluate(GateInputs(
            opportunity=opp, now=datetime.now(timezone.utc), reports=reports, failures=failures,
            current_price=price, breaker_tripped=tripped, breaker_detail=why), self.cfg)

        if decision.action is not Action.REJECT:
            risk = reports["risk"]
            plan = size_position(self.breaker.equity, opp.entry_price, opp.direction, risk, self.cfg)  # type: ignore[arg-type]
            if plan is None:
                decision = decision.model_copy(update={
                    "action": Action.REJECT,
                    "reasons": decision.reasons + [Reason(code=Code.FC_LOW_SCORE, detail="position below minimum notional")],
                })
            else:
                decision = decision.model_copy(update={"order": plan})

        if self.journal:
            self.journal.write(decision)
        if self.vault:
            self._safe_vault(lambda: self.vault.write_decision(decision))
        return decision

    @staticmethod
    def _safe_vault(fn) -> None:
        try:
            fn()
        except Exception:
            pass  # note-taking must never affect trading

    async def run(self, opp: Opportunity, ctx: AnalysisContext | None = None) -> tuple[Decision, ExecutionResult | None]:
        """evaluate + execute. Only a LIVE decision ever reaches the broker."""
        if self.broker:
            try:
                self.breaker.equity = self.equity_transform(await self.broker.get_equity())
            except Exception:
                pass  # keep last known equity; sizing only ever shrinks with equity
        decision = await self.evaluate(opp, ctx)
        result = None
        if decision.action is Action.LIVE and self.broker:
            result = await self.broker.submit(decision)
            if self.journal:
                self.journal.write_event("execution", result)
            if self.vault:
                self._safe_vault(lambda: self.vault.write_execution(result, f"{decision.decided_at:%Y-%m-%dT%H%M%S}"))
        return decision, result
