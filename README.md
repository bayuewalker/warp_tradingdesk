# W.A.R.P Trading Desk

W.A.R.P Autonomous Trading Intelligence, rebuilt from scratch on **Blueprint v1.0** (ADR-001).

**MVP = real-time signals only (ADR-005).** The flow is the TradingView screener, then AI analysis, then deterministic
risk/strategy validation, then a ranked signal (entry zone / SL / TP / R:R) to Telegram and the dashboard.
**No execution of any kind**: no live, paper, broker, or exchange path. The process refuses to start if any
execution flag is `true`.

The legacy MVP is frozen at tag [`legacy-v0`](../../tree/legacy-v0) (audit: `docs/audit/legacy-v0-audit.md`).

## Layout (modular monolith)

```
backend/warp/      Python 3.12 package: api, core, contracts, market, orchestration, agents, providers,
                   risk, signals, delivery, queue (Postgres), scheduler, monitor, db, entrypoints
backend/tests/     pytest suite (no network, no LLM calls)
frontend/          Vite + React + TS dashboard shell (prototype design tokens, SIGNALS ONLY · NO EXECUTION)
contracts/         generated JSON Schemas (PR-004)
docs/              architecture, ADRs, audit; docs/legacy holds the pre-rebuild docs
Dockerfile         one non-root image for every process group
fly.toml           app warp-tradingdesk (sin); M0 runs the `api` group only
```

## Local development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
make check                                # every gate: secret scan, ruff, mypy --strict, pytest+cov, eslint, tsc, vitest, build
python -m warp.entrypoints.web            # http://localhost:8080/healthz
cd frontend && npm ci && npm run build    # dashboard shell
```

Settings use the Blueprint §17 names (`.env.example`, placeholders only). `REDIS_URL` does not exist (ADR-003).
`DATABASE_URL` is optional until M1.

## Status
See `PROJECT_STATE.md` (PR-001…PR-030) and `IMPLEMENTATION_LOG.md`.
