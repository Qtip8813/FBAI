import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace as NS

import pytest
from alpaca.trading.enums import OrderSide, OrderStatus

from echo.agents.stub import StubAgent
from echo.broker import AlpacaBroker, BrokerError
from echo.gate import evaluate
from echo.orchestrator import Echo
from echo.schemas import Action
from tests.helpers import cfg, inputs, NOW


class FakeTrading:
    def __init__(self, fill="fill", stop_status=OrderStatus.ACCEPTED, stop_raises=False, is_open=True,
                 positions=None, orders=None, fill_price=100.0):
        self.fill, self.stop_status, self.stop_raises, self.is_open = fill, stop_status, stop_raises, is_open
        self.pos = list(positions or [])
        self.open_orders = list(orders or [])
        self.fill_price, self.n, self.store, self.log = fill_price, 0, {}, []

    def get_account(self): return NS(equity="20.0", trading_blocked=False, account_blocked=False)
    def get_clock(self): return NS(is_open=self.is_open)
    def get_all_positions(self): return list(self.pos)
    def get_orders(self, req): return [o for o in self.open_orders if not req.symbols or o.symbol in req.symbols]

    def submit_order(self, req):
        self.n += 1
        oid = f"o{self.n}"
        self.log.append(req)
        if hasattr(req, "stop_price"):
            if self.stop_raises:
                raise RuntimeError("stop rejected by exchange")
            o = NS(id=oid, status=self.stop_status, symbol=req.symbol, qty=str(req.qty), side=OrderSide.SELL, type="stop")
        else:
            o = NS(id=oid, status=OrderStatus.NEW, symbol=req.symbol, side=OrderSide.BUY, type="market",
                   filled_qty="0", filled_avg_price=None, _notional=req.notional)
            if self.fill == "fill":
                qty = req.notional / self.fill_price
                o.status, o.filled_qty, o.filled_avg_price = OrderStatus.FILLED, str(qty), str(self.fill_price)
                self.pos.append(NS(symbol=req.symbol, qty=str(qty)))
        self.store[oid] = o
        return o

    def get_order_by_id(self, oid): return self.store[oid]
    def cancel_order_by_id(self, oid): self.log.append(("cancel", oid)); self.store[oid].status = OrderStatus.CANCELED
    def close_position(self, sym):
        self.log.append(("close", sym)); self.pos = [p for p in self.pos if p.symbol != sym]
    def cancel_orders(self): self.log.append("cancel_all")
    def close_all_positions(self, cancel_orders=True): self.log.append("close_all"); self.pos = []


def live_decision():
    d = evaluate(inputs(), cfg(mode="live"))
    from echo.risk_engine import size_position
    plan = size_position(20.0, 100.0, d.direction, d.reports[-1], cfg(mode="live"))
    return d.model_copy(update={"order": plan})


def mk(ft, **cfgkw):
    c = cfg(mode="live")
    c = c.model_copy(update={"broker": c.broker.model_copy(update={"fill_timeout_sec": 0.05, "poll_interval_sec": 0.01})})
    return AlpacaBroker(c, ft, None)


def submit(b, d=None): return asyncio.run(b.submit(d or live_decision()))


def test_success_places_stop_from_actual_fill():
    ft = FakeTrading(fill_price=101.0)
    r = submit(mk(ft))
    assert r.ok and r.filled_qty == pytest.approx(10.0 / 101.0)
    assert r.stop_price == round(101.0 * 0.985, 2)  # from fill, not the analysed 100.0
    assert r.stop_order_id


def test_refuses_non_live_decision():
    d = evaluate(inputs(), cfg(mode="paper"))
    assert d.action is Action.PAPER
    r = submit(mk(FakeTrading()), d.model_copy(update={"order": live_decision().order}))
    assert not r.ok


def test_stop_exchange_error_flattens():
    ft = FakeTrading(stop_raises=True)
    r = submit(mk(ft))
    assert not r.ok and r.flattened and ft.pos == []


def test_stop_not_live_flattens():
    ft = FakeTrading(stop_status=OrderStatus.REJECTED)
    r = submit(mk(ft))
    assert not r.ok and r.flattened and ft.pos == []


def test_no_fill_cancels_and_fails():
    ft = FakeTrading(fill="never")
    r = submit(mk(ft))
    assert not r.ok and ("cancel", "o1") in ft.log and ft.pos == []


def test_market_closed_blocks():
    ft = FakeTrading(is_open=False)
    assert not submit(mk(ft)).ok and ft.log == []


def test_existing_position_blocks():
    ft = FakeTrading(positions=[NS(symbol="SPY", qty="1")])
    assert not submit(mk(ft)).ok and ft.log == []


def test_reconcile_flattens_naked_position():
    ft = FakeTrading(positions=[NS(symbol="AAPL", qty="0.5")])
    assert asyncio.run(mk(ft).reconcile()) == ["AAPL"] and ft.pos == []


def test_reconcile_keeps_protected_position():
    stop = NS(id="s", symbol="AAPL", qty="0.5", side=OrderSide.SELL, type="stop")
    ft = FakeTrading(positions=[NS(symbol="AAPL", qty="0.5")], orders=[stop])
    assert asyncio.run(mk(ft).reconcile()) == []


def test_kill_switch():
    ft = FakeTrading(positions=[NS(symbol="AAPL", qty="1")])
    assert asyncio.run(mk(ft).kill_switch()) and ft.pos == []


def test_live_endpoint_needs_explicit_env(monkeypatch):
    monkeypatch.setenv("ALPACA_API_KEY", "k"); monkeypatch.setenv("ALPACA_SECRET_KEY", "s")
    monkeypatch.delenv("ECHO_ALLOW_LIVE_BROKER", raising=False)
    c = cfg(mode="live"); c = c.model_copy(update={"broker": c.broker.model_copy(update={"paper": False})})
    with pytest.raises(BrokerError):
        AlpacaBroker.from_env(c)


def test_missing_keys(monkeypatch):
    monkeypatch.delenv("ALPACA_API_KEY", raising=False)
    with pytest.raises(BrokerError):
        AlpacaBroker.from_env(cfg())


def test_end_to_end_run():
    ft = FakeTrading()
    b = mk(ft)

    async def price(_): return 100.0
    agents = {r: StubAgent(r) for r in ("quant", "macro", "sentiment", "risk")}
    e = Echo(b.cfg, agents, price, broker=b)
    from tests.test_orchestrator import fresh_opp
    d, res = asyncio.run(e.run(fresh_opp()))
    assert d.action is Action.LIVE and res and res.ok


def test_paper_mode_decision_never_reaches_broker():
    ft = FakeTrading()
    c = cfg(mode="paper")
    b = AlpacaBroker(c, ft, None)

    async def price(_): return 100.0
    agents = {r: StubAgent(r) for r in ("quant", "macro", "sentiment", "risk")}
    from tests.test_orchestrator import fresh_opp
    d, res = asyncio.run(Echo(c, agents, price, broker=b).run(fresh_opp()))
    assert d.action is Action.PAPER and res is None and ft.log == []
