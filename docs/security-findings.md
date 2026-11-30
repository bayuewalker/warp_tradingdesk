# Security findings

Reviewed against the current tree. No secret values are included.

## Boundaries that are intentional

| Route | Who can call it | Why |
| --- | --- | --- |
| `GET /healthz` | Public | Process liveness. |
| `GET /readyz` | Public | Database readiness and the worker heartbeat timestamp. It does not include prompts or credentials. |
| `GET /api/desk` | Public | The GitHub Pages desk is read-only and has no login. |
| `GET /api/signals/{id}` | Public | Same desk. The id must be eight letters or digits. |
| `POST /admin/pause`, `POST /admin/resume` | Bearer `ADMIN_API_TOKEN` | Pauses publication only. |
| `GET /metrics` | Bearer `ADMIN_API_TOKEN` | Cycle and outbox counts. |
| `WS /ws/desk` | First message `{"token":"..."}` | Same admin token. A token in the query string is rejected so it does not land in an access log. |

Telegram commands are ignored unless the user id is on `TELEGRAM_ALLOWED_USER_IDS`. Pause, resume, status, and risk require `TELEGRAM_ADMIN_IDS`. No command enables a broker.

## Controls added

- Production worker startup fails when the agent backend is `stub` or either model key is missing.
- API, worker, and bot startup fail when a live-execution flag is true or paper trading is false.
- Executor adapters still return disabled and do not construct an HTTP client.
- CORS in production drops localhost origins. Methods are GET, POST, and OPTIONS. Credentials are not allowed.
- Logs redact fields named like tokens or API keys.
- Outbox claims a row before send and stores a lease plus the notification id. A failed send returns the row to pending. An expired `sending` lease is reclaimed. Telegram cannot deduplicate that retry, so delivery after recovery is at-least-once. A row that already has a sent message id is not sent again.
- Model output is schema-checked. Sentinel cannot write risk policy. Aegis approval still passes through `validate`.

## Residual risk

- Public desk payloads include rationale text, prices, and agent summaries. That is the product boundary for the Pages site. Do not put prompts, keys, or raw provider bodies on those payloads.
- The admin token is long-lived. It is no longer accepted in the socket URL, but it is still a bearer secret. Rotate it in the host secret store.
- A crash after Telegram accepts a message and before the sent mark can be delivered again once the claim lease expires. That is at-least-once, not exactly-once.
- `/readyz` is unauthenticated. It exposes database status, a heartbeat timestamp, and the worker state word. Production requires a fresh heartbeat. Local mode reports the worker as not required.
- NVIDIA model ids are pinned but not re-verified in this pass. A live smoke test still needs the primary key outside this repo.
