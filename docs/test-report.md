# Test report

Run on 2026-11-30 from the hardening branch. No live provider keys were used. No secret values are recorded here.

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
| pytest | 33 passed. One Starlette deprecation warning from FastAPI's test client |
| frontend `npm test` | 2 passed |
| frontend `tsc --noEmit` | Passed |
| frontend production build | Passed |

The new tests cover production startup refusal of `StubAgent`, the paper-only execution flags, NVIDIA primary selection, OpenRouter fallback on timeout and malformed JSON, Sentinel policy-change rejection, validator rejection of an Aegis-approved proposal, performance math from supplied closes only, an open TP1 whose booked R is included in the realised total and excluded from closed-trade stats, a single Telegram send after a failed attempt, public and private routes, and provider failures recorded on the specialist steps.

GitHub Actions may still fail in about two seconds from the account billing lock. That is not a code failure.
