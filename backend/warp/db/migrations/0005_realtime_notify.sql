-- 0005 realtime: statement-level NOTIFY on desk tables so the api can push changes to the dashboard (SSE).
-- Payload is only the table name and operation: no row data, ids or secrets leave the database this way.

create or replace function public.warp_notify_desk() returns trigger
language plpgsql security invoker set search_path = '' as $$
begin
  perform pg_notify('warp_desk', json_build_object('t', tg_table_name, 'op', tg_op)::text);
  return null;
end;
$$;

do $$
declare t text;
begin
  foreach t in array array['candidate_events', 'signals', 'signal_events', 'agent_runs', 'risk_decisions',
                           'outbox_messages', 'market_snapshots', 'system_controls', 'heartbeats', 'audit_log']
  loop
    execute format(
      'create trigger %I after insert or update or delete on public.%I for each statement '
      'execute function public.warp_notify_desk()', t || '_notify_desk', t);
  end loop;
end;
$$;

revoke all on function public.warp_notify_desk() from public, anon, authenticated;

insert into public.warp_schema_migrations (version, name) values (5, 'realtime_notify');
