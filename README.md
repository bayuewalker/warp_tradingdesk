# Warp Trading Desk

Signal pipeline for forex, gold, and crypto. Screening and analysis run on a schedule. Orders are not placed.

```
TradingView screener  ->  multi-agent analysis  ->  risk validation  ->  Telegram
                                                              |
                                                              v
                                                    opportunities desk (read only)
```

Gold (`XAU/USD`) is the priority symbol. Forex majors and liquid crypto are screened on the same 1H and 4H cycles. A validated signal carries an entry, stop, and take-profit. The desk shows those levels. It does not send them to a broker.

| Phase | What it does | Order placement |
| --- | --- | --- |
| MVP | Screener, agents, validator, Telegram, paper outcomes | None |
| 2 | Read-only trading desk | None |
| 3 | MT5 gateway on a Windows VPS, after a human approves | Not in this build |
| 4 | 3Commas adapter | Not in this build |

The LLM never submits an order. `NullExecutor` is the only executor wired into the cycle.

## Stack

Python 3.12, FastAPI, Arq, Postgres, Redis, Fly.io region `sin`. NVIDIA is the primary model API. OpenRouter is the fallback. Both are OpenAI-compatible.

Reference code, not imported at runtime:

- [TradingAgents](https://github.com/bayuewalker/TradingAgents) for the analyst, debate, trader, and risk roles
- [Vibe-Trading](https://github.com/bayuewalker/Vibe-Trading) for deploy habits only

## Layout

```
config/                 universe, prefilter, validator, llm, schedules
src/tradedesk/          pipeline, bot, api, disabled executors
frontend/               read-only desk
docs/PLAN.md            build contract
docs/adr/               decisions
docs/runbook.md         operator steps
```

## Local run

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
tradedesk seed
tradedesk serve
```

The API listens on `http://127.0.0.1:8080`. Health is `/healthz`. With `APP_ENV=local` the seed database is `tradedesk.db` and the desk token is `dev-admin-token`.

```bash
cd frontend
npm install
npm run dev
```

The dev server proxies `/api`, `/admin`, `/healthz`, and `/ws` to port 8080.

## Tests

```bash
ruff check src tests
mypy src
pytest
```

Network, Telegram, NVIDIA, and brokers are not required. Adapters and the LLM router take injected transports.

## Deploy

Process groups in `fly.toml`: `api`, `worker`, `scheduler`, `bot`. Postgres and Redis are managed. Secrets stay in `fly secrets set` and are listed in `docs/PLAN.md`. This repository does not ship a filled `.env`.

Read `docs/PLAN.md` before changing the funnel, the validator, or the edge gate.
