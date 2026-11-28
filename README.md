# Echo

Gated multi-agent trading orchestrator. Spec: [`Echo_me_agent.md`](Echo_me_agent.md).

**Status:** steps 1-3 (gate, risk engine, agents, Alpaca adapter). Paper endpoint only; live endpoint needs `broker.paper: false` + `ECHO_ALLOW_LIVE_BROKER=yes`. Smoke test: `python scripts/alpaca_smoke.py`.

```
echo/schemas.py       typed contracts (strict pydantic, no NaN/extra fields)
echo/gate.py          pure AND-gate + fail-closed rules (no LLM, no I/O)
echo/risk_engine.py   risk-at-stop sizing + circuit breakers (deterministic)
echo/agents/          Agent protocol, StubAgent (tests), ClaudeAgent (structured outputs)
echo/orchestrator.py  parallel research -> risk audit -> gate -> Decision (+ JSONL journal)
echo/broker.py        Alpaca paper adapter: fill -> verified stop (else flatten), reconcile, kill switch
config.yaml           all thresholds
```

Run: `pip install -e .[dev] && pytest`

Live Claude agents need `ANTHROPIC_API_KEY`. Agents only reason over data we pass in (`AnalysisContext`); they cannot fetch, and have no broker access.

Deviations from the spec for a ~$20 account: sizing is by risk-at-stop (1% of equity) with a 50% notional cap, because the spec's 2% allocation ($0.40) is below practical order size.

## Obsidian
`vault/` is an Obsidian vault. Pass `vault=VaultWriter("vault")` to `Echo` and every decision/execution becomes a note. Open it in Obsidian: *Open folder as vault* -> `FBAI/vault`. Install the **Dataview** plugin for `Dashboard.md`. Generated notes are git-ignored (they contain trading data); structure, templates and your `Lessons/` are committed.

## Scout & data
`echo/data.py` (Alpaca daily bars, latest trade, news; deterministic features), `echo/scout.py` (volume-spike / 20-day-breakout screener with liquidity, staleness, overextension and cooldown filters), `echo/runner.py` (`cycle()`: scout -> news -> swarm -> gate -> execute, one new position per cycle, `reconcile()` first). `python scripts/scan_once.py` runs the Scout read-only on live data.

Data limits the agents are told about: daily bars only (no intraday), IEX-feed volume on the free tier, news headlines only (no social/whale-flow source yet, so the Sentiment agent has little to work with and should return NEUTRAL).
