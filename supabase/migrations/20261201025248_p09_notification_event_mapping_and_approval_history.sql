begin;
alter table public.approval_decision_history drop constraint if exists approval_decision_history_action_check;
alter table public.approval_decision_history add constraint approval_decision_history_action_check
 check(action in ('requested','approved','rejected','revision_requested','delegated','resubmitted','cancelled','expired'));
alter table public.approval_decision_history add column if not exists idempotency_key text;
create unique index if not exists approval_decision_history_idempotency_idx
 on public.approval_decision_history(organization_id,idempotency_key) where idempotency_key is not null;
create table if not exists public.notification_event_mappings(
 id uuid primary key default gen_random_uuid(),
 organization_id uuid references public.organizations(id) on delete cascade,
 event_type text not null check(event_type ~ '^[a-z][a-z0-9_.-]{1,119}$'),
 category text not null check(length(category) between 1 and 80),
 template_key text,
 recipient_selector text not null check(recipient_selector in ('recipient_user_id','actor_user_id','requested_by','assigned_to')),
 enabled boolean not null default true,
 created_at timestamptz not null default now(),
 unique nulls not distinct(organization_id,event_type,recipient_selector)
);
create index if not exists notification_event_mapping_lookup_idx
 on public.notification_event_mappings(event_type,organization_id) where enabled;
insert into public.notification_event_mappings(organization_id,event_type,category,recipient_selector)
values
 (null,'workflow.approval.created','approval','actor_user_id'),
 (null,'smartreward.approval_requests.created','smartreward','actor_user_id'),
 (null,'smartreward.redemption_history.created','smartreward','actor_user_id'),
 (null,'commerce.order_status_history.created','commerce','actor_user_id'),
 (null,'smartteam.attendance_events.created','smartteam','actor_user_id')
on conflict do nothing;
alter table public.notification_event_mappings enable row level security;
revoke all on public.notification_event_mappings from anon,authenticated;
grant all on public.notification_event_mappings to service_role;
create policy notification_event_mappings_deny_client on public.notification_event_mappings
 for all to authenticated using(false) with check(false);
commit;
