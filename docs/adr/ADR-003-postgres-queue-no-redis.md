# ADR-003: Postgres job queue + advisory-lock scheduler instead of Redis

Status: Accepted (boss, 2026-12-01) · Date: 2026-12-01 · Supersedes: Blueprint §3 "Transport: Redis", §11 Redis endpoints, §17 `REDIS_URL`

## Context
Blueprint §3 lists Redis as the transport, with the boundary that "the canonical database is the source of truth ...
every queued job references a persisted entity and can be safely retried". Boss decided: no Redis.

## Decision
- The queue is a Supabase Postgres `jobs` table, claimed with `SELECT ... FOR UPDATE SKIP LOCKED`. It has lease expiry,
  attempt counters, bounded retry with backoff, and a dead-letter state.
- Every job envelope references a persisted entity (`entity_type`, `entity_id`) and carries an idempotency key. Handlers
  are idempotent and retry-safe. The envelope contract lands in PR-004.
- The scheduler runs as a single leader. A Postgres advisory lock (`pg_try_advisory_lock`) guards it, and Fly runs it as
  exactly one machine. Periodic jobs are also idempotent per (job, period).
- No `redis`, `arq`, or other Redis client is a dependency. A test enforces this from PR-003.

## Consequences
- One fewer managed service and one fewer secret. Transactional enqueue happens in the same DB transaction as the entity.
- Throughput is bounded by Postgres. That suits the MVP volume (a handful of candidates per bar).
- Connection budgeting on the Supabase pooler matters. Workers must not hold a transaction open across LLM calls (legacy
  defect 3).
- §13 "Redis enqueue/retry" tests become Postgres queue claim/lease/retry tests.
