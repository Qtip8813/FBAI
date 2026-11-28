"""Smoke test against YOUR Alpaca PAPER account. Read-only by default.

  export ALPACA_API_KEY=... ALPACA_SECRET_KEY=...      # paper keys
  python scripts/alpaca_smoke.py                       # account, clock, SPY price
  python scripts/alpaca_smoke.py --order               # also: $1 SPY buy + stop, verify, then flatten
"""
import argparse
import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from echo.broker import AlpacaBroker
from echo.config import load_config
from echo.schemas import Action, Decision, Direction, OrderPlan


async def main(order: bool, symbol: str) -> None:
    cfg = load_config("config.yaml")
    assert cfg.broker.paper, "smoke test is paper-only"
    b = AlpacaBroker.from_env(cfg)
    print("equity:", await b.get_equity())
    print("clock open:", b.trading.get_clock().is_open)
    price, ts = await b.latest_trade(symbol)
    print(f"{symbol} last trade: {price} @ {ts}")
    if not order:
        return
    d = Decision(asset=symbol, direction=Direction.LONG, action=Action.LIVE, mode="live",
                 decided_at=datetime.now(timezone.utc),
                 order=OrderPlan(notional_usd=1.0, stop_price=round(price * 0.985, 2), stop_loss_pct=1.5, risk_usd=0.015))
    res = await b.submit(d)
    print(res.model_dump_json(indent=2))
    print("reconcile flattened:", await b.reconcile())
    print("flatten_all:", await b.flatten_all())


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--order", action="store_true")
    ap.add_argument("--symbol", default="SPY")
    a = ap.parse_args()
    asyncio.run(main(a.order, a.symbol))
