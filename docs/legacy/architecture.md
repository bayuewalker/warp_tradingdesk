# Architecture

W.A.R.P remains a modular monolith. This note records the boundaries that the hardening pass enforces. It does not replace `docs/PLAN.md`.

## Processes

| Process | Responsibility | Startup gate |
| --- | --- | --- |
| API | Public desk reads, authenticated admin routes, readiness | Execution flags must stay in paper mode |
| Worker | Cycles, model calls, paper outcomes, outbox | Production also requires `AGENT_BACKEND=graph`, `NVIDIA_API_KEY`, `OPENROUTER_API_KEY`, and `ADMIN_API_TOKEN` |
| Scheduler | Enqueues cycle jobs | Same image, no broker client |
| Bot | Allowlisted Telegram commands and outbox drain | Execution flags must stay in paper mode |

`StubAgent` remains available for local seed and tests. The worker calls `enforce_worker` before it builds an agent, so production cannot fall through to the stub.

## Agents

Commander schedules the run in process and does not call a model. Vantage, Atlas, Oracle, Quant, Sentinel, and Aegis each return JSON that is validated before it is kept. A failed schema or a provider error is stored on that step. A required failure becomes `NO_TRADE`. Oracle is `unavailable` when `news_status` is `unavailable`, and no model call is made for it.

Quant does not supply the risk multiple the validator uses. The backend computes that multiple from Atlas entry, stop, and first target and stores it on the Quant step. Sentinel may return `policy_change: true`; the graph records `policy_change_ignored` and does not write `config/validator.yaml`. Aegis can approve a proposal. `validate` still has to pass. The cycle always calls the validator before insert, notification, or the null executor.

Each kept step is stored on `agent_runs.decision.steps` with status, timestamps, provider, model, latency, token counts, summary, and error. Successful model calls are also rows in `llm_calls`.

## Risk and execution

The validator is deterministic and does not call a model. `NullExecutor` is the only executor the cycle calls. `Mt5Gateway` and `ThreeCommasAdapter` return `disabled` and do not open a network client. `LIVE_EXECUTION_ENABLED`, `MT5_EXECUTION_ENABLED`, and `THREECOMMAS_EXECUTION_ENABLED` must be false. `PAPER_TRADING_ENABLED` must be true. API, bot, and worker startup all refuse the opposite.

## Data shown on the desk

The desk reads `GET /api/desk`. Agent labels come from the latest run's steps, ordered by start time. Performance numbers come from `outcomes` joined to `signals`. A realised point is dated from the close event, not from signal creation. The realised total adds fully closed outcomes and the booked exit-leg R of an open `TP1_HIT`, net of stored cost. Win rate, expectancy, profit factor, the equity curve, and the trade list stay on fully closed outcomes. Unrealised R is the remaining mark when a stored candle close exists. There is no cash balance and no invented equity.

`/readyz` checks the database. When a worker is required, it also requires a heartbeat newer than `WORKER_STALE_SECONDS` and a status other than `stopped` or `error`. Local mode reports the worker as not required. The Telegram outbox stores a claim lease. An expired lease returns to pending. Telegram cannot deduplicate that retry, so recovery is at-least-once. A row that already has a sent message id is not sent again.

## Providers

NVIDIA is the primary provider in `config/llm.yaml`. OpenRouter is the fallback. A missing primary key does not open the circuit. Timeout, HTTP 429, HTTP 5xx, and a schema miss follow the existing retry and failover rules. Model ids stay pinned.
