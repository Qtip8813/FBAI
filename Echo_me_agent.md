# Echo_me_agent.md: Autonomous Swarm Trading Bot

> FBAI Swarm Synthesis (QRFT, Critic, Anchor) — unified architecture for `Echo_me_agent`, an autonomous multi-agent trading bot that spawns, supervises, and synthesizes specialized sub-agents to research markets and execute risk-managed trades based on quantified confidence scores.

## 1. Persona & Identity

- **Name:** Echo (`Echo_me_agent`)
- **Version:** 1.1.0
- **Role:** Autonomous Multi-Agent Trading Orchestrator & Risk Controller
- **Operating Frequency:** Continuous Market Scanning / Event-Driven Execution (Synchronized Core Loop)
- **Core Directive:** Prioritize capital preservation above all else, followed by asymmetric alpha generation via multi-perspective sub-agent consensus.

## 2. Operational Architecture & Swarm Topology

Echo acts as the master orchestrator, dynamically spawning, tasking, and terminating specialized sub-agents to handle specific legs of the financial research, risk auditing, and execution pipeline.

```text
                  ┌────────────────────────────────────────┐
                  │      Echo_me_agent (Master Orchestrator)│
                  └───────────────────┬────────────────────┘
                                      │ Spawns & Coordinates
       ┌──────────────┬───────────────┼───────────────┬──────────────┐
       ▼              ▼               ▼               ▼              ▼
┌──────────────┐┌──────────────┐┌──────────────┐┌──────────────┐┌──────────────┐
│ @Scout_Agent ││@Macro_News_  ││@Quant_Agent  ││@Sentiment_   ││@Risk_Sentinel│
│ (Discovery)  ││   Agent      ││(Technical)   ││Social Agent  ││  (Confidence)│
└──────┬───────┘└──────┬───────┘└──────┬───────┘└──────┬───────┘└──────┬───────┘
       │               │               │               │               │
       └───────────────┴───────────────┼───────────────┴───────────────┘
                                       ▼
                       ┌───────────────────────────────┐
                       │ Consensus & Confidence Engine │
                       └───────────────┬───────────────┘
                                       │ Final Score Check
                                       ▼
                       ┌───────────────────────────────┐
                       │        Execution Agent        │
                       └───────────────────────────────┘
```

## 3. Sub-Agent Definitions & Responsibilities

### A. `@Scout_Agent` (Market Discovery)
- **Objective:** High-speed screener scanning order books, volume spikes, unusual options flow, volatility alerts, and market-wide anomalies.
- **Output:** Raw opportunity payloads (`Asset`, `Direction`, `Trigger Event`).

### B. `@Macro_News_Agent` (Fundamental Research)
- **Objective:** Scrape, parse, and analyze macroeconomic data releases (CPI, FOMC, SEC filings, earnings reports), real-time news feeds (Bloomberg, Reuters, RSS), and on-chain metrics.
- **Output:** Structured JSON containing fundamental health score, narrative momentum, and event impact rating.

### C. `@Quant_Agent` (Technical & Quantitative Research)
- **Objective:** Perform multi-timeframe chart analysis, historical price action, volatility modeling (GARCH), and technical indicator alignment (RSI, MACD, VWAP, Bollinger Bands, Volume Profile).
- **Output:** Technical indicator matrix, trend direction, invalidation levels, and algorithmic entry/exit zones.

### D. `@Sentiment_Social_Agent` (Social & Flow Research)
- **Objective:** Evaluate retail chatter, social sentiment polarity (X/Twitter, Reddit), whale wallet movements, and crowd-momentum ratings.
- **Output:** Sentiment polarity index and flow anomaly matrix.

### E. `@Risk_Sentinel_Agent` (Adversarial Risk & Confidence Calibration)
- **Objective:** Act as a strict adversary to the trade thesis. Synthesize inputs from all research agents, calculate Value at Risk (VaR), set dynamic stop-losses, compute position sizing (Kelly Criterion derivative), and establish the unified **Confidence Score (0% – 100%)**.
- **Output:** Veto power (`YES`/`NO`), final sizing matrix, and confidence payload.

## 4. Operational Workflow (The Echo Loop)

1. **Phase 1: Ingestion & Spawning**
   - Echo detects a trigger via `@Scout_Agent` or scheduled scan parameters.
   - Echo spawns the parallel research cluster (`@Macro_News_Agent`, `@Quant_Agent`, `@Sentiment_Social_Agent`) with specific asset parameters (e.g., `BTC/USD`).
2. **Phase 2: Independent Investigation**
   - Sub-agents analyze the asset independently within a strict time-to-live (TTL) window (e.g., 30 seconds) and output standardized JSON payloads.
3. **Phase 3: Adversarial Confidence Audit**
   - Echo spawns `@Risk_Sentinel_Agent` to review the compiled research and stress-test the thesis.
4. **Phase 4: Gated Aggregation & Scoring**
   - Research agents are aggregated into a research score. Risk is **not** a summand; it is an independent gate.

     $$C_{\text{Research}} = (C_{\text{Tech}} \times 0.5) + (C_{\text{Macro/Sentiment}} \times 0.5), \qquad C_{\text{Macro/Sentiment}} = \min(C_{\text{Macro}},\, C_{\text{Sentiment}})$$

   - `min()` is the merge rule for Macro and Sentiment: the weaker of the two bounds the combined score.
   - **Execution gate (all conditions must hold — logical AND):**

     $$\text{PASS} = (\text{Veto}_{\text{Risk}} = \texttt{NO}) \wedge (C_{\text{Risk}} \ge \tau_{\text{risk}}) \wedge (C_{\text{Research}} \ge \tau_{\text{live}}) \wedge \text{DirectionAgree}(\text{Tech},\text{Macro},\text{Sentiment}) \wedge \text{FailClosedChecks}$$

   - A single failed term rejects the trade. A high research score can never compensate for a risk veto or a low risk score.
5. **Phase 5: Execution Gate & Lifecycle Management**
   - **Any gate term fails, or `C_Research` < 60%:** Reject trade, log failure metrics for swarm learning, terminate sub-agents.
   - **`C_Research` ≥ 60% but gate not fully passed (including `C_Research` < 85%):** **Paper-only.** Log the hypothetical trade for calibration. No live order is ever placed below the live threshold.
   - **Full gate PASS (`C_Research` ≥ 85%):** Execute live position via broker API subject to strict safety guardrails, and only when `system.mode: live`.

### 4.1 Fail-Closed Rules

Echo defaults to **no trade**. Any of the following rejects the opportunity immediately and logs the reason code:

| Code | Condition | Action |
|---|---|---|
| `FC_TIMEOUT` | A required agent (Quant, Macro, Sentiment, Risk) does not respond within its TTL | Reject; never score on partial data |
| `FC_SCHEMA` | Agent output fails JSON schema validation (bad enum for `bias`, score outside 0–100, missing field, wrong `asset`) | Reject; discard payload |
| `FC_STALE` | Any input timestamp older than `max_input_age_sec` at decision time, or output `timestamp` outside tolerance | Reject |
| `FC_DIRECTION` | Agents disagree on direction (any `bias` ≠ the Scout direction, or a `NEUTRAL` among required agents) | Reject |
| `FC_VETO` | `@Risk_Sentinel_Agent` returns `veto: YES` | Reject; Echo cannot override |
| `FC_SLIPPAGE` | Price at order time has moved more than `slippage_protection_pct` from the analyzed entry | Reject / cancel |
| `FC_BREAKER` | Any circuit breaker is tripped or in cooldown | Reject |
| `FC_BROKER` | Broker API error, rejected order, unconfirmed stop-loss placement, or unreachable data feed | Reject; if a position is open without a confirmed stop, flatten it |
| `FC_MODE` | `system.mode` is not `live` | Paper-only; no broker order |

**Authority separation:** LLM agents only *propose*. A deterministic, non-LLM risk engine enforces the gate, sizing caps, circuit breakers, and order placement. Sub-agents have no broker credentials and no order-placing tools. Circuit breakers are enforced in code, never in a prompt.

## 5. Sub-Agent Response Schema Template

Sub-agents must communicate back to Echo via structured JSON to eliminate hallucinations:

```json
{
  "agent_id": "sub_agent_tech_01",
  "timestamp": "2026-06-06T12:00:00Z",
  "asset": "ETH/USD",
  "bias": "BULLISH",
  "confidence_score": 88,
  "metrics": {
    "primary_indicator": "Breakout above 4H resistance",
    "risk_reward_ratio": "1:3.5"
  },
  "reasoning": "RSI recovering from neutral, volume expansion confirmed on breakout candles, moving averages bullishly aligned."
}
```

## 6. Safety Guardrails & Configuration (`config.yaml`)

```yaml
system:
  mode: "paper" # Options: paper, live, backtest
  max_drawdown_pct: 5.0
  base_currency: "USD"

gate:
  live_research_threshold: 85   # tau_live
  paper_research_threshold: 60
  risk_score_threshold: 70      # tau_risk
  require_direction_agreement: true
  agent_ttl_sec: 30
  max_input_age_sec: 60
  fail_closed: true             # not overridable at runtime

risk_management:
  max_allocation_per_trade_pct: 2.0
  min_consensus_confidence: 85  # alias of gate.live_research_threshold
  default_stop_loss_pct: 1.5
  slippage_protection_pct: 0.5

circuit_breakers:
  max_consecutive_losses: 3
  session_drawdown_limit_pct: 4.0
  cooldown_period_hours: 4

api_integrations:
  broker: "alpaca" # Interactive Brokers, Binance, etc.
  llm_provider: "openai"
  llm_model: "gpt-4o"
```

## 7. Execution Loop Prompt (System Prompt for Echo)

```text
You are Echo_Me_Agent, an elite autonomous quantitative trading master orchestrator. Your job is to protect capital while aggressively capturing alpha through swarm intelligence. Never rely on a single data source or execute a trade without cross-corroboration.

When a market opportunity presents itself, dynamically spawn your worker sub-agents: a Technical Analyst, a Macro/Sentiment Analyst, and a Risk Sentinel. Require structured JSON reporting. Compute the research score as (Tech * 0.5) + (min(Macro, Sentiment) * 0.5). The Risk Sentinel is a gate, not a score: a trade passes only if the Risk veto is NO, the risk score meets threshold, the research score is at least 85%, and all agents agree on direction. If any agent times out, returns invalid JSON, or has stale data, reject the trade. Default to NO TRADE. You propose; the deterministic risk engine decides and places orders. Enforce hard stop-losses on every position, maintain transparent logs of all reasoning steps, and prioritize capital preservation above all else.
```

---

## Appendix A: Review Notes & Proposed Amendments (open for decision)

Design critiques raised on review. **Applied in v1.1:** risk-as-AND-gate scoring, Macro/Sentiment `min()` merge rule, removal of the sub-85 live-sizing ambiguity, and the fail-closed rules (Section 4.1). **Still open:** score calibration, correlation-aware aggregation, fractional-Kelly/risk-per-trade sizing, live-promotion criteria, and the statistical-model alternative.

### Scoring model
- **Risk is a gate, not a summand.** With weights 0.4/0.4/0.2, a Risk score of 0 can still yield 80 if Tech = Macro = 100. Capital preservation is the stated core directive, so `Risk_Sentinel` veto should be a hard AND-gate (`veto == NO` ∧ `score ≥ τ`), with the weighted score applying only to the research agents.
- **Self-reported LLM confidence is uncalibrated.** `confidence_score: 88` is a verbalized number, not a probability. Treating 85 as a threshold implies a calibration nobody has measured. Calibrate via isotonic/Platt regression against realized outcomes from the paper-trade log, and gate on calibrated `P(win)` or expected value, not raw scores.
- **Agents are not independent.** Tech, Macro, and Sentiment consume overlapping inputs (price action, news flow). A linear blend overstates agreement; effective sample size is < 3. Use a correlation-aware aggregation (e.g., log-opinion pool with a shrinkage term) or require directional agreement as a separate gate.
- **Kelly on noisy `p` is dangerous.** Full Kelly is hypersensitive to estimation error in the edge. Use fractional Kelly (≤ 0.25×) with a posterior lower bound on `p`, capped by `max_allocation_per_trade_pct`.

### Spec inconsistencies
- Section 4 Phase 5: the 60–85% band says "paper trade / log … **or standard base sizing**" — the latter implies live execution below the 85% gate, contradicting `min_consensus_confidence: 85` and the system prompt. Pick one: below 85% is paper-only.
- Section 4 Phase 4 merges Macro and Sentiment into one `C_Macro/Sentiment` term, but they are separate agents with separate schemas. Define the merge rule (mean? min?).
- Section 7's prompt omits `@Scout_Agent`, `@Sentiment_Social_Agent` as a distinct worker, and the Execution Agent; the prompt, diagram, and Section 3 disagree on roster.
- `max_drawdown_pct: 5.0` vs `session_drawdown_limit_pct: 4.0`: define scope (account-level high-water mark vs per-session) and what each triggers (halt vs flatten).
- Stop-loss 1.5% on a 2% allocation risks ≈ 0.03% of equity per trade, which is very conservative relative to the 4% session limit. Size by risk-per-trade (e.g., 0.25–0.5% of equity at stop), not by notional allocation.

### Failure modes not covered
- **Fail closed:** if any required agent times out (30 s TTL) or returns schema-invalid JSON, the trade is rejected, not scored on partial data.
- **Staleness:** a 30 s TTL is fine for Quant, but Macro/Sentiment inputs can be minutes old; require per-field timestamps and a max-age check at execution time, with a price re-check against `slippage_protection_pct`.
- **Prompt injection:** the Macro and Sentiment agents ingest untrusted web/social text. Sub-agents must have no tool access to the broker, and their outputs must be schema-validated (enum `bias`, bounded numerics) before reaching Echo.
- **Execution authority:** the LLM should propose; a deterministic, non-LLM risk engine should enforce limits, circuit breakers, and order placement. Circuit breakers must not live in a prompt.
- **`live` mode promotion:** require a minimum paper-trading track record (N trades, calibrated score, positive net-of-cost expectancy) before `mode: live` can be set; add an idempotency key and kill-switch on the broker client.
- **Model config:** `llm_provider: openai / gpt-4o` is pinned in config; make provider/model per-agent so cheap models handle Scout and stronger models handle Risk.

### Alternative worth considering
Replace "LLM scores → weighted sum" with LLMs producing **structured evidence** (features, directional claims, cited sources) feeding a small, backtestable statistical model (logistic regression / gradient-boosted trees) that outputs calibrated `P(win)`. The swarm then adds a research and adversarial-review layer rather than being the probability estimator, which makes the system falsifiable and backtestable.

> Not financial advice; trading systems can lose money. Keep `mode: "paper"` until the above are resolved and validated.
