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

## Run it (scheduler + dashboard)
```
export ALPACA_API_KEY=... ALPACA_SECRET_KEY=... ANTHROPIC_API_KEY=...
python scripts/run_bot.py        # loop + dashboard at http://127.0.0.1:8765  (?compact = small overlay)
python scripts/ui_demo.py        # preview the dashboard with sample data, no keys
python scripts/start.py          # guided: keys -> smoke test -> scan -> start bot
```
- **Scheduler** (`echo/scheduler.py`): each minute: KILL file -> flatten & stop; market closed -> idle; last 10 min -> flatten once, no entries; breaker tripped -> no LLM spend; else one cycle. Errors never trade.
- **Persistent state** (`state/`, git-ignored): breaker (losses, cooldown, max-drawdown halt), scout cooldowns and daily LLM budget, open-trade tracking. Atomic writes; a corrupt state file refuses to start rather than resetting the breakers. `python scripts/reset_halt.py` is the human-only reset.
- **Virtual equity** (`risk_management.equity_cap_usd: 20`): Alpaca paper accounts start at $100k; sizing and breakers act as if the account were $20 plus P&L.
- **Dashboard** (`echo/ui/`): positions, breaker, scout watch table with skip reasons, decisions with agent notes, settings (read-only), KILL button. Localhost only, Host-header check, CSRF token on the one POST.

## Group chat (`chatroom/`)
Instant-messenger UI for talking to several models at once. Separate from the trading code.
```
python scripts/chat.py --demo          # try the UI: canned replies, no keys
pip install -e .[chat]                 # only needed for non-Claude buddies
ant auth login                         # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
python scripts/chat.py                 # http://127.0.0.1:8770
python scripts/chat.py --models GPT    # model ids that buddy's key can use
```
- **Buddies** live in `chatroom.yaml`: Claude natively, anything else through an OpenAI-compatible endpoint (OpenAI, Gemini, OpenRouter, Ollama...). Keys come from env vars or `.env`.
- **Who answers:** everyone online, or only those you `@name`. Click a buddy for a private chat; *Away* leaves it out of the group.
- **Reply mode:** *all at once* = independent answers to the same history; *one after another* = each sees the previous replies (order rotates every turn).
- **Rounds** above 1 let the models answer each other, up to 5; it ends early when all of them pass. Cost grows with buddies x rounds x history length. Hover a message's time for its token counts.
- **History:** `state/chat/*.jsonl` (git-ignored). *New chat* renames the old file rather than deleting it.
- **How it works:** each model gets its own projection of the transcript (own lines = `assistant`, everyone else = labelled `user` turns), ordered by what it had seen when it spoke. See `chatroom/room.py`.
