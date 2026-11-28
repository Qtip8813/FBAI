"""Deterministic position sizing and circuit breakers. Never calls an LLM."""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

from .config import Config
from .schemas import Direction, OrderPlan, RiskReport


def size_position(equity: float, entry: float, direction: Direction, risk: RiskReport, cfg: Config) -> OrderPlan | None:
    """Size by risk-at-stop (not by notional), capped by max_position_pct. None => too small to trade.

    notional = min(equity * risk_per_trade / stop_pct, equity * max_position_pct)
    The model may tighten the stop (never widen beyond the configured default).
    """
    rm = cfg.risk_management
    stop_pct = min(risk.stop_loss_pct, rm.default_stop_loss_pct)
    notional = min(equity * (rm.risk_per_trade_pct / 100) / (stop_pct / 100),
                   equity * rm.max_position_pct / 100)
    notional = math.floor(notional * 100) / 100  # round DOWN to cents
    if notional < rm.min_notional_usd:
        return None
    sign = -1 if direction is Direction.LONG else 1
    return OrderPlan(
        notional_usd=notional,
        stop_price=round(entry * (1 + sign * stop_pct / 100), 4),
        stop_loss_pct=stop_pct,
        risk_usd=round(notional * stop_pct / 100, 4),
    )


@dataclass
class BreakerState:
    """Tracks losses/drawdown. Persist this between runs in the real loop."""

    session_start_equity: float
    peak_equity: float
    equity: float
    consecutive_losses: int = 0
    cooldown_until: datetime | None = None
    halted: bool = False  # max_drawdown hit: requires a human to reset

    @classmethod
    def start(cls, equity: float) -> "BreakerState":
        return cls(session_start_equity=equity, peak_equity=equity, equity=equity)

    def to_dict(self) -> dict:
        return {"session_start_equity": self.session_start_equity, "peak_equity": self.peak_equity,
                "equity": self.equity, "consecutive_losses": self.consecutive_losses,
                "cooldown_until": self.cooldown_until.isoformat() if self.cooldown_until else None,
                "halted": self.halted}

    @classmethod
    def from_dict(cls, d: dict) -> "BreakerState":
        cu = d.get("cooldown_until")
        return cls(d["session_start_equity"], d["peak_equity"], d["equity"], d.get("consecutive_losses", 0),
                   datetime.fromisoformat(cu) if cu else None, d.get("halted", False))

    def new_session(self, equity: float) -> None:
        self.session_start_equity = self.equity = equity
        self.peak_equity = max(self.peak_equity, equity)

    def record_trade(self, pnl: float, now: datetime, cfg: Config) -> None:
        b = cfg.circuit_breakers
        self.equity += pnl
        self.peak_equity = max(self.peak_equity, self.equity)
        self.consecutive_losses = self.consecutive_losses + 1 if pnl < 0 else 0
        session_dd = (self.session_start_equity - self.equity) / self.session_start_equity * 100
        peak_dd = (self.peak_equity - self.equity) / self.peak_equity * 100
        if peak_dd >= b.max_drawdown_pct:
            self.halted = True  # no auto-resume
        if self.consecutive_losses >= b.max_consecutive_losses or session_dd >= b.session_drawdown_limit_pct:
            self.cooldown_until = now + timedelta(hours=b.cooldown_period_hours)
            self.consecutive_losses = 0

    def tripped(self, now: datetime) -> tuple[bool, str]:
        if self.halted:
            return True, "max drawdown hit: manual reset required"
        if self.cooldown_until and now < self.cooldown_until:
            return True, f"cooldown until {self.cooldown_until.isoformat()}"
        return False, ""
