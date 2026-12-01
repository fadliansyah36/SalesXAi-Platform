begin;

-- Foreign-key access paths for durable workflow, approval, outbox and push records.
create index if not exists approval_history_approval_fk_idx on public.approval_decision_history(approval_id);
create index if not exists approval_history_actor_fk_idx on public.approval_decision_history(actor_user_id);
create index if not exists approval_history_delegate_fk_idx on public.approval_decision_history(delegated_to);
create index if not exists approval_records_assigned_to_fk_idx on public.approval_records(assigned_to);
create index if not exists approval_records_decided_by_fk_idx on public.approval_records(decided_by);
create index if not exists approval_records_delegated_from_fk_idx on public.approval_records(delegated_from);
create index if not exists approval_records_requested_by_fk_idx on public.approval_records(requested_by);
create index if not exists approval_records_workflow_run_fk_idx on public.approval_records(workflow_run_id);
create index if not exists dead_letter_action_actor_fk_idx on public.dead_letter_action_history(actor_user_id);
create index if not exists event_inbox_event_fk_idx on public.event_inbox(event_id);
create index if not exists event_outbox_actor_fk_idx on public.event_outbox(actor_user_id);
create index if not exists event_outbox_replay_fk_idx on public.event_outbox(replay_of);
create index if not exists event_outbox_resolved_by_fk_idx on public.event_outbox(resolved_by);
create index if not exists scheduled_executions_job_fk_idx on public.scheduled_job_executions(scheduled_job_id);
create index if not exists scheduled_executions_resolved_by_fk_idx on public.scheduled_job_executions(resolved_by);
create index if not exists scheduled_jobs_created_by_fk_idx on public.scheduled_jobs(created_by);
create index if not exists scheduled_jobs_updated_by_fk_idx on public.scheduled_jobs(updated_by);
create index if not exists web_push_subscriptions_user_fk_idx on public.web_push_subscriptions(user_id);
create index if not exists workflow_action_receipts_run_fk_idx on public.workflow_action_execution_receipts(workflow_run_id);
create index if not exists workflow_action_receipts_actor_fk_idx on public.workflow_action_execution_receipts(actor_user_id);
create index if not exists workflow_definitions_created_by_fk_idx on public.workflow_definitions(created_by);
create index if not exists workflow_definitions_updated_by_fk_idx on public.workflow_definitions(updated_by);
create index if not exists workflow_runs_actor_fk_idx on public.workflow_runs(actor_user_id);
create index if not exists workflow_runs_definition_fk_idx on public.workflow_runs(definition_id);
create index if not exists workflow_runs_resolved_by_fk_idx on public.workflow_runs(resolved_by);
create index if not exists workflow_runs_trigger_event_fk_idx on public.workflow_runs(trigger_event_id);

-- The two assignee indexes were byte-for-byte equivalent; retain the canonical name.
drop index if exists public.approvals_assignee_status_idx;

-- Keep user identity lookups initplan-safe in client-visible tenant policies.
drop policy if exists notifications_recipient_select on public.notifications;
create policy notifications_recipient_select on public.notifications
for select to authenticated using (
  recipient_user_id=(select auth.uid())
  and exists(select 1 from public.organization_memberships m
    where m.organization_id=notifications.organization_id
      and m.user_id=(select auth.uid()) and m.status='active')
);

drop policy if exists notifications_recipient_update on public.notifications;
create policy notifications_recipient_update on public.notifications
for update to authenticated using (
  recipient_user_id=(select auth.uid()) and archived_at is null
  and exists(select 1 from public.organization_memberships m
    where m.organization_id=notifications.organization_id
      and m.user_id=(select auth.uid()) and m.status='active')
) with check (
  recipient_user_id=(select auth.uid())
  and exists(select 1 from public.organization_memberships m
    where m.organization_id=notifications.organization_id
      and m.user_id=(select auth.uid()) and m.status='active')
);

drop policy if exists notification_preferences_owner_select on public.notification_preferences;
create policy notification_preferences_owner_select on public.notification_preferences
for select to authenticated using (
  user_id=(select auth.uid())
  and exists(select 1 from public.organization_memberships m
    where m.organization_id=notification_preferences.organization_id
      and m.user_id=(select auth.uid()) and m.status='active')
);

drop policy if exists notification_preferences_owner_insert on public.notification_preferences;
create policy notification_preferences_owner_insert on public.notification_preferences
for insert to authenticated with check (
  user_id=(select auth.uid())
  and exists(select 1 from public.organization_memberships m
    where m.organization_id=notification_preferences.organization_id
      and m.user_id=(select auth.uid()) and m.status='active')
);

drop policy if exists notification_preferences_owner_update on public.notification_preferences;
create policy notification_preferences_owner_update on public.notification_preferences
for update to authenticated using (
  user_id=(select auth.uid())
  and exists(select 1 from public.organization_memberships m
    where m.organization_id=notification_preferences.organization_id
      and m.user_id=(select auth.uid()) and m.status='active')
) with check (
  user_id=(select auth.uid())
  and exists(select 1 from public.organization_memberships m
    where m.organization_id=notification_preferences.organization_id
      and m.user_id=(select auth.uid()) and m.status='active')
);

drop policy if exists workflow_definitions_member_select on public.workflow_definitions;
create policy workflow_definitions_member_select on public.workflow_definitions
for select to authenticated using (
  exists(select 1 from public.organization_memberships m
    where m.organization_id=workflow_definitions.organization_id
      and m.user_id=(select auth.uid()) and m.status='active')
);

drop policy if exists workflow_runs_member_select on public.workflow_runs;
create policy workflow_runs_member_select on public.workflow_runs
for select to authenticated using (
  exists(select 1 from public.organization_memberships m
    where m.organization_id=workflow_runs.organization_id
      and m.user_id=(select auth.uid()) and m.status='active')
);

drop policy if exists workflow_steps_member_select on public.workflow_steps;
create policy workflow_steps_member_select on public.workflow_steps
for select to authenticated using (
  exists(select 1 from public.organization_memberships m
    where m.organization_id=workflow_steps.organization_id
      and m.user_id=(select auth.uid()) and m.status='active')
);

drop policy if exists scheduled_jobs_member_select on public.scheduled_jobs;
create policy scheduled_jobs_member_select on public.scheduled_jobs
for select to authenticated using (
  exists(select 1 from public.organization_memberships m
    where m.organization_id=scheduled_jobs.organization_id
      and m.user_id=(select auth.uid()) and m.status='active')
);

drop policy if exists scheduled_job_executions_member_select on public.scheduled_job_executions;
create policy scheduled_job_executions_member_select on public.scheduled_job_executions
for select to authenticated using (
  exists(select 1 from public.organization_memberships m
    where m.organization_id=scheduled_job_executions.organization_id
      and m.user_id=(select auth.uid()) and m.status='active')
);

drop policy if exists approval_records_participant_select on public.approval_records;
create policy approval_records_participant_select on public.approval_records
for select to authenticated using (
  (requested_by=(select auth.uid()) or assigned_to=(select auth.uid()) or decided_by=(select auth.uid()))
  and exists(select 1 from public.organization_memberships m
    where m.organization_id=approval_records.organization_id
      and m.user_id=(select auth.uid()) and m.status='active')
);

commit;

