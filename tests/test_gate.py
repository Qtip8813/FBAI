import pytest

from echo.gate import evaluate, research_score
from echo.schemas import Action, Bias, Code, Direction
from tests.helpers import NOW, cfg, inputs, opp, rep

LIVE = cfg(mode="live")


def codes(d):
    return {r.code for r in d.reasons}


def test_formula():
    assert research_score(80, 90, 70) == 0.5 * 80 + 0.5 * 70


def test_full_pass_is_live_only_in_live_mode():
    assert evaluate(inputs(), LIVE).action is Action.LIVE
    d = evaluate(inputs(), cfg(mode="paper"))
    assert d.action is Action.PAPER and Code.FC_MODE in codes(d)


def test_risk_veto_cannot_be_compensated():
    i = inputs(tech=100, macro=100, sent=100)
    i.reports["risk"] = rep("risk", 99, veto="YES")
    d = evaluate(i, LIVE)
    assert d.action is Action.REJECT and Code.FC_VETO in codes(d)


def test_low_risk_score_rejects_even_with_perfect_research():
    d = evaluate(inputs(tech=100, macro=100, sent=100, risk=0), LIVE)
    assert d.action is Action.REJECT and Code.FC_RISK_SCORE in codes(d)


def test_weak_link_macro_sentiment_uses_min():
    d = evaluate(inputs(tech=100, macro=100, sent=60), LIVE)  # 0.5*100+0.5*60 = 80
    assert d.research_score == 80 and d.action is Action.PAPER and Code.PAPER_BELOW_LIVE in codes(d)


def test_below_paper_threshold_rejects():
    d = evaluate(inputs(tech=50, macro=50, sent=50), LIVE)
    assert d.action is Action.REJECT and Code.FC_LOW_SCORE in codes(d)


@pytest.mark.parametrize("role", ["quant", "macro", "sentiment", "risk"])
def test_missing_agent_fails_closed(role):
    i = inputs()
    del i.reports[role]
    assert evaluate(i, LIVE).action is Action.REJECT


def test_missing_agent_uses_recorded_failure_code():
    from echo.schemas import Reason
    i = inputs()
    del i.reports["macro"]
    i.failures["macro"] = Reason(code=Code.FC_SCHEMA, detail="bad json")
    assert Code.FC_SCHEMA in codes(evaluate(i, LIVE))


def test_stale_report():
    i = inputs()
    i.reports["quant"] = rep("quant", 95, age=120)
    d = evaluate(i, LIVE)
    assert d.action is Action.REJECT and Code.FC_STALE in codes(d)


def test_future_timestamp_rejected():
    i = inputs()
    i.reports["quant"] = rep("quant", 95, age=-60)
    assert Code.FC_STALE in codes(evaluate(i, LIVE))


def test_wrong_asset_rejected():
    i = inputs()
    i.reports["macro"] = rep("macro", 95, asset="QQQ")
    assert Code.FC_SCHEMA in codes(evaluate(i, LIVE))


def test_direction_disagreement():
    i = inputs()
    i.reports["sentiment"] = rep("sentiment", 95, bias=Bias.NEUTRAL)
    d = evaluate(i, LIVE)
    assert d.action is Action.REJECT and Code.FC_DIRECTION in codes(d)


def test_short_rejected_on_long_only():
    i = inputs(opportunity=opp(direction=Direction.SHORT))
    assert Code.FC_DIRECTION in codes(evaluate(i, LIVE))


def test_slippage():
    d = evaluate(inputs(current_price=101.0), LIVE)  # 1% > 0.5%
    assert d.action is Action.REJECT and Code.FC_SLIPPAGE in codes(d)


def test_no_price_is_broker_failure():
    d = evaluate(inputs(current_price=None), LIVE)
    assert d.action is Action.REJECT and Code.FC_BROKER in codes(d)


def test_stale_entry_price():
    from datetime import timedelta
    d = evaluate(inputs(opportunity=opp(price_timestamp=NOW - timedelta(seconds=300))), LIVE)
    assert Code.FC_STALE in codes(d)


def test_breaker():
    d = evaluate(inputs(breaker_tripped=True, breaker_detail="cooldown"), LIVE)
    assert d.action is Action.REJECT and Code.FC_BREAKER in codes(d)
