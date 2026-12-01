# Warp Trading Desk plan

Build contract for the signal pipeline. Research and engineering notes, not investment advice. Nothing in the MVP places an order.

## System

A cycle starts at the 1H or 4H bar close. Stages talk through Postgres rows. Redis is only the job queue. Losing Redis must not lose a signal.

```
bar close
  -> data adapters and candle cache
  -> screener (forex, gold, crypto) and hard filters
  -> quant prefilter, top N, XAU/USD reserved slot
  -> agent graph (NVIDIA, OpenRouter fallback)
  -> deterministic validator
  -> signals table + notification outbox
  -> Telegram
  -> paper outcome tracker
```

The read-only desk and the executors attach later to the same signal row. They do not get a private copy of the decision.

## Markets

Every cycle screens all three groups. None is optional.

| Group | Base symbols | Candles |
| --- | --- | --- |
| Gold (priority) | XAU/USD | Twelve Data |
| Forex | EUR/USD, GBP/USD, USD/JPY, AUD/USD, USD/CAD, USD/CHF | Twelve Data |
| Crypto | BTC/USDT, ETH/USDT, SOL/USDT | Bybit public klines |

TradingView is discovery and a cross-check, not the source of truth. The scanner is unofficial. A failed scan logs a warning and the cycle continues with the base universe. Local indicators win a disagreement above 10 percent relative difference.

XAU/USD is fetched, scored, and analysed first. If its prefilter score is at least 60 it occupies one reserved slot inside the top N (default 5). The other slots go to forex and crypto by score. A gold score below 60 does not get a signal. Priority is a ranking and slot rule. It does not relax the stop, the reward-to-risk minimum, the daily cap, the cooldown, or the USD-direction cap.

When two signals share a confidence value, XAU/USD ranks first. The opportunities page opens on gold when a gold signal exists.

## Work packages

The four boxes in the target workflow map to packages.

| Box | Package | Done when |
| --- | --- | --- |
| TradingView market screener | WP-A | Replay of cached candles is stable. A scanner failure still yields the base universe. Guards drop bad candles. |
| AI analysis engine | WP-C | Structured decisions, NVIDIA then OpenRouter, full and lite modes. Tools read the candle cache only. |
| Risk and strategy validation | WP-B | Stop, take-profit, confidence, and paper outcomes are pure functions with table tests. |
| Trade opportunities desk | Phase 2 | Every published signal is visible with levels, rationale, and paper outcome. No order ticket. |
| Telegram | WP-D | Outbox delivers at most once. Restart does not drop or duplicate a signal. |
| MT5, then 3Commas | Phase 3 and 4 | Not built. Adapters refuse `submit`. |

Phase 0 lands the repo, CI, Fly process groups, config, and the signal schema. WP-E adds logs, admin alerts, the runbook, and the soak checklist.

## Signal contract 1.0

Identity is `(symbol, timeframe, direction, signal_bar_time)`. The database unique key makes a double cycle harmless.

Required levels: entry (`MARKET` or `LIMIT`), stop, one or two take-profits, reward-to-risk, confidence, rank. Rationale fields are capped at 600 characters. Reference prices come from the data feed and are labelled as such.

States: `PUBLISHED`, `HELD`, `PENDING_ENTRY`, `OPEN`, `TP1_HIT`, `CLOSED_TP`, `CLOSED_SL`, `CLOSED_BE`, `CLOSED_TIME`, `EXPIRED`, `INVALIDATED`, `REJECTED`. Every transition is a `signal_events` row. Execution may later add `SENT` and `FILLED` without redefining these states.

## Validator

Pure code. The agent proposal is not a signal until this layer says so.

- Stop distance is 0.5 to 3.0 ATR. A clamp that moves the distance by more than 50 percent rejects the proposal.
- TP1 is at least 1.5R. Take-profits stay within 6 ATR of entry and stay ordered.
- Confidence is `0.50 * prefilter + 0.30 * agreement + 0.20 * regime`, minus penalties. It is a rank, not a win probability. Minimum 65.
- Penalties: news unavailable −5, fallback model −3, levels adjusted −5.
- Caps: 5 active signals, 10 published or held per UTC day, 2 active signals with the same net USD direction, 8-bar cooldown per symbol and direction.

Forex and gold do not publish across the weekend gap. Crypto runs all week. A manual YAML file is the news blackout list.

## Agents

The locked roles are Commander, Vantage, Atlas, Oracle, Quant, Sentinel, and Aegis. Commander schedules the run in process and does not call a model. Vantage reads regime and bias. Atlas reads structure and proposes levels. Oracle reads macro and news, and is unavailable when the news feed is. Quant comments on uncertainty. The backend computes risk-to-reward from Atlas levels and does not treat model confidence as a win probability. Sentinel checks exposure, spread, and volatility. A policy-change flag from Sentinel is ignored. Aegis writes the final recommendation. The deterministic validator still accepts or rejects that recommendation. Each step is stored on the agent run with status, timestamps, provider, latency, tokens, and error.

Upstream TradingAgents still returns free text (`FINAL TRANSACTION PROPOSAL`) and its tools call equity vendors. Those two facts are why the runtime graph lives in this repo. The fork stays the reference. Tools in this graph receive an `as_of` timestamp and refuse later candles. They never call the network during a run. Local seed still uses StubAgent. Production worker startup refuses that backend.

Provider order is NVIDIA (`https://integrate.api.nvidia.com/v1`), then OpenRouter (`https://openrouter.ai/api/v1`). Failover on HTTP 429, 5xx, a 60 second timeout, or a schema miss after one retry. The circuit opens after three consecutive failures and stays open for five minutes. A signal that used any fallback call is tagged `model_path = fallback`.

Model ids in `config/llm.yaml` stay pinned. Do not replace them with `latest`. On 2026-11-30 the OpenRouter id `meta-llama/llama-3.3-70b-instruct` was in `/v1/models` and returned trader JSON under `response_format: json_object`. Probes that day used 424 tokens. The daily cap remains 2,000,000 tokens. NVIDIA is still unverified because `NVIDIA_API_KEY` was not available; `OPENROUTER_API_KEY` is the agent secret this check used. A missing primary key is skipped and does not open the circuit. A live OpenRouter call is still `model_path=fallback` until NVIDIA is configured.

## Paper outcomes

The tracker simulates fills. It does not send orders. A candle that touches both the stop and a target counts as a stop. A market entry fills at the next open plus 0.05 ATR of adverse slippage. Half the position is closed at TP1 and the rest moves to breakeven. Spread from `config/spreads.yaml` is a cost in R.

The edge gate is registered here, before any soak result exists:

- at least 100 closed paper signals
- expectancy at least +0.15R after costs
- profit factor at least 1.3
- no single symbol, including XAU/USD, contributes more than 40 percent of net R
- net R is positive in at least two of gold, forex, and crypto
- the mean R is reported with a bootstrap interval

Operational soak gates (14 days, private chat): at least 95 percent of cycles unattended, p95 bar-close to Telegram within 6 minutes, zero duplicate signals, zero lost notifications, outcome classification at least 95 percent on a 20-signal manual review, fallback drill, kill-switch drill, structural validity at least 95 percent.

## Desk

Private, read only, laid out like a desktop terminal: list on the left, chart in the centre, rationale on the right. Screener tabs are Gold, Forex, and Crypto. Charts are TradingView Lightweight Charts with entry, stop, and take-profit lines. There is no social feed, no leaderboard, and no order button.

## Execution boundary

`ExecutorAdapter` is the seam. `NullExecutor` is wired into the cycle and records `not_sent`. `Mt5Gateway` and `ThreeCommasAdapter` exist so the seam is real, and both refuse `submit`. Fly.io does not run Windows. An MT5 gateway would be a later process on a Windows VPS that pulls approved signals. 3Commas stays an open choice between Signal Bot and Smart Trade because DCA and grid logic are not this signal's single stop and two targets.

## Process and secrets

One Fly app, process groups `api`, `worker`, `scheduler`, `bot`. The bot scales to exactly one. Region `sin`.

Secrets, never committed: `NVIDIA_API_KEY`, `OPENROUTER_API_KEY`, `TWELVEDATA_API_KEY`, `NEWS_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `TELEGRAM_ALLOWED_USER_IDS`, `TELEGRAM_ADMIN_IDS`, `DATABASE_URL`, `REDIS_URL`, `ADMIN_API_TOKEN`.

## Tests that must stay green

Unit tests for indicators, prefilter, validator, confidence, and the outcome simulator. Contract test for signal JSON. Replay test for the prefilter. Router tests for failover and the circuit breaker. Outbox test for one signal under a repeated cycle. Executor test that MT5 and 3Commas cannot report a sent order.
