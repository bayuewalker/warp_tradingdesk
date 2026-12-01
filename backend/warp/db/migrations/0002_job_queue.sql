-- W.A.R.P 0002: Postgres job queue (ADR-003 — replaces Blueprint §3/§11 Redis). Claimed with FOR UPDATE SKIP LOCKED.
-- Every job references a persisted entity and carries an idempotency key; handlers must be idempotent.

create table public.jobs (
  job_id uuid primary key,
  job_type text not null check (job_type in (
    'SCREEN_UNIVERSE', 'ANALYZE_CANDIDATE', 'RUN_AGENT', 'VALIDATE_SIGNAL', 'PUBLISH_SIGNAL',
    'DELIVER_OUTBOX', 'EXPIRE_SIGNALS', 'HEARTBEAT')),
  entity_type text not null check (entity_type in (
    'CANDIDATE_EVENT', 'AGENT_RUN', 'SIGNAL', 'OUTBOX_MESSAGE', 'SCHEDULE_TICK')),
  entity_id uuid not null,
  idempotency_key text not null unique check (length(idempotency_key) between 8 and 200),
  status text not null default 'QUEUED' check (status in ('QUEUED', 'RUNNING', 'SUCCEEDED', 'FAILED', 'DEAD')),
  attempt integer not null default 0 check (attempt >= 0),
  max_attempts integer not null default 5 check (max_attempts between 1 and 20),
  priority smallint not null default 5 check (priority between 0 and 9),
  available_at timestamptz not null default now(),
  lease_expires_at timestamptz,
  locked_by text,
  last_error text check (length(last_error) <= 2000),
  payload jsonb not null default '{}'::jsonb,
  correlation jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  finished_at timestamptz,
  constraint jobs_attempt_bounded check (attempt <= max_attempts),
  constraint jobs_running_has_lease check (status <> 'RUNNING' or (lease_expires_at is not null and locked_by is not null)),
  constraint jobs_dead_exhausted check (status <> 'DEAD' or attempt >= max_attempts),
  constraint jobs_available_after_created check (available_at >= created_at)
);
-- Claim path: lowest priority value first, then oldest available.
create index jobs_claim_idx on public.jobs (priority, available_at) where status in ('QUEUED', 'FAILED');
create index jobs_lease_idx on public.jobs (lease_expires_at) where status = 'RUNNING';
create index jobs_entity_idx on public.jobs (entity_type, entity_id);
create trigger jobs_touch before update on public.jobs
  for each row execute function public.warp_touch_updated_at();

-- Internal only (§12): RLS on, no policy, no grants for anon/authenticated.
alter table public.jobs enable row level security;
revoke all on table public.jobs from anon, authenticated;

insert into public.warp_schema_migrations (version, name) values (2, 'job_queue');
