begin;
alter table public.workflow_runs
  add column if not exists retry_at timestamptz,
  add column if not exists dead_lettered_at timestamptz,
  add column if not exists lease_owner text,
  add column if not exists lease_expires_at timestamptz;
alter table public.workflow_steps
  add column if not exists max_attempts integer not null default 5 check(max_attempts between 1 and 50),
  add column if not exists retry_at timestamptz,
  add column if not exists idempotency_key text,
  add column if not exists correlation_id text,
  add column if not exists dead_lettered_at timestamptz;
alter table public.scheduled_jobs
  add column if not exists archived_at timestamptz,
  add column if not exists updated_by uuid references auth.users(id) on delete set null,
  add column if not exists manual_run_requested_at timestamptz;
alter table public.scheduled_job_executions
  add column if not exists worker_id text,
  add column if not exists correlation_id text,
  add column if not exists error_details jsonb not null default '{}'::jsonb;
alter table public.approval_records
  add column if not exists delegated_from uuid references auth.users(id) on delete set null,
  add column if not exists revision_count integer not null default 0 check(revision_count>=0);
alter table public.approval_records drop constraint if exists approval_records_status_check;
alter table public.approval_records add constraint approval_records_status_check
  check(status in ('pending','approved','rejected','revision_requested','cancelled','expired'));
alter table public.notification_deliveries
  add column if not exists provider_key text,
  add column if not exists payload jsonb not null default '{}'::jsonb,
  add column if not exists idempotency_key text,
  add column if not exists updated_at timestamptz not null default now();
create unique index if not exists notification_deliveries_org_idempotency_idx
  on public.notification_deliveries(organization_id,idempotency_key) where idempotency_key is not null;
create index if not exists workflow_runs_dead_letter_idx
  on public.workflow_runs(organization_id,dead_lettered_at desc) where status='dead_lettered';
create index if not exists workflow_steps_retry_idx
  on public.workflow_steps(retry_at,run_id) where status in ('pending','failed');
create index if not exists scheduled_jobs_active_due_idx
  on public.scheduled_jobs(coalesce(retry_at,next_run_at),id) where enabled and archived_at is null;
create index if not exists scheduled_executions_org_created_idx
  on public.scheduled_job_executions(organization_id,started_at desc);
create index if not exists approvals_assignee_status_idx
  on public.approval_records(organization_id,assigned_to,status,created_at desc);
create table if not exists public.workflow_action_registry(
 action_key text primary key check(action_key ~ '^[a-z][a-z0-9_.-]{1,119}$'),
 version integer not null default 1 check(version>0),
 description text not null,
 required_permission text not null,
 input_schema jsonb not null check(jsonb_typeof(input_schema)='object'),
 output_schema jsonb not null default '{}'::jsonb check(jsonb_typeof(output_schema)='object'),
 enabled boolean not null default true,
 created_at timestamptz not null default now(),
 updated_at timestamptz not null default now()
);
create table if not exists public.workflow_action_execution_receipts(
 id uuid primary key default gen_random_uuid(),
 organization_id uuid not null references public.organizations(id) on delete cascade,
 workflow_run_id uuid not null references public.workflow_runs(id) on delete cascade,
 workflow_step_id uuid not null references public.workflow_steps(id) on delete cascade,
 action_key text not null references public.workflow_action_registry(action_key) on delete restrict,
 actor_user_id uuid references auth.users(id) on delete set null,
 idempotency_key text not null,
 status text not null check(status in ('running','succeeded','failed')),
 input jsonb not null default '{}'::jsonb,
 output jsonb not null default '{}'::jsonb,
 error_code text,
 error_message text,
 started_at timestamptz not null default now(),
 completed_at timestamptz,
 unique(organization_id,idempotency_key),
 unique(workflow_step_id)
);
create index if not exists workflow_action_receipts_org_idx
 on public.workflow_action_execution_receipts(organization_id,started_at desc);
create table if not exists public.approval_decision_history(
 id uuid primary key default gen_random_uuid(),
 organization_id uuid not null references public.organizations(id) on delete cascade,
 approval_id uuid not null references public.approval_records(id) on delete cascade,
 actor_user_id uuid references auth.users(id) on delete set null,
 action text not null check(action in ('approved','rejected','revision_requested','delegated','resubmitted','cancelled','expired')),
 from_status text,
 to_status text not null,
 reason text,
 delegated_to uuid references auth.users(id) on delete set null,
 correlation_id text,
 metadata jsonb not null default '{}'::jsonb,
 created_at timestamptz not null default now()
);
create index if not exists approval_history_resource_idx
 on public.approval_decision_history(organization_id,approval_id,created_at);
create table if not exists public.dead_letter_action_history(
 id uuid primary key default gen_random_uuid(),
 organization_id uuid not null references public.organizations(id) on delete cascade,
 resource_type text not null check(resource_type in ('event','workflow_run','scheduled_job')),
 resource_id uuid not null,
 actor_user_id uuid references auth.users(id) on delete set null,
 action text not null check(action in ('replayed','resolved','retry_requested')),
 reason text not null check(length(reason) between 3 and 1000),
 correlation_id text,
 metadata jsonb not null default '{}'::jsonb,
 created_at timestamptz not null default now()
);
create index if not exists dead_letter_action_org_idx
 on public.dead_letter_action_history(organization_id,created_at desc);
create table if not exists public.notification_templates(
 id uuid primary key default gen_random_uuid(),
 organization_id uuid references public.organizations(id) on delete cascade,
 template_key text not null check(template_key ~ '^[a-z][a-z0-9_.-]{1,119}$'),
 channel text not null check(channel in ('email','push','in_app')),
 locale text not null default 'id-ID',
 subject_template text,
 body_template text not null,
 enabled boolean not null default true,
 version integer not null default 1 check(version>0),
 created_at timestamptz not null default now(),
 updated_at timestamptz not null default now(),
 unique nulls not distinct(organization_id,template_key,channel,locale,version)
);
create table if not exists public.notification_provider_configs(
 id uuid primary key default gen_random_uuid(),
 provider_key text not null unique,
 channel text not null check(channel in ('email','push','web_push')),
 enabled boolean not null default false,
 configuration jsonb not null default '{}'::jsonb,
 secret_env_names jsonb not null default '[]'::jsonb check(jsonb_typeof(secret_env_names)='array'),
 updated_at timestamptz not null default now()
);
create table if not exists public.web_push_subscriptions(
 id uuid primary key default gen_random_uuid(),
 organization_id uuid not null references public.organizations(id) on delete cascade,
 user_id uuid not null references auth.users(id) on delete cascade,
 endpoint text not null,
 endpoint_hash text not null,
 p256dh text not null,
 auth_secret text not null,
 expiration_time timestamptz,
 user_agent text,
 created_at timestamptz not null default now(),
 updated_at timestamptz not null default now(),
 disabled_at timestamptz,
 unique(organization_id,user_id,endpoint_hash)
);
create index if not exists web_push_subscriptions_active_idx
 on public.web_push_subscriptions(organization_id,user_id) where disabled_at is null;
insert into public.workflow_action_registry(action_key,version,description,required_permission,input_schema,output_schema)
values
 ('notification.create',1,'Create an in-app/email/push notification for an active tenant member.','notification:manage',
  '{"type":"object","required":["recipient_user_id","title"],"properties":{"recipient_user_id":{"type":"string","format":"uuid"},"category":{"type":"string","maxLength":80},"title":{"type":"string","minLength":1,"maxLength":180},"body":{"type":"string","maxLength":4000},"action_url":{"type":"string","maxLength":2048},"metadata":{"type":"object"}},"additionalProperties":false}',
  '{"type":"object","required":["notification_id"],"properties":{"notification_id":{"type":"string","format":"uuid"}}}'),
 ('smartorder.order.submit',1,'Submit an existing order using SmartOrder application rules.','commerce:order:create',
  '{"type":"object","required":["order_id"],"properties":{"order_id":{"type":"string","format":"uuid"}},"additionalProperties":false}','{"type":"object"}'),
 ('smartorder.order.cancel',1,'Cancel an existing order using SmartOrder application rules.','commerce:order:cancel',
  '{"type":"object","required":["order_id","reason"],"properties":{"order_id":{"type":"string","format":"uuid"},"reason":{"type":"string","minLength":3,"maxLength":1000}},"additionalProperties":false}','{"type":"object"}'),
 ('smartorder.order.decision',1,'Approve, reject or request revision for an order using SmartOrder policy.','commerce:order:approve',
  '{"type":"object","required":["order_id","decision"],"properties":{"order_id":{"type":"string","format":"uuid"},"decision":{"enum":["approved","rejected","revision_requested"]},"reason":{"type":"string","maxLength":1000}},"additionalProperties":false}','{"type":"object"}'),
 ('smartreward.redemption.cancel',1,'Cancel a reward redemption using SmartReward ledger compensation rules.','smartreward:redemption:create',
  '{"type":"object","required":["redemption_id"],"properties":{"redemption_id":{"type":"string","format":"uuid"}},"additionalProperties":false}','{"type":"object"}'),
 ('smartreward.redemption.decide',1,'Approve or reject a reward redemption using SmartReward application rules.','smartreward:redemption:approve',
  '{"type":"object","required":["redemption_id","decision"],"properties":{"redemption_id":{"type":"string","format":"uuid"},"decision":{"enum":["approved","rejected"]},"reason":{"type":"string","maxLength":1000}},"additionalProperties":false}','{"type":"object"}'),
 ('smartreward.approval.decide',1,'Approve or reject a SmartReward approval request.','smartreward:approval:decide',
  '{"type":"object","required":["approval_id","decision","reason"],"properties":{"approval_id":{"type":"string","format":"uuid"},"decision":{"enum":["approved","rejected"]},"reason":{"type":"string","minLength":3,"maxLength":1000}},"additionalProperties":false}','{"type":"object"}')
on conflict(action_key) do update set version=excluded.version,description=excluded.description,
 required_permission=excluded.required_permission,input_schema=excluded.input_schema,
 output_schema=excluded.output_schema,enabled=true,updated_at=now();
insert into public.permissions(key,resource,action,description)
values
 ('workflow:dead_letter:read','workflow_dead_letter','read','Inspect tenant-scoped workflow and event dead letters'),
 ('workflow:dead_letter:replay','workflow_dead_letter','replay','Replay a tenant-scoped dead-letter event or workflow'),
 ('workflow:dead_letter:resolve','workflow_dead_letter','resolve','Resolve a tenant-scoped dead-letter event or workflow')
on conflict(key) do update set description=excluded.description;
insert into public.role_permissions(role_id,permission_key,created_at)
select r.id,p.key,now() from public.roles r cross join public.permissions p
where r.key in ('tenant_owner','company_admin')
 and p.key in ('workflow:dead_letter:read','workflow:dead_letter:replay','workflow:dead_letter:resolve')
on conflict(role_id,permission_key) do nothing;
do $$
declare t text; prefix text;
begin
 foreach t in array array[
  'smartteam_shifts','smartteam_attendance_events','smartteam_activities','smartteam_targets','smartteam_visit_events',
  'products','product_prices','promotions','stock_movements','stock_transfers','fulfillments','order_status_history',
  'order_partner_decisions','order_returns','shipping_provider_events','reward_points_ledger','reward_redemption_history',
  'reward_approval_history','reward_audit_events','promotion_redemptions','approval_records'
 ] loop
  prefix:=case
   when t like 'smartteam_%' then 'smartteam.'||replace(t,'smartteam_','')
   when t in ('products','product_prices','promotions','stock_movements','stock_transfers','fulfillments','order_status_history','order_partner_decisions','order_returns','shipping_provider_events','promotion_redemptions') then 'commerce.'||replace(t,'_','.')
   when t like 'reward_%' then 'smartreward.'||replace(t,'reward_','')
   else 'workflow.approval' end;
  execute format('drop trigger if exists p09_domain_event_outbox on public.%I',t);
  execute format('create trigger p09_domain_event_outbox after insert or update on public.%I for each row execute function private.write_phase09_domain_event(%L)',t,prefix);
 end loop;
end $$;
alter table public.workflow_action_registry enable row level security;
alter table public.workflow_action_execution_receipts enable row level security;
alter table public.approval_decision_history enable row level security;
alter table public.dead_letter_action_history enable row level security;
alter table public.notification_templates enable row level security;
alter table public.notification_provider_configs enable row level security;
alter table public.web_push_subscriptions enable row level security;
do $$
declare t text;
begin
 foreach t in array array['workflow_action_registry','workflow_action_execution_receipts','approval_decision_history','dead_letter_action_history','notification_templates','notification_provider_configs','web_push_subscriptions'] loop
  execute format('drop policy if exists %I on public.%I',t||'_deny_client',t);
  execute format('create policy %I on public.%I for all to authenticated using (false) with check (false)',t||'_deny_client',t);
  execute format('revoke all on public.%I from anon,authenticated',t);
  execute format('grant all on public.%I to service_role',t);
 end loop;
end $$;
commit;
