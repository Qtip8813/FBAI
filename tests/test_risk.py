from datetime import timedelta

from echo.risk_engine import BreakerState, size_position
from echo.schemas import Direction
from tests.helpers import NOW, cfg, rep

C = cfg()


def test_sizing_20_dollar_account():
    # risk 1% of $20 = $0.20; stop 1.5% => $13.33 notional (< 50% cap? cap=$10) => capped at $10
    plan = size_position(20.0, 100.0, Direction.LONG, rep("risk"), C)
    assert plan.notional_usd == 10.0
    assert plan.stop_price == 98.5
    assert plan.risk_usd == 0.15


def test_model_cannot_widen_stop():
    plan = size_position(20.0, 100.0, Direction.LONG, rep("risk", stop=9.0), C)
    assert plan.stop_loss_pct == 1.5


def test_tighter_stop_sizes_up_but_stays_capped():
    plan = size_position(20.0, 100.0, Direction.LONG, rep("risk", stop=0.5), C)
    assert plan.notional_usd == 10.0  # cap binds


def test_too_small_returns_none():
    assert size_position(1.0, 100.0, Direction.LONG, rep("risk"), C) is None


def test_consecutive_losses_trigger_cooldown():
    b = BreakerState.start(20.0)
    for _ in range(3):
        b.record_trade(-0.05, NOW, C)
    t, _ = b.tripped(NOW + timedelta(hours=1))
    assert t
    assert not b.tripped(NOW + timedelta(hours=5))[0]


def test_session_drawdown_trigger():
    b = BreakerState.start(20.0)
    b.record_trade(-1.0, NOW, C)  # 5% => also hits max drawdown
    assert b.tripped(NOW + timedelta(days=30))[0]  # halted, no auto-resume
