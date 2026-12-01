# W.A.R.P architecture (Blueprint v1.0 target, signals-only MVP)

W.A.R.P is a modular monolith (§1: "no microservice sprawl"). It has one Python package, `warp`, and one container
image. The process groups (§11) are separate entrypoints of the same image.

## Layers (§3, with the standing decisions applied)

| Layer | Components | Package | Notes |
| --- | --- | --- | --- |
| Ingress | FastAPI webhook/API | `warp.api` | Authenticate, validate, persist, enqueue, ack fast; no LLM call in the request (§4) |
| Market intelligence | Scanner + data adapters | `warp.market` | TradingView public scanner (ADR-002) + Binance public klines fallback for crypto |
| Orchestration | COMMANDER + durable graph | `warp.orchestration` | Checkpoints persisted in Postgres |
| AI specialists | VANTAGE, ATLAS, ORACLE, QUANT, SENTINEL, AEGIS | `warp.agents` | Structured outputs only (§6 agent result) |
| Provider routing | NVIDIA → OpenRouter | `warp.providers` | ADR-006; ids pending verification |
| Decision controls | Signal engine + Risk Engine | `warp.signals`, `warp.risk` | Deterministic, with reason codes (§7) |
| ~~Paper execution~~ | — | — | **Deferred to phase 2** (ADR-005) |
| Delivery | Telegram worker + WebSocket | `warp.delivery` | Transactional outbox (§9) |
| Persistence | Supabase PostgreSQL | `warp.db` | Source of truth and audit |
| Transport | Postgres job queue | `warp.queue`, `warp.scheduler` | **Replaces Redis** (ADR-003) |
| Monitoring | Heartbeats, stale-feed alerts | `warp.monitor` | Independent watchdog (§11) |
| Cross-cutting | Settings, logging, safety | `warp.core`, `warp.contracts` | Startup refuses any execution flag (ADR-005) |

## Data flow (MVP)

```
TradingView scanner ─┐                       (Binance klines fallback for crypto, ADR-002)
TradingView webhook ─┼─► api/market ──► persist candidate_event ──► jobs (Postgres, SKIP LOCKED)
                     │                                                │
                     │                     orchestrator ◄─────────────┘
                     │                          │ fan-out (bounded time/tokens)
                     │        VANTAGE · ATLAS · ORACLE · QUANT · SENTINEL · AEGIS ──► providers: NVIDIA → OpenRouter
                     │                          │ fan-in (agent_result, validated)
                     │                 signal engine ──► Risk Engine (deterministic, reason codes)
                     │                          │ APPROVED → PUBLISHED (signal_events appended)
                     │                          ▼
                     └──────────── outbox ──► telegram worker ──► Telegram (ranked signal)
                                        └──► WebSocket/API ──► dashboard (SIGNALS ONLY · NO EXECUTION)
```

There is no order, fill, position, or broker path anywhere in the MVP.

## Process groups (§11)

| Group | Entrypoint | MVP deploy state |
| --- | --- | --- |
| web (`api`) | `warp.entrypoints.web` (uvicorn) | Deployed: `/healthz`, `/readyz`, status, admin API (M1) |
| worker | `warp.entrypoints.worker` | Deployed (PR-008): generic Postgres-queue worker; internal `/healthz` on 8081 |
| scanner | `warp.entrypoints.scanner` | Commented placeholder until M2 |
| orchestrator | `warp.entrypoints.orchestrator` | Placeholder until M3 |
| ai-worker | `warp.entrypoints.ai_worker` | Placeholder until M3 |
| signal-worker | `warp.entrypoints.signal_worker` | Placeholder until M4 (risk + lifecycle only, no paper jobs) |
| telegram | `warp.entrypoints.telegram` | Placeholder until M5; exactly 1 machine |
| scheduler | `warp.entrypoints.scheduler` | Deployed (PR-008): exactly 1 machine + advisory-lock leader; internal `/healthz` on 8081 |
| monitor | `warp.entrypoints.monitor` | Placeholder until M5 |

## Boundaries

- **Execution:** none. `LIVE_EXECUTION_ENABLED`, `MT5_EXECUTION_ENABLED`, `THREECOMMAS_EXECUTION_ENABLED`, and
  `PAPER_TRADING_ENABLED` must all be `false`, or the process refuses to start. No broker, exchange, or Redis client is
  importable. A test asserts this from PR-003 on.
- **Secrets:** only via Fly secrets. None in Git, image layers, logs, or frontend build args (§11/§12).
- **Model output** is untrusted input: schema-validated, escaped in the UI, never executed (§12).
- **R:R** is computed by the backend, never taken from model output (§6).
