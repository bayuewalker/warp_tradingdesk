# Database

Checked on 2026-12-01 against the Supabase pricing, billing, compute, backup, and connection documents. No secret values are in this file.

## What the desk uses today

The desk does not use the Supabase client or the Data API. API, worker, and bot share one SQLAlchemy engine pointed at `DATABASE_URL`. Alembic uses `DATABASE_MIGRATION_URL` when that is set, and otherwise uses `DATABASE_URL`.

Local runs and the test suite use sqlite. That stays the local default. Production startup now refuses any URL that is not Supabase Postgres. A Neon URL, a sqlite URL, and an empty URL all fail that check.

Tables, all server-side:

| Table | What it stores |
| --- | --- |
| `candles` | Closed bars used by the paper tracker |
| `cycles` | One row per timeframe and bar close |
| `candidates` | Screener rows for a cycle |
| `agent_runs` | Specialist steps for a run |
| `llm_calls` | Provider, model, tokens, and latency |
| `signals` | Paper signals |
| `signal_events` | Status transitions, including closes |
| `validations` | Deterministic validator result |
| `notifications` | Telegram outbox |
| `outcomes` | Fills, exit legs, and realised R |
| `system_state` | Pause flag and worker heartbeat |
| `audit_log` | State changes |
| `execution_attempts` | Disabled executor results |

`0001_initial` creates those tables from the models. `0002_supabase_guard` adds the lookup indexes and, on Postgres only, enables and forces row-level security. It revokes `anon` and `authenticated` when those roles exist. There is no policy that allows the Data API to read or write. The SQLAlchemy role is the database role in the connection string, which on Supabase is the `postgres` role and bypasses row-level security. The anon key and the service-role key are not read by this app and must not be added to the frontend.

No production rows were copied or deleted. `DATABASE_URL` was unset here. A read-only Fly check on 2026-12-01 found no `tradedesk-prod` app and no `DATABASE_URL` secret, so this change did not connect to a live project. The other Fly app, `warp3c-bayue`, is stopped and stores its own sqlite file. It is not a Supabase database and it is not a migration target for this desk.

## Fly and the free-plan pool

Fly machines are persistent. Supabase's direct host is IPv6 unless a paid IPv4 add-on is enabled, and that add-on is not part of the free plan. The shared pooler is IPv4 on every plan.

Use the shared session pooler for the four Fly processes:

`postgresql://postgres.[PROJECT-REF]:[PASSWORD]@[POOLER-HOST]:5432/postgres`

Copy the host from the Supabase Connect dialog. Do not invent it from the region. Set `sslmode=require` if the copied string does not already have it. Store it as the Fly secret `DATABASE_URL`.

The app keeps its own pool at 2 connections with no overflow for port 5432, and at 1 connection for the transaction pooler on port 6543. Four processes at 2 connections stay under the free-plan session pool size of 15. The transaction pooler allows 200 clients, but it drops prepared statements, so the app disables them on port 6543. Migrations should use the direct URL in `DATABASE_MIGRATION_URL` when the network can reach it. Do not point Alembic at port 6543.

Each checkout pings the connection first and gives up after 10 seconds. A failed open is retried twice. The error returned to logs and to `/readyz` does not include the URL. `/healthz` stays up. `/readyz` returns 503 when `SELECT 1` fails. The worker does not publish, notify, or simulate a close when the database cannot be opened. Live execution stays disabled either way.

## Free-plan limits

From the Supabase pricing and compute pages on 2026-12-01:

| Limit | Free plan |
| --- | --- |
| Price | $0 |
| Active projects | 2 |
| Database size | 500 MB per project, Nano compute, up to 0.5 GB RAM |
| Inactivity | The project pauses after 7 days |
| Egress | 5 GB |
| Direct connections | 60 |
| Pooler clients | 200 |
| Default pool size | 15 |
| File storage | 1 GB |

A paused project makes the API unready and the worker fail closed. It does not place an order.

The worker reads `pg_database_size` on Postgres. At 400 MB it logs that the database is near the 500 MB limit. At 500 MB it logs that the limit has been reached. It does not buy a larger plan and it does not delete rows. Candle history is the table most likely to grow. There is no Realtime subscription and the desk does not poll Postgres; the public desk polls the API.

## Backups

Supabase's backup document says daily backups are for Pro, Team, and Enterprise. Point-in-time recovery is a paid add-on. Free projects are told to export with `supabase db dump` and keep that dump somewhere else. Deleting the project removes its data and any stored backups. This repository does not run that dump. Take one before the first production migration, and do not restore over the project until that dump exists.

## Migration

`alembic upgrade head` is the Fly release command. On a new Supabase project it creates the tables, indexes, and row-level lock. It does not import sqlite data. Run it once the `DATABASE_MIGRATION_URL` or `DATABASE_URL` secret points at the empty project and a dump of anything already in production has been stored.
