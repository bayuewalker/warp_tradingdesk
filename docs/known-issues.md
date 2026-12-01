# Known issues

- GitHub Actions can fail in about two seconds with no runner steps because of the account billing lock. That is not a test failure. Local ruff, mypy, pytest, and the frontend checks are the gate until a runner is available.
- This audit does not deploy. On 2026-12-01 the Fly token in this workspace could not see `tradedesk-prod`. The only application app is `warp3c-bayue`, which is stopped and uses a sqlite file. It is not this desk.
- Supabase is the required production database, but `DATABASE_URL` is unset here and on that Fly app, so the live project was not connected and no production rows were moved.
- NVIDIA remains the primary route in config, and the fallback path is covered by tests. A live NVIDIA call is still unverified until `NVIDIA_API_KEY` is present outside this repo.
- Paper performance is in R from stored outcomes. There is no persisted cash balance, so the desk does not show an account equity in currency.
- Unrealised R exists only for an open paper fill that has both a stored entry and a stored candle. Partial realised R exists only for an open `TP1_HIT` whose exit legs store a price and a share. Otherwise those fields are null.
- The public desk and `/readyz` are unauthenticated on purpose. See `docs/security-findings.md`.
- Telegram does not accept an idempotency key. A claim that expires before the sent mark is stored can be delivered again, so recovery is at-least-once. A stored message id is not sent twice.
- Non-USDT candle fetches still have a Twelve Data adapter in the worker. This phase does not require `TWELVEDATA_API_KEY` and does not add one. Symbols without a usable candle are skipped.
- Oracle has no news provider. It is marked unavailable until a real news status is supplied.
- `StubAgent` is still the local default. Production worker startup refuses it.
