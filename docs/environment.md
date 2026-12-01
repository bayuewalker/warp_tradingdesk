# Environment variables

Set these in the process environment or the host secret store. Do not commit values. Names already present in the repo secret store are `OPENROUTER_API_KEY`, `NVIDIA_API_KEY`, and `TELEGRAM_BOT`. This file does not list values.

| Name | Use |
| --- | --- |
| `APP_ENV` | `local` allows the dev admin token and local CORS origins. `production` refuses `StubAgent` on the worker and drops localhost CORS origins. |
| `LOG_LEVEL` | Structlog level. Secret-like keys are redacted. |
| `CONFIG_DIR` | Directory of the YAML bundle. Defaults to `./config`. |
| `DATABASE_URL` | Server-side SQLAlchemy URL. Local default is a sqlite file. Production must be a Supabase Postgres URL, preferably the shared session pooler on port 5432. Do not put the anon key or service-role key here, and do not put this URL in the frontend. |
| `DATABASE_MIGRATION_URL` | Optional direct Supabase URL for Alembic. When unset, Alembic uses `DATABASE_URL`. Use the direct 5432 URL for migrations when it is reachable. |
| `REDIS_URL` | Arq queue. Required in production. |
| `ADMIN_API_TOKEN` | Bearer token for `/admin/*`, `/metrics`, and the desk socket. Required on the production worker. Never put it in the socket URL. |
| `NVIDIA_API_KEY` | Primary model provider. Required on the production worker. |
| `OPENROUTER_API_KEY` | Fallback model provider. Required on the production worker. |
| `TELEGRAM_BOT_TOKEN` | Bot and outbox sender. The bot process exits when this is empty. |
| `TELEGRAM_CHAT_ID` | Destination for published signals. |
| `TELEGRAM_ALLOWED_USER_IDS` | Comma-separated users that may talk to the bot. |
| `TELEGRAM_ADMIN_IDS` | Comma-separated users that may pause, resume, or read status. |
| `AGENT_BACKEND` | `graph` in production. `stub` is local and test only. |
| `AGENT_MODE` | `full` or `lite`. Lite still runs the seven roles and only relaxes the validator agreement count. |
| `DESK_ORIGIN` | Extra browser origin for CORS. |
| `DESK_ORIGINS` | Comma-separated extra origins. |
| `SENTRY_DSN` | Optional. Empty leaves error tracking off. |
| `LIVE_EXECUTION_ENABLED` | Must stay `false`. |
| `MT5_EXECUTION_ENABLED` | Must stay `false`. |
| `THREECOMMAS_EXECUTION_ENABLED` | Must stay `false`. |
| `PAPER_TRADING_ENABLED` | Must stay `true`. |
| `WORKER_REQUIRED` | When unset, production expects a worker and other environments do not. `true` makes `/readyz` fail if the heartbeat is missing, stale, stopped, or in error. |
| `WORKER_STALE_SECONDS` | Heartbeat age that fails readiness when a worker is required. Default is 7200. |
| `VITE_API_BASE` | Absolute http(s) origin baked into a desk build. Leave empty until an API is reachable. |
| `VITE_API_TOKEN` | Optional local admin token for the desk dev server. Production Pages builds must not embed it. |

`TWELVEDATA_API_KEY` is not required. Market events and discovery stay on TradingView. Do not add a Twelve Data key for this phase.

`NEWS_API_KEY` is unused. Oracle shows unavailable while news status is unavailable.
