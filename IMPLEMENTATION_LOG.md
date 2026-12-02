# IMPLEMENTATION_LOG — W.A.R.P Trading Desk

Append-only. Newest entries at the bottom. Times are WIB (UTC+7).

## 2026-12-01 — PR-001 repo audit and docs
- Tagged `legacy-v0` (annotated) → `9fd79a1`; pushed the tag only.
- Ran the legacy gates on `9fd79a1`: pytest 33 passed (1 warning); ruff all checks passed; mypy no issues in 57 files.
- Moved the legacy docs to `docs/legacy/` (history preserved).
- Added `docs/audit/legacy-v0-audit.md`, `docs/audit/reference-repos.md`, `docs/architecture.md`, ADR-001…006,
  `PROJECT_STATE.md`, and this log. No code changes.

## 2026-12-01 — PR-002 monorepo scaffold
- PR-001 merged as #11 (`ea237cd`).
- Removed the legacy layout (`src/`, `tests/`, `config/`, `migrations/`, `alembic.ini`, old `frontend/`, legacy
  `Dockerfile`/`fly.toml`/`pyproject.toml`, the manual `pages.yml` workflow). It stays recoverable at `legacy-v0`.
- Added `backend/warp` (14 subpackages + `entrypoints`), typed §17 settings without `REDIS_URL`, JSON logging with
  redaction, `core/safety.py` (refuses live/MT5/3Commas/paper flags), FastAPI `/healthz`, and stubs for 8 process groups.
- Added the `frontend/` Vite + React + TS shell with the prototype tokens and the permanent SIGNALS ONLY · NO EXECUTION label.
- Added a non-root `Dockerfile` (frontend build stage + python:3.12-slim) and `fly.toml` (app `warp-tradingdesk`,
  `sin`, `api` group only, `/healthz` check, other groups commented). It boots without a DB or Redis.
- Local: pytest 33 passed; frontend `npm run build` OK; `/healthz` returns 200 locally.
- Docker: `docker build` OK; container `/healthz` 200, `/` serves the shell, runs as uid 10001; `PAPER_TRADING_ENABLED=true` refuses startup.

## 2026-12-01 — PR-003 CI, lint, type and test gates
- PR-002 merged as #12 (`1727574`).
- Backend: ruff lint (incl. banned-api for MetaTrader5/ccxt/py3cw/redis/arq) + ruff format, mypy strict on `warp`,
  pytest with branch coverage (`fail_under = 90`), warnings as errors.
- Frontend: eslint (typescript-eslint strict + react-hooks), `tsc --noEmit`, vitest + Testing Library, build.
- `make check` runs everything; `.github/workflows/ci.yml` mirrors it (billing-locked, expected not to run).
- `backend/scripts/secret_scan.py` scans git-tracked files and never prints matches; tests use runtime-built samples.
- `test_forbidden_imports.py`: AST scan of every `warp` module + dependency list + no execution package.
- Local: `make check` → ALL GATES PASSED (74 backend tests, 96.47% coverage; 5 frontend tests).

## 2026-12-01 — PR-004 canonical contracts and lifecycle
- PR-003 merged as #13 (`ff74e65`).
- `backend/warp/contracts/`: `CandidateEvent`, `AgentResult` (+ `ProviderCall` metadata), `TradeProposal`
  (backend `risk_reward()`; any model-supplied R:R field is rejected), `RiskCheckInput`/`RiskDecision` with
  `RiskReasonCode` (shape only), `TelegramSignalMessage` (R:R and confidence label re-verified), `JobEnvelope`
  (ADR-003), and `SignalEvent`.
- `lifecycle.py`: a pure §6 transition function restricted by ADR-005. ACTIVE/CLOSED are deferred and unreachable.
  Every one of the 64 state pairs is tested.
- JSON Schemas generated into `contracts/` (`schema_version` 1.0). A snapshot test fails on drift.
- Local: `make check` → ALL GATES PASSED (261 backend tests, 99% coverage; 5 frontend tests).

## 2026-12-01 — M0 deploy
- PR-004 merged as #14 (`beb5e6d`). Fly app `warp-tradingdesk` (org personal, region `sin`) created and deployed
  from `beb5e6d`: release v1, one `api` machine. `/healthz` returned 200 and the dashboard shell was served.

## 2026-12-01 — PR-005 DB migrations and RLS
- `backend/warp/db/migrations/0001_core_schema.sql` creates `candidate_events`, `signals`, `signal_events`,
  `agent_runs`, `risk_decisions`, `outbox_messages`, `audit_log`, `heartbeats`, `system_controls`, and
  `warp_schema_migrations`.
- RLS is enabled on all of them, with read-only `desk_viewer_read` policies on the dashboard-facing tables.
- DB triggers enforce the §6 lifecycle (MVP states only) and keep the history tables append-only.
- `warp.db.connection` (psycopg 3, pooler-safe) and the `warp.db.migrate` runner (advisory lock, self-recording
  files). ADR-007.
- Integration tests run on an ephemeral local PostgreSQL 17 with Supabase role and `auth.jwt()` stubs.
- PR-005 merged as #15 (`9ffb16b`). `0001_core_schema` was applied to Supabase `yaxvwsskyeanajlaihvh` via MCP
  `apply_migration` and verified through `pg_tables`, `pg_policies`, `information_schema.columns`, the grants, and the
  triggers. Fly release v5 was deployed from `9ffb16b`.

## 2026-12-01 — PR-006 Postgres job queue
- `0002_job_queue.sql` adds the `jobs` table: RLS on, no policy, idempotency key unique, partial claim index, and
  lease/dead-letter constraints.
- `warp.queue.postgres`: `enqueue` (idempotent), `claim` (`FOR UPDATE SKIP LOCKED`, lease), `complete`, and `fail`
  (exponential backoff with full jitter, then DEAD after `max_attempts`). Also `extend_lease`, `reap_expired`, `stats`.
- `warp.scheduler.leader.LeaderLock`: a single leader via a session advisory lock (needs the session pooler on port
  5432 or a direct connection).
- No Redis or Arq (ADR-003). The forbidden-import guard is unchanged.
- PR-006 merged as #16 (`fecb6e3`). `0002_job_queue` was applied to Supabase and verified (jobs RLS on, 0 policies,
  0 anon/authenticated grants). Fly release v6.

## 2026-12-01 — PR-007 API, auth and health
- `/readyz` performs a real DB round-trip through a psycopg pool: server time plus applied vs expected schema version.
  It returns 503 when the DB is unconfigured, unreachable, or behind. `/healthz` stays liveness-only for the Fly check.
- `/api/v1/status` is public and non-sensitive.
- Admin routes (`/api/v1/admin/{queue,kill-switch,audit}`) use a bearer `ADMIN_API_TOKEN` (at least 32 chars,
  constant-time compare) and a per-client failure limiter (10 per 60 s, then 429).
- The kill-switch change and its audit-log row are written in one transaction.
- Security headers and `X-Request-ID` added. TLS is required for network DB hosts. Fly `release_command` runs the
  migration runner.
- The dashboard Health card shows the real `/readyz` DB status.
- PR-007 merged as #17 (`cc7cc88`). Fly release v7; `ADMIN_API_TOKEN` set afterwards (release v8), admin API live.

## 2026-12-01 — PR-008 Fly process groups
- `fly.toml` runs three groups from one image: `api`, `worker` (`warp.entrypoints.worker`) and `scheduler`
  (`warp.entrypoints.scheduler`, exactly one machine). Only `api` is public.
- `warp.runtime.worker`: claims due jobs with SKIP LOCKED for the job types it has handlers for (M1: `HEARTBEAT`),
  completes or fails them through the PR-006 retry/dead-letter path, writes a heartbeat row, reconnects with backoff.
- `warp.runtime.scheduler`: holds the `scheduler` session advisory lock (ADR-003; session pooler port 5432), re-verifies
  it each tick, enqueues one idempotent `HEARTBEAT` job per minute, reaps expired leases, writes a heartbeat with
  `leader: true|false`. A second instance only stands by and takes over when the leader's session ends.
- Worker/scheduler expose an internal `GET /healthz` on 8081 (200 while the loop ticks, 503 when stale), polled by Fly
  machine checks. `GET /api/v1/admin/processes` lists heartbeats.
- `0003_worker_process_group.sql` adds `worker` to the heartbeats process-group check.
- ADR-008: M2 vendors (TradingView scanner, Deriv public WS for XAU/FX, Binance public). `warp.market.deriv` pins
  the public URL and allowlists market-data message types; `test_deriv_guard.py` forbids buy/sell/proposal/OTP/account
  calls. `DERIV_API_TOKEN`/`DERIV_APP_ID` are optional settings, unused.
- Dashboard: the api serves the built desk at `/` (prototype styling, `SIGNALS ONLY · NO EXECUTION`). A Desk Status card
  reads the public `/api/v1/status` (publication kill switch, per-group alive counts, scheduler leader) every 30 s.
  `/api/v1/status` now carries an aggregated `processes` summary (no instance ids). No fake data: empty states only.

## 2026-12-01 — M2 signal pipeline (PR-009…019 + PR-025 consolidated)
- PR-008 merged as #18 (`f7329f6`), Fly release v9.
- Migration `0004_market_data`: `candles`, `market_snapshots` (RLS + viewer read), job type `REFRESH_MARKET`.
- `warp.market`: symbol registry (XAU, EUR/GBP/JPY, BTC/ETH/SOL), Deriv public WS candles through the ADR-008 guard
  (market data only), Binance public klines/bookTicker, TradingView public scanner, indicators, screener → candidate_events
  + DETECTED signals + ANALYZE_CANDIDATE jobs.
- `warp.providers.llm`: NVIDIA → OpenRouter router with per-day call/token caps; ids verified live (ADR-009).
- `warp.agents` + `warp.orchestration.graph`: VANTAGE/ATLAS/AEGIS (LLM, schema-validated), ORACLE/QUANT/SENTINEL/COMMANDER
  deterministic; backend levels and R:R; `warp.risk.engine` policy `risk-policy-2026.12-v1` (R:R ≥ 2).
- `warp.signals`: transitions with signal_events, ranked publish → outbox → DELIVER_OUTBOX; expiry/invalidation sweep.
- `warp.delivery.telegram`: allow-listed chats, rate limits, kill switch defers, audit `SIGNAL_SENT`.
- Scheduler enqueues refresh (1 min) and screen (15 min) when `PIPELINE_ENABLED`.

## 2026-12-01 — M5 dashboard = prototype, realtime (PR-022…026 consolidated)
- M2 pipeline merged as #19 (`67633fd`), Fly release v10; first live cycle: 4 candidates, 3 analysed (9 NVIDIA calls,
  no fallback), 3 REJECTED by the Risk Engine (R:R 0.40–1.00 < 2.00), nothing published.
- Migration `0005_realtime_notify`: statement-level `pg_notify('warp_desk', {t, op})` triggers on desk tables.
- API: `GET /api/v1/desk` (one read-only snapshot), `/signals/{id}`, `/candles/{symbol}`, `GET /api/v1/stream` (SSE fed by
  a LISTEN thread, debounced, 15 s pings), `POST /api/v1/admin/scan` (admin token, queues one screen job).
- Frontend rebuilt from `blueprint-v1-prototype.html`: its CSS verbatim, all ten views/components with real data, SSE with
  15 s polling fallback and a connection/last-updated indicator; simulation and paper controls disabled (phase 2).
- `no-sample-data.test.ts` fails the build on hardcoded sample arrays, seeded ledgers or `Math.random` in components.
- Merged #20 (`3e97128`, Fly v11) and polish #21 (`e2a80f9`, Fly v12). Visual diff vs prototype at 1440x900 and 390x844
  saved under `/workspace/warp-ui/compare/` (box). Live: SSE `hello` + `change` events observed from production.

## 2026-12-01 — PR-027 security hardening (M6)
- Migration `0006_auth_failures`: `auth_failures` (client_key, failed_at), RLS on, no policy, no anon/authenticated
  grants (internal only, §12). Postgres becomes the auth failure limiter's source of truth so the block survives
  restarts and holds across machines (replaces PR-007's in-process `FailureLimiter`; `warp/api/security.py` keeps a
  deprecation re-export to `warp/api/auth_limit.py`).
- `warp/api/auth_limit.py`: 10 failures per 60 s → 429 (the crossing attempt itself is refused, fail-closed); pruning
  covers the whole window; if the limiter store is unreachable the admin routes fail closed with 503 instead of
  granting unauthenticated availability.
- Token rotation: `ADMIN_API_TOKEN_PREVIOUS` keeps the old token valid (reported as `admin:rotated`) so the Fly secret
  can be rotated with zero downtime; unset it afterwards. Both tokens must be ≥ 32 chars.
- Audit redaction: `audit_log.details.client` stores only `ip:<sha256(salt+ip)[:12]>`; no raw client IPs anywhere.
- Hardened api headers: CSP (`default-src 'self'`, `object-src 'none'`, `frame-ancestors 'none'`), HSTS, Permissions-Policy.
- Schema tests updated for the exact-table set (`auth_failures` added) and a new guard: internal tables must have no
  policies and no anon/authenticated grants.
- Review found and fixed a critical bug in the branch's first version: the limiter raised `HTTPException(429)` inside
  `pool.connection()`, so psycopg rolled the transaction back and the failure rows/AUTH_BLOCK audit never persisted —
  the block did not survive the request. All limiter writes now commit, then the error is raised after the block exits.
  Regression tests: `test_block_persists_after_429`, `test_blocked_client_does_not_spam_desk_refresh` (blocked retries
  write nothing — `audit_log` is append-only with desk-notify triggers).
- ADR-010 recorded in PROJECT_STATE. PR opened as #23; local `make check` results to be pasted into the PR body before
  merge. Deployment after merge: apply migration 0006 (release command), verify schema version 6, set
  `ADMIN_API_TOKEN_PREVIOUS` during rotation, then unset.