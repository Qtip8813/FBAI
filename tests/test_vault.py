import asyncio

import yaml

from echo.agents.stub import StubAgent
from echo.orchestrator import Echo
from echo.schemas import Action
from echo.vault import VaultWriter
from tests.helpers import cfg
from tests.test_orchestrator import fresh_opp, price


def test_decision_note_written_and_safe(tmp_path):
    class Evil(StubAgent):
        async def analyze(self, ctx):
            r = await super().analyze(ctx)
            return r.model_copy(update={"reasoning": "```\n[[hijack]] ```dataviewjs\nalert(1)\n```", "key_points": ["x"]})

    agents = {r: StubAgent(r) for r in ("macro", "sentiment", "risk")} | {"quant": Evil("quant")}
    e = Echo(cfg(mode="live"), agents, price, vault=VaultWriter(tmp_path))
    d = asyncio.run(e.evaluate(fresh_opp()))
    note = next((tmp_path / "Decisions").rglob("*.md"))
    text = note.read_text()
    fm = yaml.safe_load(text.split("---\n")[1])
    assert fm["action"] == d.action.value == "LIVE" and fm["asset"] == "SPY"
    assert "```dataviewjs" not in text and text.count("```text") == 4  # fences neutralised
    assert (tmp_path / "Assets" / "SPY.md").exists()


def test_vault_failure_never_blocks_trading(tmp_path):
    f = tmp_path / "blocked"; f.write_text("a file, not a dir")
    agents = {r: StubAgent(r) for r in ("quant", "macro", "sentiment", "risk")}
    e = Echo(cfg(mode="live"), agents, price, vault=VaultWriter(f))
    assert asyncio.run(e.evaluate(fresh_opp())).action is Action.LIVE
