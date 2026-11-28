import asyncio
import json
import socket
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS

import pytest

from echo.agents.stub import StubAgent
from echo.broker import ExecutionResult
from echo.orchestrator import Echo
from echo.scheduler import Scheduler
from echo.scout import Scout
from echo.state import StateStore
from echo.ui.server import make_server
from tests.helpers import cfg
from tests.test_scout import FakeData, bars


class FakeBroker:
    def __init__(self, equity=100000.0, is_open=True, mins_to_close=120):
        self.equity, self.is_open, self.mins, self.held = equity, is_open, mins_to_close, set()
        self.calls, self.clock_error = [], False

    async def clock(self):
        if self.clock_error:
            raise ConnectionError("clock down")
        return NS(is_open=self.is_open, next_close=datetime.now(timezone.utc) + timedelta(minutes=self.mins))
    async def get_equity(self): return self.equity
    async def open_symbols(self): return set(self.held)
    async def reconcile(self): self.calls.append("reconcile"); return []
    async def flatten_all(self): self.calls.append("flatten_all"); self.held = set(); return True
    async def positions_detail(self): return [{"symbol": s, "qty": 1, "avg_entry": 1, "price": 1, "market_value": 1, "unrealized_pl": 0} for s in self.held]
    async def get_price(self, s): return 103.0
    async def submit(self, d):
        self.calls.append("submit"); self.held.add(d.asset)
        return ExecutionResult(ok=True, asset=d.asset, filled_qty=1.0, avg_price=103.0)


class Counting(StubAgent):
    n = 0
    async def analyze(self, ctx):
        Counting.n += 1
        return await super().analyze(ctx)


def build(tmp_path, broker=None, **cfg_over):
    c = cfg(mode="live")
    c = c.model_copy(update={"scout": c.scout.model_copy(update={"watchlist": ["AAA"]}),
                             "schedule": c.schedule.model_copy(update={"state_dir": str(tmp_path / "state")})})
    broker = broker or FakeBroker()
    data = FakeData({"AAA": bars()}, {"AAA": 103.0})
    Counting.n = 0
    agents = {r: Counting(r) for r in ("quant", "macro", "sentiment", "risk")}
    echo = Echo(c, agents, broker.get_price, broker=broker)
    store = StateStore(c.schedule.state_dir)
    return Scheduler(c, echo, Scout(data, c), data, broker, store), broker, store, c


def tick(s): return asyncio.run(s.tick())


def test_market_closed_does_nothing_but_reports(tmp_path):
    s, b, store, _ = build(tmp_path, FakeBroker(is_open=False))
    assert tick(s) == "market closed" and Counting.n == 0 and b.calls == []
    assert json.loads(store.status_path.read_text())["market_open"] is False


def test_flatten_once_before_close(tmp_path):
    s, b, *_ = build(tmp_path, FakeBroker(mins_to_close=5))
    assert tick(s) == "flatten before close" and tick(s) == "flat for the day"
    assert b.calls.count("flatten_all") == 1 and Counting.n == 0


def test_kill_file_flattens_and_blocks(tmp_path):
    s, b, store, _ = build(tmp_path)
    store.set_kill()
    assert tick(s) == "killed" and "flatten_all" in b.calls and Counting.n == 0
    store.clear_kill()
    assert tick(s).startswith("cycle")


def test_clock_error_fails_closed(tmp_path):
    b = FakeBroker(); b.clock_error = True
    s, *_ = build(tmp_path, b)
    assert tick(s).startswith("error") and Counting.n == 0 and "submit" not in b.calls


def test_trade_lifecycle_updates_breaker_and_survives_restart(tmp_path):
    s, b, store, c = build(tmp_path)
    assert tick(s).startswith("cycle") and "submit" in b.calls
    assert s.state.had_position and s.state.entry_equity == pytest.approx(20.0)  # virtual equity, not $100k
    b.held.clear(); b.equity -= 0.30                                              # stopped out for -$0.30
    tick(s)
    assert s.echo.breaker.consecutive_losses == 1 and not s.state.had_position
    s2, *_ = build(tmp_path)                                                      # restart: same state dir
    assert s2.echo.breaker.consecutive_losses == 1 and s2.state.baseline_equity == 100000.0


def test_breaker_blocks_without_llm_spend(tmp_path):
    s, b, *_ = build(tmp_path)
    s.echo.breaker.halted = True
    assert tick(s).startswith("breaker") and Counting.n == 0 and "submit" not in b.calls
    s2, *_ = build(tmp_path)  # halt persisted across restart
    assert s2.echo.breaker.halted


def test_virtual_equity(tmp_path):
    s, *_ = build(tmp_path)
    s.state.baseline_equity = 100000.0
    assert s._virt(100000.0) == 20.0 and s._virt(100000.5) == 20.5


def test_corrupt_state_refuses_to_start(tmp_path):
    store = StateStore(tmp_path / "state"); store.dir.mkdir(parents=True)
    store.state_path.write_text("{not json")
    with pytest.raises(ValueError):
        store.load()


# ---- dashboard server ----
def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]


def http(url, method="GET", headers=None):
    req = urllib.request.Request(url, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def test_dashboard_server(tmp_path):
    import threading
    store = StateStore(tmp_path / "state")
    port = free_port()
    srv = make_server(store, tmp_path / "journal", port=port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    try:
        code, page = http(base + "/")
        assert code == 200 and "__TOKEN__" not in page and srv.token in page
        assert http(base + "/api/status")[0] == 200 and json.loads(http(base + "/api/decisions")[1]) == []
        assert http(base + "/api/kill", "POST")[0] == 403                                      # no token
        assert http(base + "/api/kill", "POST", {"X-Echo-Token": "wrong"})[0] == 403
        assert http(base + "/api/status", headers={"Host": "evil.example"})[0] == 403          # DNS rebinding
        assert not store.killed()
        assert http(base + "/api/kill", "POST", {"X-Echo-Token": srv.token})[0] == 200 and store.killed()
    finally:
        srv.shutdown()
