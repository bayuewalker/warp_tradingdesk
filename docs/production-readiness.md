# Production readiness audit

Audit date: 2026-12-01. Base: `main` at `9fd79a130a4f2c36b94f549c0c8d97c9a97b50de`. This pull request does not deploy and does not update `gh-pages`.

No secret values are recorded here. The host secret names already in use are `OPENROUTER_API_KEY`, `NVIDIA_API_KEY`, and `TELEGRAM_BOT`.

## 1. Deployment audit

`fly.toml` names a Fly app `tradedesk-prod` in region `sin` and runs four processes from one image. A read-only check on 2026-12-01, using the Fly token already in this workspace, found no app with that name. The token can see one personal org. Its apps are a suspended builder and `warp3c-bayue`. `warp3c-bayue` is a different program: its machine is stopped, its release v53 completed on 2026-11-28, and its database is a sqlite file at `/data/warp.db`. It has no `DATABASE_URL`. This pull request does not start that app and does not copy its secrets.

| Process | Command | Machine |
| --- | --- | --- |
| api | uvicorn on port 8080 | shared-cpu-1x, 512 MB |
| scheduler | arq `SchedulerSettings` | shared-cpu-1x, 512 MB |
| bot | `python -m tradedesk.bot.main` | shared-cpu-1x, 512 MB |
| worker | arq `WorkerSettings` | shared-cpu-2x, 1 GB |

Only the API process is on the HTTP service. The Fly check hits `/healthz` every 15 seconds. `auto_stop_machines` is off and at least one API machine stays up. Release command is `alembic upgrade head`.

The image is `python:3.12-slim`, installs the package, and runs as uid 10001. It copies `src`, `config`, and `migrations`. It does not copy tests or the frontend. The frontend is a separate GitHub Pages site.

There is no Fly deploy workflow. `.github/workflows/ci.yml` runs on pull requests and on pushes to `main` and `cursor/**`. `.github/workflows/pages.yml` is manual and is not the live path; the live desk is the `gh-pages` branch. Last published Pages commit before this audit: `ba6ae70b1559a550e8c1e3eee195424ac7e97c81`, built from main `9fd79a1`.

The current Fly revision was not read. Doing so needs the Fly account, and this audit does not touch production secrets.

## 2. Configuration drift that this PR fixes

- Alembic read `sqlalchemy.url` from `alembic.ini` (`sqlite:///./tradedesk.db`) and ignored `DATABASE_URL`. A Fly release could report success while migrating a throwaway file. `migrations/env.py` now uses `DATABASE_URL` when it is set and does not log the URL.
- Production worker startup accepted a sqlite URL and an empty `REDIS_URL`. It now refuses both. Local sqlite remains allowed.
- The worker wrote a heartbeat only inside a cycle. After a restart, production `/readyz` stayed unavailable until the first bar. Startup now records `idle` and a heartbeat after the safety checks pass. Shutdown still records `stopped`.
- The scheduler could enqueue the same bar more than once. The queue id is now `cycle:{timeframe}:{bar}`. The database unique key `(timeframe, bar_close_time)` still makes a second cycle return `duplicate`.
- CI typechecked and built the desk, and did not run `npm test`. It now runs the frontend tests too.

`/healthz` stays a liveness check. `/readyz` runs `SELECT 1` and, when a worker is required, rejects a missing, stale, stopped, or error heartbeat. Local mode reports the worker as not required. The default stale window is 7200 seconds, which covers the hourly cycle.

Telegram claims store a lease. An expired `sending` row returns to pending. Telegram cannot deduplicate that retry, so recovery is at-least-once. A row that already has a sent message id is not sent again.

## 3. Agent pipeline

The runtime order is market data, then Vantage, Atlas, Oracle, Quant, Sentinel, and Aegis, then `validate`, then persistence, then the outbox. Commander does not call a model. NVIDIA is the primary provider in `config/llm.yaml`. OpenRouter is the fallback. A missing primary key does not open the circuit. Timeout and malformed JSON fall over in tests.

Aegis approval does not skip the validator. A rejected proposal is not inserted. Sentinel `policy_change` is ignored. Oracle stays `unavailable` when news is unavailable and does not call a model. Steps are stored on the agent run.

`NullExecutor` is the only executor the cycle calls. MT5 and 3Commas return disabled and do not open a client. Live, MT5, and 3Commas flags must stay false. Paper trading must stay true.

## 4. XAU/USD fixture evidence

`tests/test_readiness.py::test_xau_fixture_publishes_once_then_books_tp1_and_the_final_close` passed. It uses the closed-bar fixture book and the local stub agent. It is not a live market fill and it does not call Telegram.

Observed from that run:

- The cycle completed and persisted an `XAU/USD` long with entry above the stop, two targets, and a positive risk/reward.
- The stored validation row passed.
- The desk payload included the signal and the Vantage and Aegis steps.
- The recording sender received the gold message once. The body contained the signal short id and the text "not an order". A second drain sent nothing.
- A fixture candle through the first target moved the signal to `TP1_HIT`. Closed-trade count stayed 0 and the equity curve stayed empty. The realised total equalled the positive partial from the stored exit leg.
- A later fixture candle through the second target, with the low above the moved stop, closed the signal as `CLOSED_TP`. The trade list and equity curve then contained that close, and the partial field cleared.

Live XAU ingestion is still blocked. Non-USDT candles are fetched by the Twelve Data adapter, and this project does not require `TWELVEDATA_API_KEY`. TradingView is used for discovery. A symbol with no stored candles is skipped. No Twelve Data key was added.

## 5. Telegram

The fixture evidence above is a recording sender, not a live chat. A live send was not attempted. `TELEGRAM_BOT` was not read. Until a production worker with that secret and `TELEGRAM_CHAT_ID` runs a cycle, live delivery remains unverified.

## 6. Frontend

The desk reads `GET /api/desk` and `GET /api/signals/{id}`. Empty API data stays empty. There is no deposit control, order ticket, or simulate button. Agent labels come from the latest run's steps. A failed refresh now marks the badge `STALE` and the engine line `ENGINE STALE` while keeping the last payload on screen. The error banner still shows the failure.

The production build in this audit emitted `assets/index-CYiuDVQC.js`. It was not published.

## 7. Test evidence

Commands run in this workspace on `feat/production-readiness-audit` after the Supabase amendment. The frontend was not changed by that amendment; its results are from the earlier audit commit on the same branch.

| Check | Result |
| --- | --- |
| `python3 -m ruff check src tests` | Passed |
| `python3 -m mypy src` | Passed, 57 files |
| `python3 -m pytest -q --tb=short --disable-warnings` | 40 passed |
| `npm test` | 2 passed |
| `npm run typecheck` | Passed |
| `PAGES_BASE=/warp_tradingdesk/ npm run build` | Passed |

The two tests added after the first audit commit cover the Supabase URL check, the pool sizes, the 500 MB warning, and database-URL redaction. `docs/test-report.md` records the same 40.

GitHub Actions run `46594951238` for commit `b1d98f2fe3cba8a67c5048850f9a7bf2a05af31d` failed. Job `test` (`142461627976`) ran from 2026-12-01T07:00:59Z to 2026-12-01T07:01:02Z, with `steps` empty and `runner_id` 0. No test step started. That is the account billing lock. This document does not claim a green Actions run.

## 8. Fixes in this pull request

- Alembic follows `DATABASE_URL`.
- Production refuses sqlite and a missing `REDIS_URL`.
- Worker startup records an idle heartbeat.
- One scheduler job id per closed bar.
- A failed desk refresh is shown as stale.
- CI runs the frontend unit tests.
- Regression tests cover each of those, plus the XAU fixture lifecycle.

## 9. Database

The current database is SQLAlchemy, not a Supabase client. Local and tests use sqlite. Production previously accepted any non-sqlite URL. It now requires a Supabase Postgres URL. API, worker, and bot all open `DATABASE_URL`. The frontend has no database client and no Supabase key.

`DATABASE_URL`, `DATABASE_MIGRATION_URL`, `SUPABASE_URL`, and the Supabase key names were unset in this workspace. The Fly org visible to this token has no `DATABASE_URL` secret and no `tradedesk-prod` app, so a live Supabase connection was not made and no migration was run. No production data was copied or deleted. The architecture, free-plan limits checked on 2026-12-01, and the backup limits are in `docs/database.md`.

## 10. Remaining blockers

- `tradedesk-prod` does not exist in the Fly org this token can read. `warp3c-bayue` is stopped, uses sqlite, and is not this desk. There is no running revision to compare with `main`. This PR must not be deployed from the audit.
- No Supabase project was opened. `DATABASE_URL` is unset here and is not set on the only Fly app. Do not infer a migration from the sqlite tests. Set the session-pooler URL on the desk app before the first migration, and do not paste it into the repo.
- Live XAU candles are not on TradingView yet. The fixture test is the paper-lifecycle evidence.
- NVIDIA has not been called live. The pinned id is unverified. OpenRouter was verified on 2026-11-30.
- Live Telegram delivery is unverified.
- GitHub Actions cannot run until the billing lock is cleared.
- `gh-pages` stays on `ba6ae70` until a later merge is explicitly approved.
- An expired Telegram claim can send a second copy. That is at-least-once, not exactly-once.
- `/readyz` is public. It exposes a heartbeat timestamp and a status word, not credentials.
