# Legacy v0 audit (`legacy-v0` → `9fd79a1`)

Status: final for PR-001 · Date: 2026-12-01 (WIB) · Source of truth: Blueprint v1.0 (ADR-001)

The legacy MVP on `main` at `9fd79a130a4f2c36b94f549c0c8d97c9a97b50de` ("Harden startup, agent steps, and paper
analytics (#8)") is frozen under the annotated tag **`legacy-v0`**. It stays recoverable with
`git checkout legacy-v0`. W.A.R.P is rebuilt from scratch per Blueprint v1.0. No legacy module is imported or copied
into the new tree. Anything marked reusable is **re-implemented** against the blueprint contracts.

## 1. What the legacy tree is

| Area | Content |
| --- | --- |
| Stack | Python 3.12, FastAPI, Arq + Redis, SQLAlchemy 2 + psycopg 3, Alembic, aiogram, httpx, numpy, structlog |
| Runtime model | Cron bar-close cycle (`jobs/cycle.py::run_cycle`) driven by the Arq scheduler. It is not event-driven. |
| Deploy | `fly.toml` app `tradedesk-prod` (region `sin`, groups api/worker/scheduler/bot). The app was never created. |
| Frontend | Vite + React + TS static desk published to GitHub Pages (`gh-pages`), with no reachable API |
| Config | Versioned YAML in `config/` (universe, prefilter, validator, llm, schedule, spreads, blackout) |
| DB | Alembic `0001_initial` = `Base.metadata.create_all` |

## 2. Tests (run in this PR's session, on `legacy-v0`)

These commands were run from a clean clone at `9fd79a1` with Python 3.13.5 and the legacy dev dependencies installed:

```
$ PYTHONPATH=src python -m pytest -p no:cacheprovider
33 passed, 1 warning in 4.10s
$ ruff check src tests
All checks passed!
$ PYTHONPATH=src mypy src
Success: no issues found in 57 source files
```

The legacy frontend had 2 passing tests at the study run. CI (`.github/workflows/ci.yml`) is billing-locked: its jobs
fail in about 3 s with no steps run, so there is no independent green gate.

## 3. Module verdicts

Verdicts:
- **REUSABLE-BY-REIMPLEMENTATION**: the idea or behaviour is sound and will be rebuilt in `backend/warp` against the
  blueprint contracts. No code is carried over.
- **DISCARD**: not needed in the blueprint target.
- **CONFLICTS-WITH-BLUEPRINT**: it contradicts a blueprint section or a standing boss decision.

| Legacy module | What it does | Verdict | Blueprint citation |
| --- | --- | --- | --- |
| `core/settings.py` | pydantic-settings env loader | REUSABLE-BY-REIMPLEMENTATION | §17 names (minus `REDIS_URL`, ADR-003) |
| `core/safety.py` | Refuses startup when execution flags are on | REUSABLE-BY-REIMPLEMENTATION | §1, §12 "hard-disable live execution"; now also refuses paper (ADR-005) |
| `core/schemas.py` | Pydantic models for candidates and agent output | CONFLICTS-WITH-BLUEPRINT | §6 contract field names and `schema_version` differ; rebuilt in PR-004 |
| `core/models.py`, `store.py` | SQLAlchemy models + repository | CONFLICTS-WITH-BLUEPRINT | §6 "append signal_events, never overwrite"; schema rebuilt in M1 PR-005 |
| `core/markets.py`, `core/clock.py` | Market sessions, injectable clock | REUSABLE-BY-REIMPLEMENTATION | §4 symbol registry, UTC normalisation |
| `core/logging.py` | structlog JSON with key redaction | REUSABLE-BY-REIMPLEMENTATION | §11 structured JSON logs with correlation ids, §12 redaction |
| `data/adapters.py` | Bybit public klines; Twelve Data (no key) | CONFLICTS-WITH-BLUEPRINT | §4 provenance and §17 vendor decision; crypto fallback becomes Binance public klines (ADR-002) |
| `data/guards.py` | Freshness, length, weekend gap, ATR band | REUSABLE-BY-REIMPLEMENTATION | §4 quality gates |
| `data/indicators.py` | EMA/RSI/ADX/ATR/MACD/breakout | REUSABLE-BY-REIMPLEMENTATION | §4 screening features, fixtures-tested (§13 unit) |
| `screener/discovery.py` | TradingView `scanner.tradingview.com` discovery | REUSABLE-BY-REIMPLEMENTATION | §4 forbids undocumented APIs; allowed only by the ADR-002 exception |
| `screener/filters.py`, `prefilter/scoring.py` | Universe filters, weighted score, XAU slot | REUSABLE-BY-REIMPLEMENTATION | §4 "screening is candidate generation"; thresholds versioned |
| `agents/graph.py`, `agents/tools.py` | Serial StubAgent/GraphAgent, 7 roles | CONFLICTS-WITH-BLUEPRINT | §5 parallel specialists + COMMANDER durable graph with checkpoints (M3 PR-016/017) |
| `llm/router.py`, `limiter.py`, `accounting.py`, `spike.py` | NVIDIA→OpenRouter router, circuit, budgets | REUSABLE-BY-REIMPLEMENTATION | §5 provider routing (ADR-006); defects below |
| `validator/rules.py`, `levels.py`, `confidence.py` | Deterministic SL/TP/R:R/caps checks | REUSABLE-BY-REIMPLEMENTATION | §7 Risk Engine with reason codes; min R:R needs a decision (open question) |
| `signals/lifecycle.py`, `ranking.py` | Transition table, ranking | CONFLICTS-WITH-BLUEPRINT | §6 state names differ; rebuilt in PR-004 |
| `notify/formatter.py`, `outbox.py`, `telegram.py` | Telegram outbox with claim/lease | REUSABLE-BY-REIMPLEMENTATION | §9 transactional outbox, once per idempotency key |
| `bot/main.py`, `bot/handlers.py` | aiogram allowlist and admin bot | REUSABLE-BY-REIMPLEMENTATION | §9, §12 least privilege |
| `execution/adapters.py` | NullExecutor, Mt5Gateway, ThreeCommasAdapter (all refuse) | DISCARD | §1/§12: no order route may exist in MVP. The new tree has no executor modules at all (ADR-005). |
| `outcomes/simulator.py`, `track.py`, `soak.py` | R-only paper outcome simulator, edge gate | DISCARD (for MVP) | §8 paper engine deferred to phase 2 (ADR-005); the phase-2 ledger is account-based |
| `jobs/cycle.py`, `runtime.py`, `worker.py`, `scheduler.py` | Arq cron cycle and worker | CONFLICTS-WITH-BLUEPRINT | §3 event → persist → queue; ADR-003 Postgres queue, no Arq/Redis |
| `api/main.py`, `read_model.py` | `/healthz`, `/readyz`, `/api/desk`, admin, WS | REUSABLE-BY-REIMPLEMENTATION | §9/§10, §12 "separate public dashboard data from internal agent traces" |
| `cli.py` | Ops CLI | DISCARD | Replaced by per-group entrypoints (§11) |
| `migrations/` | `create_all` migration | CONFLICTS-WITH-BLUEPRINT | §11 "migrations as release jobs", §12 RLS (M1 PR-005) |
| `config/*.yaml` | Versioned thresholds | REUSABLE-BY-REIMPLEMENTATION | §4 "thresholds versioned and configurable" |
| `frontend/` | Static read-only desk | CONFLICTS-WITH-BLUEPRINT | §10 UX spec; M5 rebuild uses the prototype (below) |

## 4. Known legacy defects (verified in the `9fd79a1` source)

1. **Alembic ignores `DATABASE_URL`.** `migrations/env.py` reads `sqlalchemy.url` from `alembic.ini`
   (`sqlite:///./tradedesk.db`), so the Fly release job would migrate a throwaway sqlite file. PR #9 fixes it on its branch.
2. **LLM retry has no backoff or jitter.** `llm/router.py` loops `for attempt in range(retries + 1)` and retries immediately
   after a timeout or a non-JSON reply.
3. **The cycle holds one DB transaction across LLM calls.** `jobs/runtime.py` opens one session for the whole cycle, and
   `run_cycle` makes the agent calls inside it (up to 180 s × 5 candidates). This is unsafe on the Supabase pooler.
4. **Rejected validations are stored without `candidate_id`.** `jobs/cycle.py:189` calls
   `repo.add_validation(None, None, False, ...)`, so a rejection cannot be traced to its candidate.
5. **Secret name mismatch.** The GitHub repo secret is named `TELEGRAM_BOT`, but the code reads `TELEGRAM_BOT_TOKEN`.
6. **No XAU/forex candle source.** XAU/USD and FX use Twelve Data, whose key is intentionally absent, so the priority market
   cannot be scored live. The vendor decision is open (§17).

Other debt: `repo.signals()` loads every signal each pass; `llm_calls.http_status` is hard-coded to 200; prompt version
and output hash are not persisted (§5); no Postgres integration tests or failure injection (§13).

## 5. Open legacy PRs

| PR | Title | Head | Status |
| --- | --- | --- | --- |
| #9 | Audit production startup and the paper XAU path (Supabase/RLS) | `d79a9cf` | **Superseded** by the Blueprint v1.0 rebuild. Left open; boss decides. |
| #10 | Restyle the read-only desk to the Blueprint v1 prototype | `91dd1d7` | **Superseded** by the Blueprint v1.0 rebuild. Left open; boss decides. |

Neither PR is edited, commented on, or closed by this work.

## 6. Dashboard reference for M5

The UI source of truth is boss's **Blueprint v1 prototype** ("W.A.R.P Trading Desk · Paper Mode v1.0",
`blueprint-v1-prototype.html`). It is the reference for the M5 dashboard (PR-022…PR-026). In the MVP its
"PAPER MODE · SIMULATED" badge becomes **SIGNALS ONLY · NO EXECUTION** (ADR-005). PR-002 adopts only its design tokens
(colors, Inter/JetBrains Mono, card/card-hd grammar, nav) with no data. The UI must never show fake data.
