# ADR-007: Plain-SQL migrations, psycopg 3, RLS on every table

Status: Accepted · Date: 2026-12-01 (WIB)

## Context
M1 PR-005 needs DB migrations and RLS (§14). §11 asks for "migrations as release jobs with a single controlled
migration runner", and §12 asks for "Supabase RLS for user-facing data; service-role key only in trusted backend".
The blueprint does not mandate an ORM. The legacy `create_all` Alembic migration ignored `DATABASE_URL` (legacy defect 1).

## Decision
- **Driver:** psycopg 3 (`psycopg[binary,pool]`). No SQLAlchemy or Alembic. Queries are explicit SQL.
- **Migrations:** ordered plain-SQL files in `backend/warp/db/migrations/NNNN_name.sql`, shipped inside the package.
  - Each file ends by inserting its own `(version, name)` into `public.warp_schema_migrations`.
  - Files applied through the Supabase MCP `apply_migration` and files applied by the runner are therefore tracked
    identically.
- **Runner:** `python -m warp.db.migrate`.
  - It applies pending files, each in its own transaction, under a session advisory lock.
  - It refuses a renamed or reordered history. `--check` exits 1 if anything is pending.
  - With no `DATABASE_URL` it logs and exits 0.
- **RLS is enabled on every table.**
  - `anon` has no grants.
  - `authenticated` gets `SELECT` on dashboard-facing tables only, through the `desk_viewer_read` policy. The policy
    requires `auth.jwt() -> app_metadata ->> warp_role` to be in (`viewer`, `admin`). `app_metadata` is writable
    only with the service role, so self-signup grants nothing.
  - Internal traces (`agent_runs`, `audit_log`, `warp_schema_migrations`, `jobs`) have no policy at all (§12
    "separate public dashboard data from internal agent traces").
  - The backend connects as the table owner (`postgres`) over the Supabase session pooler.
- **Lifecycle in the database:**
  - `signals.state` changes only by appending a `signal_events` row. A trigger validates the transition against
    `warp_signal_transition_allowed`, which a test keeps identical to `warp.contracts.lifecycle`.
  - The trigger also enforces the sequence number, then updates the signal.
  - `signal_events` and `audit_log` are append-only.

## Consequences
- Integration tests run the real migration files on a throwaway local PostgreSQL, with Supabase role and
  `auth.jwt()` stubs. `make check` therefore needs PostgreSQL server binaries installed.
- Any schema change is a new numbered file. Applied files are never edited.
