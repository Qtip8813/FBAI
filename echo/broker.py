"""Alpaca adapter (stocks, long-only, notional/fractional orders).

Safety properties:
  * Paper endpoint by default. The live endpoint needs cfg.broker.paper=false AND env ECHO_ALLOW_LIVE_BROKER=yes.
  * Only a gate Decision with action LIVE and an OrderPlan can be submitted.
  * Entry is never left unprotected: after the fill we place a stop sized from the ACTUAL fill price and
    verify it was accepted. If anything about that fails, the position is flattened immediately.
  * Alpaca fractional orders are DAY-only, so stops expire at the close: positions are intraday.
    Call flatten_all() before the close, and reconcile() on every loop to catch any unprotected position.
  * Every broker error becomes FC_BROKER (fail closed); nothing raises into the trading loop.
"""
from __future__ import annotations

import asyncio
import os
from datetime import datetime
from typing import Any

from alpaca.data.enums import DataFeed
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockLatestTradeRequest
from alpaca.trading.client import TradingClient
from alpaca.trading.enums import OrderSide, OrderStatus, QueryOrderStatus, TimeInForce
from alpaca.trading.requests import GetOrdersRequest, MarketOrderRequest, StopOrderRequest

from .config import Config
from .schemas import Action, Code, Decision, Direction, Reason, Strict

OK_STOP_STATES = {OrderStatus.NEW, OrderStatus.ACCEPTED, OrderStatus.PENDING_NEW, OrderStatus.HELD,
                  OrderStatus.ACCEPTED_FOR_BIDDING}
DEAD_STATES = {OrderStatus.CANCELED, OrderStatus.EXPIRED, OrderStatus.REJECTED, OrderStatus.DONE_FOR_DAY,
               OrderStatus.SUSPENDED, OrderStatus.STOPPED}


class ExecutionResult(Strict):
    ok: bool
    asset: str
    entry_order_id: str | None = None
    stop_order_id: str | None = None
    filled_qty: float = 0.0
    avg_price: float | None = None
    stop_price: float | None = None
    flattened: bool = False
    reasons: list[Reason] = []


class BrokerError(Exception):
    pass


def _fail(asset: str, detail: str, **kw: Any) -> ExecutionResult:
    return ExecutionResult(ok=False, asset=asset, reasons=[Reason(code=Code.FC_BROKER, detail=detail[:300])], **kw)


class AlpacaBroker:
    def __init__(self, cfg: Config, trading: Any, data: Any):
        self.cfg, self.trading, self.data = cfg, trading, data

    @classmethod
    def from_env(cls, cfg: Config) -> "AlpacaBroker":
        key, secret = os.environ.get("ALPACA_API_KEY"), os.environ.get("ALPACA_SECRET_KEY")
        if not key or not secret:
            raise BrokerError("ALPACA_API_KEY / ALPACA_SECRET_KEY not set")
        if not cfg.broker.paper and os.environ.get("ECHO_ALLOW_LIVE_BROKER") != "yes":
            raise BrokerError("live endpoint requires ECHO_ALLOW_LIVE_BROKER=yes")
        return cls(cfg, TradingClient(key, secret, paper=cfg.broker.paper), StockHistoricalDataClient(key, secret))

    # ---- read-only helpers -------------------------------------------------
    async def get_equity(self) -> float:
        acct = await asyncio.to_thread(self.trading.get_account)
        return float(acct.equity)

    async def latest_trade(self, asset: str) -> tuple[float, datetime]:
        res = await asyncio.to_thread(self.data.get_stock_latest_trade, StockLatestTradeRequest(symbol_or_symbols=asset, feed=DataFeed.IEX))
        t = res[asset]
        return float(t.price), t.timestamp

    async def get_price(self, asset: str) -> float:
        return (await self.latest_trade(asset))[0]

    async def open_symbols(self) -> set[str]:
        return {p.symbol for p in await self._positions()}

    async def positions_detail(self) -> list[dict]:
        return [{"symbol": p.symbol, "qty": float(p.qty), "avg_entry": float(p.avg_entry_price),
                 "price": float(p.current_price), "market_value": float(p.market_value),
                 "unrealized_pl": float(p.unrealized_pl)} for p in await self._positions()]

    async def clock(self) -> Any:
        return await asyncio.to_thread(self.trading.get_clock)

    async def _open_orders(self, asset: str | None = None) -> list[Any]:
        req = GetOrdersRequest(status=QueryOrderStatus.OPEN, symbols=[asset] if asset else None)
        return list(await asyncio.to_thread(self.trading.get_orders, req))

    async def _positions(self) -> list[Any]:
        return list(await asyncio.to_thread(self.trading.get_all_positions))

    # ---- execution ---------------------------------------------------------
    async def submit(self, d: Decision) -> ExecutionResult:
        asset = d.asset
        if d.action is not Action.LIVE or d.order is None:
            return _fail(asset, f"refusing: action={d.action.value}, order={'yes' if d.order else 'no'}")
        if d.direction is not Direction.LONG:
            return _fail(asset, "only LONG supported")
        try:
            return await self._submit(d)
        except Exception as e:  # fail closed; try to leave no naked position
            flat = await self._safe_flatten(asset)
            return _fail(asset, f"{type(e).__name__}: {e}", flattened=flat)

    async def _submit(self, d: Decision) -> ExecutionResult:
        asset, plan, bc = d.asset, d.order, self.cfg.broker
        assert plan is not None
        acct = await asyncio.to_thread(self.trading.get_account)
        if getattr(acct, "trading_blocked", False) or getattr(acct, "account_blocked", False):
            return _fail(asset, "account blocked")
        if bc.require_market_open and not (await asyncio.to_thread(self.trading.get_clock)).is_open:
            return _fail(asset, "market closed")
        if any(p.symbol == asset for p in await self._positions()) or await self._open_orders(asset):
            return _fail(asset, "existing position or open order for asset")
        if plan.notional_usd > float(acct.equity):  # sanity: never size beyond equity
            return _fail(asset, "notional exceeds equity")

        cid = f"echo-{asset}-{d.decided_at:%Y%m%dT%H%M%S}"
        entry = await asyncio.to_thread(self.trading.submit_order, MarketOrderRequest(
            symbol=asset, notional=plan.notional_usd, side=OrderSide.BUY,
            time_in_force=TimeInForce.DAY, client_order_id=cid))

        entry = await self._await_fill(entry.id)
        qty = float(entry.filled_qty or 0)
        if qty <= 0 or entry.filled_avg_price is None:
            return _fail(asset, f"entry not filled (status={entry.status})", entry_order_id=str(entry.id))
        avg = float(entry.filled_avg_price)

        # Stop from the ACTUAL fill, never from the analysed entry.
        stop_price = round(avg * (1 - plan.stop_loss_pct / 100), 2)
        try:
            stop = await asyncio.to_thread(self.trading.submit_order, StopOrderRequest(
                symbol=asset, qty=qty, side=OrderSide.SELL, time_in_force=TimeInForce.DAY,
                stop_price=stop_price, client_order_id=f"{cid}-stop"))
            stop = await asyncio.to_thread(self.trading.get_order_by_id, stop.id)
            if stop.status not in OK_STOP_STATES:
                raise BrokerError(f"stop not live (status={stop.status})")
        except Exception as e:
            flat = await self._safe_flatten(asset)
            return _fail(asset, f"stop failed, flattened={flat}: {e}", entry_order_id=str(entry.id),
                         filled_qty=qty, avg_price=avg, flattened=flat)
        return ExecutionResult(ok=True, asset=asset, entry_order_id=str(entry.id), stop_order_id=str(stop.id),
                               filled_qty=qty, avg_price=avg, stop_price=stop_price)

    async def _await_fill(self, order_id: Any) -> Any:
        bc = self.cfg.broker
        deadline = asyncio.get_event_loop().time() + bc.fill_timeout_sec
        while True:
            o = await asyncio.to_thread(self.trading.get_order_by_id, order_id)
            if o.status is OrderStatus.FILLED or o.status in DEAD_STATES:
                return o
            if asyncio.get_event_loop().time() >= deadline:
                try:
                    await asyncio.to_thread(self.trading.cancel_order_by_id, order_id)
                except Exception:
                    pass  # may have just filled; re-read below
                return await asyncio.to_thread(self.trading.get_order_by_id, order_id)
            await asyncio.sleep(bc.poll_interval_sec)

    # ---- protection --------------------------------------------------------
    async def _safe_flatten(self, asset: str) -> bool:
        try:
            for o in await self._open_orders(asset):
                await asyncio.to_thread(self.trading.cancel_order_by_id, o.id)
            if any(p.symbol == asset for p in await self._positions()):
                await asyncio.to_thread(self.trading.close_position, asset)
            return True
        except Exception:
            return False

    async def reconcile(self) -> list[str]:
        """Flatten any position without a live protective sell-stop covering its qty. Returns flattened symbols."""
        out: list[str] = []
        orders = await self._open_orders()
        for p in await self._positions():
            covered = sum(float(o.qty or 0) for o in orders
                          if o.symbol == p.symbol and o.side is OrderSide.SELL and "stop" in str(o.type).lower())
            if covered + 1e-9 < float(p.qty):
                if await self._safe_flatten(p.symbol):
                    out.append(p.symbol)
        return out

    async def flatten_all(self) -> bool:
        """End-of-day flatten and kill switch: cancel all orders, close all positions."""
        try:
            await asyncio.to_thread(self.trading.cancel_orders)
            await asyncio.to_thread(self.trading.close_all_positions, cancel_orders=True)
            return True
        except Exception:
            return False

    kill_switch = flatten_all
