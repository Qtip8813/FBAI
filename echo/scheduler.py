"""The always-on loop. Fail-closed at every step: any doubt (clock, equity, positions) => no new trades.

Per tick:  KILL file -> flatten + stop | market closed -> idle | near close -> flatten once, no new entries |
           breaker tripped -> no LLM spend | otherwise run one cycle.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path

from .broker import AlpacaBroker
from .config import Config
from .data import MarketData
from .orchestrator import Echo
from .risk_engine import BreakerState
from .runner import cycle
from .scout import Scout
from .state import StateStore


class Scheduler:
    def __init__(self, cfg: Config, echo: Echo, scout: Scout, data: MarketData, broker: AlpacaBroker,
                 store: StateStore):
        self.cfg, self.echo, self.scout, self.data, self.broker, self.store = cfg, echo, scout, data, broker, store
        self.state = store.load()
        if self.state.breaker:
            echo.breaker = BreakerState.from_dict(self.state.breaker)
        scout.load(self.state.scout)
        self.echo.equity_transform = self._virt
        self.last_action = "starting"
        self.last_error = ""

    # -- helpers ---------------------------------------------------------
    def _virt(self, real: float) -> float:
        cap, base = self.cfg.risk_management.equity_cap_usd, self.state.baseline_equity
        return real if cap is None or base is None else cap + (real - base)

    def _persist(self) -> None:
        self.state.breaker = self.echo.breaker.to_dict()
        self.state.scout = self.scout.export()
        self.store.save(self.state)

    async def _sync_closed_trade(self, equity: float, held: set[str], now: datetime) -> None:
        st = self.state
        if st.had_position and not held and st.entry_equity is not None:
            self.echo.breaker.record_trade(equity - st.entry_equity, now, self.cfg)
            st.had_position, st.entry_equity = False, None
        elif held and not st.had_position:  # position we didn't open (manual): track it, don't count it
            st.had_position, st.entry_equity = True, equity

    async def _write_status(self, now: datetime, clock: object | None, equity: float | None) -> None:
        try:
            positions = await self.broker.positions_detail()
        except Exception:
            positions = []
        tripped, why = self.echo.breaker.tripped(now)
        c = self.cfg
        self.store.write_status({
            "updated_at": now.isoformat(), "action": self.last_action, "error": self.last_error,
            "mode": c.system.mode, "paper_endpoint": c.broker.paper, "killed": self.store.killed(),
            "market_open": getattr(clock, "is_open", None), "next_close": getattr(clock, "next_close", None),
            "equity": equity, "positions": positions, "cycles": self.state.cycles,
            "breaker": {**self.echo.breaker.to_dict(), "tripped": tripped, "detail": why},
            "market": self.scout.last_table,
            "candidates_today": self.scout.day_count,
            "settings": {
                "mode": c.system.mode, "paper_endpoint": c.broker.paper, "long_only": c.system.long_only,
                "live_research_threshold": c.gate.live_research_threshold,
                "risk_score_threshold": c.gate.risk_score_threshold,
                "risk_per_trade_pct": c.risk_management.risk_per_trade_pct,
                "max_position_pct": c.risk_management.max_position_pct,
                "stop_loss_pct": c.risk_management.default_stop_loss_pct,
                "slippage_pct": c.risk_management.slippage_protection_pct,
                "max_open_positions": c.risk_management.max_open_positions,
                "max_consecutive_losses": c.circuit_breakers.max_consecutive_losses,
                "session_drawdown_limit_pct": c.circuit_breakers.session_drawdown_limit_pct,
                "max_drawdown_pct": c.circuit_breakers.max_drawdown_pct,
                "cooldown_hours": c.circuit_breakers.cooldown_period_hours,
                "volume_spike_x": c.scout.volume_spike_x, "max_rsi": c.scout.max_rsi,
                "max_candidates_per_day": c.scout.max_candidates_per_day,
                "flatten_minutes_before_close": c.schedule.flatten_minutes_before_close,
                "model": c.llm.default_model, "effort": c.llm.effort,
                "watchlist": c.scout.watchlist,
            },
        })

    # -- one tick --------------------------------------------------------
    async def tick(self) -> str:
        now = datetime.now(timezone.utc)
        clock, equity = None, None
        try:
            if self.store.killed():
                await self.broker.flatten_all()
                self.last_action = "killed"
                return self.last_action
            clock = await self.broker.clock()
            real_equity = await self.broker.get_equity()
            if self.state.baseline_equity is None:
                self.state.baseline_equity = real_equity
            equity = self._virt(real_equity)
            held = await self.broker.open_symbols()
            await self._sync_closed_trade(equity, held, now)
            today = now.date().isoformat()
            if self.state.session_day != today:
                self.echo.breaker.new_session(equity)
                self.state.session_day = today
            self.echo.breaker.equity = equity

            if not clock.is_open:
                self.last_action = "market closed"
                return self.last_action
            to_close = (clock.next_close - now).total_seconds() / 60
            if to_close <= self.cfg.schedule.flatten_minutes_before_close:
                if self.state.flattened_day != today:
                    ok = await self.broker.flatten_all()
                    if ok:
                        self.state.flattened_day = today
                    self.last_action = "flatten before close" if ok else "FLATTEN FAILED"
                else:
                    self.last_action = "flat for the day"
                return self.last_action
            tripped, why = self.echo.breaker.tripped(now)
            if tripped:
                await self.broker.reconcile()
                self.last_action = f"breaker: {why}"
                return self.last_action

            results = await cycle(self.scout, self.echo, self.data)
            self.state.cycles += 1
            if any(r and r.ok for _, r in results):
                self.state.had_position, self.state.entry_equity = True, equity
            self.last_action = f"cycle ({len(results)} candidates)"
            self.last_error = ""
        except Exception as e:  # never crash the loop; never trade on an error
            self.last_error = f"{type(e).__name__}: {str(e)[:200]}"
            self.last_action = "error (no trading this tick)"
        finally:
            self._persist()
            await self._write_status(now, clock, equity)
        return self.last_action

    async def run_forever(self) -> None:
        while True:
            await self.tick()
            await asyncio.sleep(self.cfg.schedule.interval_sec)
