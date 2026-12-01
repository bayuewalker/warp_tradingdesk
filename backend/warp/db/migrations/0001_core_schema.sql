-- W.A.R.P 0001: core schema (Blueprint v1.0 §3, §6, §7, §9, §11, §12; ADR-003, ADR-005).
-- Signals-only MVP: lifecycle stops at PUBLISHED (+ REJECTED/EXPIRED/INVALIDATED). No order/fill/position tables.
-- RLS is enabled on every table. The backend connects as the table owner; dashboard reads require an
-- authenticated JWT whose app_metadata.warp_role is 'viewer' or 'admin' (set only by the service role).

create table public.warp_schema_migrations (
  version integer primary key,
  name text not null,
  applied_at timestamptz not null default now()
);

-- ---------------------------------------------------------------- helpers
create function public.warp_touch_updated_at() returns trigger
language plpgsql set search_path = '' as $$
begin
  new.updated_at := now();
  return new;
end;
$$;

create function public.warp_reject_mutation() returns trigger
language plpgsql set search_path = '' as $$
begin
  raise exception 'table %.% is append-only (% rejected)', tg_table_schema, tg_table_name, tg_op
    using errcode = 'restrict_violation';
end;
$$;

-- Mirrors warp.contracts.lifecycle.ALLOWED_TRANSITIONS (a parity test keeps them identical).
create function public.warp_signal_transition_allowed(from_state text, to_state text) returns boolean
language sql immutable set search_path = '' as $$
  select (from_state, to_state) in (
    ('DETECTED', 'ANALYZING'), ('DETECTED', 'REJECTED'),
    ('ANALYZING', 'VALIDATING'), ('ANALYZING', 'REJECTED'), ('ANALYZING', 'EXPIRED'),
    ('VALIDATING', 'APPROVED'), ('VALIDATING', 'REJECTED'),
    ('APPROVED', 'PUBLISHED'), ('APPROVED', 'EXPIRED'),
    ('PUBLISHED', 'EXPIRED'), ('PUBLISHED', 'INVALIDATED')
  );
$$;

create function public.warp_is_desk_viewer() returns boolean
language sql stable set search_path = '' as $$
  select coalesce((auth.jwt() -> 'app_metadata' ->> 'warp_role') in ('viewer', 'admin'), false);
$$;

-- ---------------------------------------------------------------- candidate events (§6)
create table public.candidate_events (
  event_id uuid primary key,
  source text not null check (source in ('TRADINGVIEW', 'TRADINGVIEW_SCANNER', 'BINANCE', 'MARKET_DATA_ADAPTER')),
  symbol text not null check (symbol ~ '^[A-Z0-9][A-Z0-9._-]{1,23}$'),
  market text not null check (market in ('METAL', 'CRYPTO', 'FOREX', 'CRYPTO_SPOT')),
  timeframe text not null check (timeframe in ('M1', 'M5', 'M15', 'M30', 'H1', 'H4', 'D1')),
  event_type text not null check (event_type in ('SETUP_CANDIDATE', 'SCREENER_HIT')),
  direction_hint text not null check (direction_hint in ('BULLISH', 'BEARISH', 'NEUTRAL')),
  event_timestamp timestamptz not null,
  received_timestamp timestamptz not null,
  payload_version text not null default '1.0' check (payload_version = '1.0'),
  dedupe_key text not null unique check (length(dedupe_key) between 8 and 200),
  raw_payload jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);
create index candidate_events_symbol_time_idx on public.candidate_events (symbol, event_timestamp desc);

-- ---------------------------------------------------------------- signals (§6, ADR-005)
create table public.signals (
  signal_id uuid primary key default gen_random_uuid(),
  candidate_event_id uuid not null references public.candidate_events (event_id),
  instrument text not null check (instrument ~ '^[A-Z0-9][A-Z0-9._-]{1,23}$'),
  market text not null check (market in ('METAL', 'CRYPTO', 'FOREX', 'CRYPTO_SPOT')),
  timeframe text not null check (timeframe in ('M1', 'M5', 'M15', 'M30', 'H1', 'H4', 'D1')),
  state text not null default 'DETECTED' check (
    state in ('DETECTED', 'ANALYZING', 'VALIDATING', 'APPROVED', 'PUBLISHED', 'REJECTED', 'EXPIRED', 'INVALIDATED')
  ),
  state_version integer not null default 0 check (state_version >= 0),
  side text check (side in ('LONG', 'SHORT')),
  setup text check (length(setup) <= 280),
  proposal jsonb,
  entry_low numeric(30, 10) check (entry_low > 0),
  entry_high numeric(30, 10) check (entry_high > 0),
  stop_loss numeric(30, 10) check (stop_loss > 0),
  take_profits numeric(30, 10)[] check (cardinality(take_profits) between 1 and 3),
  risk_reward numeric(10, 2)[] check (cardinality(risk_reward) between 1 and 3),
  confidence_score smallint check (confidence_score between 0 and 100),
  rank smallint check (rank between 1 and 50),
  valid_until timestamptz,
  published_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint signals_entry_zone_ordered check (entry_low <= entry_high),
  constraint signals_rr_matches_tps check (cardinality(risk_reward) = cardinality(take_profits)),
  constraint signals_published_has_levels check (
    state not in ('PUBLISHED') or (side is not null and stop_loss is not null and take_profits is not null
      and risk_reward is not null and published_at is not null)
  )
);
create index signals_state_idx on public.signals (state, created_at desc);
create index signals_candidate_idx on public.signals (candidate_event_id);
create index signals_instrument_idx on public.signals (instrument, created_at desc);

-- Lifecycle state may only change through an appended signal_events row (§6: never overwrite history).
create function public.warp_guard_signal_state() returns trigger
language plpgsql set search_path = '' as $$
begin
  if tg_op = 'INSERT' then
    if new.state <> 'DETECTED' or new.state_version <> 0 then
      raise exception 'new signals start in DETECTED with state_version 0' using errcode = 'check_violation';
    end if;
  elsif (new.state is distinct from old.state or new.state_version is distinct from old.state_version)
        and coalesce(current_setting('warp.lifecycle_write', true), '') <> 'on' then
    raise exception 'signal state changes only through signal_events' using errcode = 'restrict_violation';
  end if;
  return new;
end;
$$;
create trigger signals_guard_state before insert or update on public.signals
  for each row execute function public.warp_guard_signal_state();
create trigger signals_touch before update on public.signals
  for each row execute function public.warp_touch_updated_at();

-- ---------------------------------------------------------------- signal events (append-only)
create table public.signal_events (
  id bigint generated always as identity primary key,
  signal_id uuid not null references public.signals (signal_id),
  sequence integer not null check (sequence >= 1),
  from_state text not null,
  to_state text not null,
  reason text not null check (length(reason) between 1 and 280),
  actor text not null check (actor in ('SYSTEM', 'ORCHESTRATOR', 'RISK_ENGINE', 'SCHEDULER', 'OPERATOR')),
  occurred_at timestamptz not null,
  recorded_at timestamptz not null default now(),
  schema_version text not null default '1.0' check (schema_version = '1.0'),
  unique (signal_id, sequence)
);

create function public.warp_apply_signal_event() returns trigger
language plpgsql set search_path = '' as $$
declare
  current_state text;
  current_version integer;
begin
  select s.state, s.state_version into current_state, current_version
    from public.signals s where s.signal_id = new.signal_id for update;
  if not found then
    raise exception 'unknown signal %', new.signal_id using errcode = 'foreign_key_violation';
  end if;
  if new.from_state <> current_state then
    raise exception 'stale transition: signal is %, event says %', current_state, new.from_state
      using errcode = 'serialization_failure';
  end if;
  if new.sequence <> current_version + 1 then
    raise exception 'sequence must be % (got %)', current_version + 1, new.sequence
      using errcode = 'serialization_failure';
  end if;
  if not public.warp_signal_transition_allowed(new.from_state, new.to_state) then
    raise exception 'transition % -> % is not allowed', new.from_state, new.to_state
      using errcode = 'check_violation';
  end if;
  perform set_config('warp.lifecycle_write', 'on', true);
  update public.signals
     set state = new.to_state,
         state_version = new.sequence,
         published_at = case when new.to_state = 'PUBLISHED' then new.occurred_at else published_at end
   where signal_id = new.signal_id;
  perform set_config('warp.lifecycle_write', '', true);
  return new;
end;
$$;
create trigger signal_events_apply before insert on public.signal_events
  for each row execute function public.warp_apply_signal_event();
create trigger signal_events_append_only before update or delete on public.signal_events
  for each row execute function public.warp_reject_mutation();

-- ---------------------------------------------------------------- agent runs (§5; internal traces)
create table public.agent_runs (
  run_id uuid primary key,
  candidate_event_id uuid references public.candidate_events (event_id),
  signal_id uuid references public.signals (signal_id),
  agent text not null check (agent in ('COMMANDER', 'VANTAGE', 'ATLAS', 'ORACLE', 'QUANT', 'SENTINEL', 'AEGIS')),
  status text not null check (status in ('COMPLETED', 'FAILED', 'TIMED_OUT', 'SKIPPED')),
  recommendation text not null check (recommendation in ('LONG', 'SHORT', 'WAIT', 'NO_TRADE')),
  confidence_score smallint not null check (confidence_score between 0 and 100),
  provider text not null check (provider in ('NVIDIA', 'OPENROUTER', 'NONE')),
  model text,
  fallback_used boolean not null default false,
  fallback_reason text,
  prompt_version text,
  output_hash text check (output_hash ~ '^[0-9a-f]{64}$'),
  prompt_tokens integer not null default 0 check (prompt_tokens >= 0),
  completion_tokens integer not null default 0 check (completion_tokens >= 0),
  latency_ms integer not null default 0 check (latency_ms >= 0),
  result jsonb not null,
  error text,
  started_at timestamptz,
  finished_at timestamptz,
  created_at timestamptz not null default now(),
  constraint agent_runs_has_subject check (candidate_event_id is not null or signal_id is not null),
  constraint agent_runs_fallback_reason check (not fallback_used or fallback_reason is not null)
);
create index agent_runs_signal_idx on public.agent_runs (signal_id);
create index agent_runs_candidate_idx on public.agent_runs (candidate_event_id);

-- ---------------------------------------------------------------- risk decisions (§7)
create table public.risk_decisions (
  decision_id uuid primary key,
  request_id uuid not null,
  signal_id uuid not null references public.signals (signal_id),
  proposal_id uuid not null,
  policy_version text not null,
  verdict text not null check (verdict in ('APPROVED', 'REJECTED')),
  reason_codes text[] not null default '{}',
  checks jsonb not null,
  risk_reward numeric(10, 2)[] not null check (cardinality(risk_reward) between 1 and 3),
  decided_at timestamptz not null,
  created_at timestamptz not null default now(),
  constraint risk_decisions_verdict_codes check (
    (verdict = 'APPROVED' and cardinality(reason_codes) = 0) or (verdict = 'REJECTED' and cardinality(reason_codes) > 0)
  )
);
create index risk_decisions_signal_idx on public.risk_decisions (signal_id);

-- ---------------------------------------------------------------- outbox (§9 transactional outbox)
create table public.outbox_messages (
  outbox_id uuid primary key,
  idempotency_key text not null unique check (length(idempotency_key) between 8 and 128),
  channel text not null default 'TELEGRAM' check (channel in ('TELEGRAM')),
  signal_id uuid references public.signals (signal_id),
  payload jsonb not null,
  status text not null default 'PENDING' check (status in ('PENDING', 'SENDING', 'SENT', 'FAILED', 'DEAD')),
  attempts integer not null default 0 check (attempts >= 0),
  max_attempts integer not null default 5 check (max_attempts between 1 and 20),
  next_attempt_at timestamptz not null default now(),
  lease_expires_at timestamptz,
  provider_message_id text,
  last_error text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  sent_at timestamptz,
  constraint outbox_sent_has_time check (status <> 'SENT' or sent_at is not null),
  constraint outbox_attempts_bounded check (attempts <= max_attempts)
);
create index outbox_due_idx on public.outbox_messages (next_attempt_at) where status in ('PENDING', 'FAILED');
create trigger outbox_touch before update on public.outbox_messages
  for each row execute function public.warp_touch_updated_at();

-- ---------------------------------------------------------------- audit log (§12, append-only)
create table public.audit_log (
  id bigint generated always as identity primary key,
  actor text not null check (length(actor) between 1 and 128),
  action text not null check (length(action) between 1 and 128),
  target text,
  details jsonb not null default '{}'::jsonb,
  occurred_at timestamptz not null default now()
);
create index audit_log_time_idx on public.audit_log (occurred_at desc);
create trigger audit_log_append_only before update or delete on public.audit_log
  for each row execute function public.warp_reject_mutation();

-- ---------------------------------------------------------------- heartbeats (§11 monitor)
create table public.heartbeats (
  process_group text not null check (process_group in
    ('web', 'scanner', 'orchestrator', 'ai-worker', 'signal-worker', 'telegram', 'scheduler', 'monitor')),
  instance_id text not null check (length(instance_id) between 1 and 128),
  started_at timestamptz not null default now(),
  last_seen_at timestamptz not null default now(),
  details jsonb not null default '{}'::jsonb,
  primary key (process_group, instance_id)
);

-- ---------------------------------------------------------------- system controls (kill switch, §7/§12)
create table public.system_controls (
  key text primary key check (key in ('PUBLICATION_KILL_SWITCH')),
  enabled boolean not null default false,
  reason text,
  updated_by text not null default 'system',
  updated_at timestamptz not null default now()
);
insert into public.system_controls (key, enabled, reason) values ('PUBLICATION_KILL_SWITCH', false, 'initial');
create trigger system_controls_touch before update on public.system_controls
  for each row execute function public.warp_touch_updated_at();

-- ---------------------------------------------------------------- RLS + grants (§12)
alter table public.warp_schema_migrations enable row level security;
alter table public.candidate_events enable row level security;
alter table public.signals enable row level security;
alter table public.signal_events enable row level security;
alter table public.agent_runs enable row level security;
alter table public.risk_decisions enable row level security;
alter table public.outbox_messages enable row level security;
alter table public.audit_log enable row level security;
alter table public.heartbeats enable row level security;
alter table public.system_controls enable row level security;

revoke all on table
  public.warp_schema_migrations, public.candidate_events, public.signals, public.signal_events, public.agent_runs,
  public.risk_decisions, public.outbox_messages, public.audit_log, public.heartbeats, public.system_controls
  from anon, authenticated;

-- Dashboard-facing tables: read-only for desk viewers. Internal tables (agent_runs, audit_log,
-- warp_schema_migrations) get no policy at all, so only the backend owner role can read them (§12).
grant select on table
  public.candidate_events, public.signals, public.signal_events, public.risk_decisions, public.outbox_messages,
  public.heartbeats, public.system_controls
  to authenticated;

create policy desk_viewer_read on public.candidate_events for select to authenticated
  using ((select public.warp_is_desk_viewer()));
create policy desk_viewer_read on public.signals for select to authenticated
  using ((select public.warp_is_desk_viewer()));
create policy desk_viewer_read on public.signal_events for select to authenticated
  using ((select public.warp_is_desk_viewer()));
create policy desk_viewer_read on public.risk_decisions for select to authenticated
  using ((select public.warp_is_desk_viewer()));
create policy desk_viewer_read on public.outbox_messages for select to authenticated
  using ((select public.warp_is_desk_viewer()));
create policy desk_viewer_read on public.heartbeats for select to authenticated
  using ((select public.warp_is_desk_viewer()));
create policy desk_viewer_read on public.system_controls for select to authenticated
  using ((select public.warp_is_desk_viewer()));

revoke all on function public.warp_is_desk_viewer() from public, anon;
grant execute on function public.warp_is_desk_viewer() to authenticated;
revoke all on function public.warp_signal_transition_allowed(text, text) from public, anon, authenticated;
revoke all on function public.warp_touch_updated_at() from public, anon, authenticated;
revoke all on function public.warp_reject_mutation() from public, anon, authenticated;
revoke all on function public.warp_guard_signal_state() from public, anon, authenticated;
revoke all on function public.warp_apply_signal_event() from public, anon, authenticated;

insert into public.warp_schema_migrations (version, name) values (1, 'core_schema');
