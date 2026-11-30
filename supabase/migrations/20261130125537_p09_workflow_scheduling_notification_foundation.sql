begin;
create table if not exists public.event_outbox (
 id uuid primary key default gen_random_uuid(), organization_id uuid references public.organizations(id) on delete cascade,
 event_type text not null check(event_type ~ '^[a-z][a-z0-9_.-]{1,119}$'),
 schema_version integer not null default 1 check(schema_version>0),
 aggregate_type text not null check(length(aggregate_type) between 1 and 80), aggregate_id uuid,
 actor_user_id uuid references auth.users(id) on delete set null, correlation_id text, idempotency_key text,
 payload jsonb not null default '{}'::jsonb check(jsonb_typeof(payload)='object'),
 occurred_at timestamptz not null default now(), available_at timestamptz not null default now(),
 published_at timestamptz, attempts integer not null default 0 check(attempts>=0),
 max_attempts integer not null default 12 check(max_attempts between 1 and 100),
 lease_owner text,lease_expires_at timestamptz,dead_lettered_at timestamptz,last_error_code text,last_error_message text,
 created_at timestamptz not null default now(),unique(organization_id,idempotency_key)
);
create index if not exists event_outbox_dispatch_idx on public.event_outbox(available_at,occurred_at,id) where published_at is null and dead_lettered_at is null;
create index if not exists event_outbox_org_idx on public.event_outbox(organization_id,occurred_at desc);
create table if not exists public.event_inbox (
 consumer_key text not null check(length(consumer_key) between 2 and 120),
 event_id uuid not null references public.event_outbox(id) on delete cascade,
 received_at timestamptz not null default now(),processed_at timestamptz,
 outcome text check(outcome in ('processed','ignored','failed')),error_code text,
 primary key(consumer_key,event_id)
);
create table if not exists public.workflow_definitions (
 id uuid primary key default gen_random_uuid(),organization_id uuid not null references public.organizations(id) on delete cascade,
 workflow_key text not null check(workflow_key ~ '^[a-z0-9][a-z0-9._-]{1,99}$'),version integer not null check(version>0),
 name text not null check(length(name) between 1 and 160),description text,
 trigger_type text not null check(trigger_type in ('manual','event','schedule')),
 trigger_config jsonb not null default '{}'::jsonb check(jsonb_typeof(trigger_config)='object'),
 definition jsonb not null check(jsonb_typeof(definition)='object'),
 status text not null default 'draft' check(status in ('draft','active','paused','archived')),
 created_by uuid references auth.users(id) on delete set null,updated_by uuid references auth.users(id) on delete set null,
 created_at timestamptz not null default now(),updated_at timestamptz not null default now(),
 unique(organization_id,workflow_key,version)
);
create index if not exists workflow_definitions_org_status_idx on public.workflow_definitions(organization_id,status,workflow_key);
create table if not exists public.workflow_runs (
 id uuid primary key default gen_random_uuid(),organization_id uuid not null references public.organizations(id) on delete cascade,
 definition_id uuid not null references public.workflow_definitions(id) on delete restrict,definition_version integer not null,
 trigger_event_id uuid references public.event_outbox(id) on delete set null,actor_user_id uuid references auth.users(id) on delete set null,
 idempotency_key text not null check(length(idempotency_key) between 8 and 160),
 status text not null default 'queued' check(status in ('queued','running','waiting_approval','retrying','completed','failed','cancelled','dead_lettered')),
 input jsonb not null default '{}'::jsonb check(jsonb_typeof(input)='object'),output jsonb not null default '{}'::jsonb check(jsonb_typeof(output)='object'),
 current_step_key text,attempt_count integer not null default 0 check(attempt_count>=0),max_attempts integer not null default 8 check(max_attempts between 1 and 50),
 available_at timestamptz not null default now(),started_at timestamptz,completed_at timestamptz,cancelled_at timestamptz,
 last_error_code text,last_error_message text,correlation_id text,created_at timestamptz not null default now(),
 updated_at timestamptz not null default now(),unique(organization_id,idempotency_key)
);
create index if not exists workflow_runs_dispatch_idx on public.workflow_runs(available_at,created_at,id) where status in ('queued','retrying');
create index if not exists workflow_runs_org_status_idx on public.workflow_runs(organization_id,status,created_at desc);
create table if not exists public.workflow_steps (
 id uuid primary key default gen_random_uuid(),run_id uuid not null references public.workflow_runs(id) on delete cascade,
 organization_id uuid not null references public.organizations(id) on delete cascade,
 step_key text not null check(length(step_key) between 1 and 100),step_order integer not null check(step_order>=0),
 step_type text not null check(step_type in ('action','condition','approval','delay','event')),
 status text not null default 'pending' check(status in ('pending','running','waiting_approval','completed','failed','skipped','cancelled')),
 input jsonb not null default '{}'::jsonb,output jsonb not null default '{}'::jsonb,
 attempt_count integer not null default 0 check(attempt_count>=0),started_at timestamptz,completed_at timestamptz,
 last_error_code text,last_error_message text,created_at timestamptz not null default now(),updated_at timestamptz not null default now(),
 unique(run_id,step_key),unique(run_id,step_order)
);
create index if not exists workflow_steps_org_status_idx on public.workflow_steps(organization_id,run_id,status);
create table if not exists public.scheduled_jobs (
 id uuid primary key default gen_random_uuid(),organization_id uuid not null references public.organizations(id) on delete cascade,
 job_key text not null check(job_key ~ '^[a-z0-9][a-z0-9._-]{1,119}$'),
 job_type text not null check(job_type ~ '^[a-z][a-z0-9_.-]{1,119}$'),
 schedule_kind text not null check(schedule_kind in ('once','interval','daily','weekly','monthly')),
 timezone text not null default 'UTC',local_time time,interval_seconds integer check(interval_seconds between 30 and 2592000),
 day_of_week smallint check(day_of_week between 0 and 6),day_of_month smallint check(day_of_month between 1 and 31),
 next_run_at timestamptz not null,retry_at timestamptz,enabled boolean not null default true,
 parameters jsonb not null default '{}'::jsonb check(jsonb_typeof(parameters)='object'),
 attempt_count integer not null default 0 check(attempt_count>=0),max_attempts integer not null default 8 check(max_attempts between 1 and 50),
 lease_owner text,lease_expires_at timestamptz,last_run_at timestamptz,
 last_status text check(last_status in ('completed','failed','cancelled')),last_error_code text,last_error_message text,
 created_by uuid references auth.users(id) on delete set null,created_at timestamptz not null default now(),updated_at timestamptz not null default now(),
 unique(organization_id,job_key),check(schedule_kind<>'interval' or interval_seconds is not null),
 check(schedule_kind not in ('daily','weekly','monthly') or local_time is not null),
 check(schedule_kind<>'weekly' or day_of_week is not null),check(schedule_kind<>'monthly' or day_of_month is not null)
);
create index if not exists scheduled_jobs_due_idx on public.scheduled_jobs(coalesce(retry_at,next_run_at),id) where enabled;
create index if not exists scheduled_jobs_org_idx on public.scheduled_jobs(organization_id,enabled,next_run_at);
create table if not exists public.scheduled_job_executions (
 id uuid primary key default gen_random_uuid(),organization_id uuid not null references public.organizations(id) on delete cascade,
 scheduled_job_id uuid not null references public.scheduled_jobs(id) on delete cascade,idempotency_key text not null,
 status text not null check(status in ('running','completed','failed','cancelled','dead_lettered')),
 attempt_count integer not null default 1,started_at timestamptz not null default now(),completed_at timestamptz,
 result jsonb not null default '{}'::jsonb,error_code text,error_message text,unique(organization_id,idempotency_key)
);
create index if not exists scheduled_job_executions_org_idx on public.scheduled_job_executions(organization_id,scheduled_job_id,started_at desc);
create table if not exists public.approval_records (
 id uuid primary key default gen_random_uuid(),organization_id uuid not null references public.organizations(id) on delete cascade,
 resource_type text not null check(length(resource_type) between 1 and 80),resource_id uuid not null,
 workflow_run_id uuid references public.workflow_runs(id) on delete set null,
 requested_by uuid not null references auth.users(id) on delete restrict,assigned_to uuid references auth.users(id) on delete set null,
 status text not null default 'pending' check(status in ('pending','approved','rejected','cancelled','expired')),
 request_payload jsonb not null default '{}'::jsonb,decision_payload jsonb,decided_by uuid references auth.users(id) on delete set null,
 decided_at timestamptz,expires_at timestamptz,created_at timestamptz not null default now(),updated_at timestamptz not null default now()
);
create index if not exists approval_records_assignee_idx on public.approval_records(organization_id,assigned_to,status,created_at desc);
create index if not exists approval_records_resource_idx on public.approval_records(organization_id,resource_type,resource_id);
create table if not exists public.notification_preferences (
 id uuid primary key default gen_random_uuid(),organization_id uuid not null references public.organizations(id) on delete cascade,
 user_id uuid not null references auth.users(id) on delete cascade,event_category text not null check(length(event_category) between 1 and 80),
 in_app_enabled boolean not null default true,email_enabled boolean not null default false,push_enabled boolean not null default false,
 quiet_hours jsonb not null default '{}'::jsonb check(jsonb_typeof(quiet_hours)='object'),updated_at timestamptz not null default now(),
 unique(organization_id,user_id,event_category)
);
create index if not exists notification_preferences_user_idx on public.notification_preferences(user_id,organization_id);
create table if not exists public.notifications (
 id uuid primary key default gen_random_uuid(),organization_id uuid not null references public.organizations(id) on delete cascade,
 recipient_user_id uuid not null references auth.users(id) on delete cascade,event_id uuid references public.event_outbox(id) on delete set null,
 category text not null check(length(category) between 1 and 80),title text not null check(length(title) between 1 and 180),
 body text not null default '' check(length(body)<=2000),action_url text,metadata jsonb not null default '{}'::jsonb check(jsonb_typeof(metadata)='object'),
 read_at timestamptz,archived_at timestamptz,created_at timestamptz not null default now()
);
create index if not exists notifications_inbox_idx on public.notifications(recipient_user_id,created_at desc) where archived_at is null;
create index if not exists notifications_org_idx on public.notifications(organization_id,created_at desc);
create table if not exists public.notification_deliveries (
 id uuid primary key default gen_random_uuid(),organization_id uuid not null references public.organizations(id) on delete cascade,
 notification_id uuid not null references public.notifications(id) on delete cascade,
 channel text not null check(channel in ('in_app','email','push')),
 status text not null default 'queued' check(status in ('queued','sending','sent','failed','dead_lettered','skipped')),
 attempt_count integer not null default 0,max_attempts integer not null default 8,next_attempt_at timestamptz not null default now(),
 lease_owner text,lease_expires_at timestamptz,provider_message_id text,last_error_code text,last_error_message text,
 sent_at timestamptz,created_at timestamptz not null default now(),unique(notification_id,channel)
);
create index if not exists notification_deliveries_due_idx on public.notification_deliveries(next_attempt_at,created_at,id) where status in ('queued','failed');
create index if not exists notification_deliveries_org_idx on public.notification_deliveries(organization_id,status,created_at desc);

do $$ declare t text; begin
 foreach t in array array['event_outbox','event_inbox','workflow_definitions','workflow_runs','workflow_steps','scheduled_jobs','scheduled_job_executions','approval_records','notification_preferences','notifications','notification_deliveries']
 loop execute format('alter table public.%I enable row level security',t);
 execute format('revoke all on public.%I from anon,authenticated',t); execute format('grant all on public.%I to service_role',t); end loop;
end $$;
grant select,update on public.notifications to authenticated;
grant select,insert,update on public.notification_preferences to authenticated;
grant select on public.workflow_definitions,public.workflow_runs,public.workflow_steps,public.scheduled_jobs,public.approval_records,public.scheduled_job_executions to authenticated;
create policy notifications_recipient_select on public.notifications for select to authenticated using
(recipient_user_id=auth.uid() and exists(select 1 from public.organization_memberships m where m.organization_id=notifications.organization_id and m.user_id=auth.uid() and m.status='active'));
create policy notifications_recipient_update on public.notifications for update to authenticated using
(recipient_user_id=auth.uid() and archived_at is null and exists(select 1 from public.organization_memberships m where m.organization_id=notifications.organization_id and m.user_id=auth.uid() and m.status='active'))
with check(recipient_user_id=auth.uid() and exists(select 1 from public.organization_memberships m where m.organization_id=notifications.organization_id and m.user_id=auth.uid() and m.status='active'));
create policy notification_preferences_owner_select on public.notification_preferences for select to authenticated using
(user_id=auth.uid() and exists(select 1 from public.organization_memberships m where m.organization_id=notification_preferences.organization_id and m.user_id=auth.uid() and m.status='active'));
create policy notification_preferences_owner_insert on public.notification_preferences for insert to authenticated with check
(user_id=auth.uid() and exists(select 1 from public.organization_memberships m where m.organization_id=notification_preferences.organization_id and m.user_id=auth.uid() and m.status='active'));
create policy notification_preferences_owner_update on public.notification_preferences for update to authenticated using
(user_id=auth.uid() and exists(select 1 from public.organization_memberships m where m.organization_id=notification_preferences.organization_id and m.user_id=auth.uid() and m.status='active'))
with check(user_id=auth.uid() and exists(select 1 from public.organization_memberships m where m.organization_id=notification_preferences.organization_id and m.user_id=auth.uid() and m.status='active'));
create policy workflow_definitions_member_select on public.workflow_definitions for select to authenticated using
(exists(select 1 from public.organization_memberships m where m.organization_id=workflow_definitions.organization_id and m.user_id=auth.uid() and m.status='active'));
create policy workflow_runs_member_select on public.workflow_runs for select to authenticated using
(exists(select 1 from public.organization_memberships m where m.organization_id=workflow_runs.organization_id and m.user_id=auth.uid() and m.status='active'));
create policy workflow_steps_member_select on public.workflow_steps for select to authenticated using
(exists(select 1 from public.organization_memberships m where m.organization_id=workflow_steps.organization_id and m.user_id=auth.uid() and m.status='active'));
create policy scheduled_jobs_member_select on public.scheduled_jobs for select to authenticated using
(exists(select 1 from public.organization_memberships m where m.organization_id=scheduled_jobs.organization_id and m.user_id=auth.uid() and m.status='active'));
create policy scheduled_job_executions_member_select on public.scheduled_job_executions for select to authenticated using
(exists(select 1 from public.organization_memberships m where m.organization_id=scheduled_job_executions.organization_id and m.user_id=auth.uid() and m.status='active'));
create policy approval_records_participant_select on public.approval_records for select to authenticated using
((requested_by=auth.uid() or assigned_to=auth.uid() or decided_by=auth.uid()) and exists(select 1 from public.organization_memberships m where m.organization_id=approval_records.organization_id and m.user_id=auth.uid() and m.status='active'));
insert into public.permissions(key,resource,action,description) values
 ('workflow:read','workflow','read','Read tenant workflow definitions and run status'),
 ('workflow:manage','workflow','manage','Create, update and activate tenant workflows'),
 ('workflow:run','workflow','run','Trigger an authorized workflow'),
 ('schedule:read','scheduled_job','read','Read tenant scheduled jobs'),
 ('schedule:manage','scheduled_job','manage','Manage tenant scheduled jobs'),
 ('approval:read','approval','read','Read approval requests assigned to or created by the actor'),
 ('approval:decide','approval','decide','Approve or reject assigned approval requests'),
 ('notification:read:self','notification','read','Read own in-app notification inbox'),
 ('notification:manage:self','notification_preference','manage','Manage own notification preferences')
on conflict(key) do update set description=excluded.description;
insert into public.role_permissions(role_id,permission_key)
select r.id,p.key from public.roles r cross join public.permissions p
where (r.key in ('tenant_owner','company_admin') and p.key in ('workflow:read','workflow:manage','workflow:run','schedule:read','schedule:manage','approval:read','approval:decide'))
or (r.key='supervisor' and p.key in ('workflow:read','workflow:run','schedule:read','approval:read','approval:decide'))
or (r.key in ('sales_rep','distributor_user','principal_user','customer_user') and p.key in ('workflow:read','workflow:run','approval:read'))
on conflict do nothing;
commit;