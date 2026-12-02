-- 0006 security hardening (PR-027): persistent auth failure limiter (§12 "rate-limit ingress").
-- One row per client key. Postgres is the source of truth so the limit holds across api restarts
-- and machines; the api only INSERTs failure timestamps and prunes expired ones.

create table public.auth_failures (
  client_key text not null check (length(client_key) between 1 and 128),
  failed_at timestamptz not null default now(),
  primary key (client_key, failed_at)
);
create index auth_failures_prune_idx on public.auth_failures (client_key, failed_at desc);

alter table public.auth_failures enable row level security;
revoke all on table public.auth_failures from anon, authenticated;

insert into public.warp_schema_migrations (version, name) values (6, 'auth_failures');
