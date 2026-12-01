-- W.A.R.P 0004: M2 market data (ADR-002, ADR-008). Validated candles with provenance plus one latest snapshot per
-- instrument. Prices for entry/SL/TP/R:R come only from these vendor candles, never from the TradingView scanner.

create table public.candles (
  symbol text not null check (symbol ~ '^[A-Z0-9][A-Z0-9._-]{1,23}$'),
  timeframe text not null check (timeframe in ('M1', 'M5', 'M15', 'M30', 'H1', 'H4', 'D1')),
  open_time timestamptz not null,
  open numeric(30, 10) not null check (open > 0),
  high numeric(30, 10) not null check (high > 0),
  low numeric(30, 10) not null check (low > 0),
  close numeric(30, 10) not null check (close > 0),
  volume numeric(30, 10) check (volume >= 0),
  source text not null check (source in ('DERIV', 'BINANCE')),
  fetched_at timestamptz not null default now(),
  primary key (symbol, timeframe, open_time),
  constraint candles_ohlc_consistent check (low <= least(open, close) and high >= greatest(open, close))
);

create table public.market_snapshots (
  symbol text primary key check (symbol ~ '^[A-Z0-9][A-Z0-9._-]{1,23}$'),
  market text not null check (market in ('METAL', 'CRYPTO', 'FOREX', 'CRYPTO_SPOT')),
  source text not null check (source in ('DERIV', 'BINANCE')),
  last_price numeric(30, 10) not null check (last_price > 0),
  bid numeric(30, 10) check (bid > 0),
  ask numeric(30, 10) check (ask > 0),
  spread numeric(30, 10) check (spread >= 0),
  atr numeric(30, 10) check (atr > 0),
  last_candle_at timestamptz not null,
  as_of timestamptz not null,
  session_open boolean not null default true,
  screen jsonb not null default '{}'::jsonb,
  updated_at timestamptz not null default now()
);
create trigger market_snapshots_touch before update on public.market_snapshots
  for each row execute function public.warp_touch_updated_at();

alter table public.candles enable row level security;
alter table public.market_snapshots enable row level security;
revoke all on table public.candles, public.market_snapshots from anon, authenticated;
grant select on table public.candles, public.market_snapshots to authenticated;
create policy desk_viewer_read on public.candles for select to authenticated
  using ((select public.warp_is_desk_viewer()));
create policy desk_viewer_read on public.market_snapshots for select to authenticated
  using ((select public.warp_is_desk_viewer()));

-- New periodic job type for the 1-minute market refresh.
alter table public.jobs drop constraint jobs_job_type_check;
alter table public.jobs add constraint jobs_job_type_check check (job_type in (
  'SCREEN_UNIVERSE', 'REFRESH_MARKET', 'ANALYZE_CANDIDATE', 'RUN_AGENT', 'VALIDATE_SIGNAL', 'PUBLISH_SIGNAL',
  'DELIVER_OUTBOX', 'EXPIRE_SIGNALS', 'HEARTBEAT'));

create index agent_runs_provider_time_idx on public.agent_runs (provider, created_at desc);
create index outbox_sent_idx on public.outbox_messages (sent_at desc) where status = 'SENT';

insert into public.warp_schema_migrations (version, name) values (4, 'market_data');
