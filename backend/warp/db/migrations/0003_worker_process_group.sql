-- W.A.R.P 0003: PR-008 Fly process groups. Adds the generic queue `worker` group to heartbeats.
alter table public.heartbeats drop constraint heartbeats_process_group_check;
alter table public.heartbeats add constraint heartbeats_process_group_check check (process_group in
  ('web', 'worker', 'scanner', 'orchestrator', 'ai-worker', 'signal-worker', 'telegram', 'scheduler', 'monitor'));

insert into public.warp_schema_migrations (version, name) values (3, 'worker_process_group');
