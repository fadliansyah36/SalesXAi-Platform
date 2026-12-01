begin;
alter table public.event_outbox
 add column if not exists replay_of uuid references public.event_outbox(id) on delete set null,
 add column if not exists resolved_at timestamptz,
 add column if not exists resolved_by uuid references auth.users(id) on delete set null,
 add column if not exists resolution_reason text;
alter table public.workflow_runs
 add column if not exists resolved_at timestamptz,
 add column if not exists resolved_by uuid references auth.users(id) on delete set null,
 add column if not exists resolution_reason text;
alter table public.scheduled_job_executions
 add column if not exists resolved_at timestamptz,
 add column if not exists resolved_by uuid references auth.users(id) on delete set null,
 add column if not exists resolution_reason text;
alter table public.dead_letter_action_history
 add column if not exists idempotency_key text;
create unique index if not exists dead_letter_action_idempotency_idx
 on public.dead_letter_action_history(organization_id,idempotency_key) where idempotency_key is not null;
create index if not exists event_outbox_unresolved_dead_letter_idx
 on public.event_outbox(organization_id,dead_lettered_at desc) where dead_lettered_at is not null and resolved_at is null;
create index if not exists workflow_runs_unresolved_dead_letter_idx
 on public.workflow_runs(organization_id,dead_lettered_at desc) where dead_lettered_at is not null and resolved_at is null;
create index if not exists scheduled_executions_unresolved_dead_letter_idx
 on public.scheduled_job_executions(organization_id,started_at desc) where status='dead_lettered' and resolved_at is null;
commit;
