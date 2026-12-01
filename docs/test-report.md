# Test report

Run on 2026-12-01 from `feat/production-readiness-audit` after commit `b1d98f2fe3cba8a67c5048850f9a7bf2a05af31d`. No live provider keys were used. No secret values are recorded here. The pytest count is 40. An earlier sentence in `docs/production-readiness.md` said 38; that counted the audit before the two Supabase tests. Both documents now say 40.

## Commands

```bash
python3 -m ruff check src tests
python3 -m mypy src
python3 -m pytest -q --tb=short
cd frontend && npm test
cd frontend && npm run typecheck
cd frontend && PAGES_BASE=/warp_tradingdesk/ npm run build
```

## Results

| Check | Result |
| --- | --- |
| ruff | Passed |
| mypy | Passed, 57 source files |
| pytest | 40 passed. One Starlette deprecation warning from FastAPI's test client |
| frontend `npm test` | 2 passed |
| frontend `tsc --noEmit` | Passed |
| frontend production build | Passed |

The tests cover production startup refusal of `StubAgent`, sqlite, and a missing queue, the paper-only execution flags, NVIDIA primary selection, OpenRouter fallback, Sentinel policy-change rejection, validator rejection of an Aegis-approved proposal, performance math, TP1 partial R inside the realised total, Alembic following `DATABASE_URL`, a worker idle heartbeat, one queue id per bar, an XAU/USD fixture from signal through TP1 and the final close, Telegram outbox delivery to a recording sender, public and private routes, and provider failures on the specialist steps.

GitHub Actions may still fail in about two seconds from the account billing lock. That is not a code failure.
