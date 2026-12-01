begin;
create or replace function private.broadcast_workflow_change()
returns trigger language plpgsql security definer set search_path=pg_catalog,public,realtime as $$
declare v_row jsonb; v_org uuid; v_id uuid; v_user uuid; v_other uuid; v_status text;
begin
 v_row:=to_jsonb(new);
 v_org:=nullif(v_row->>'organization_id','')::uuid;
 v_id:=nullif(v_row->>'id','')::uuid;
 if v_org is null then return new; end if;
 v_status:=coalesce(v_row->>'status',v_row->>'last_status',v_row->>'outcome');
 if TG_TABLE_NAME='approval_records' then
  v_user:=nullif(v_row->>'assigned_to','')::uuid;
  v_other:=nullif(v_row->>'requested_by','')::uuid;
 elsif TG_TABLE_NAME='scheduled_job_executions' then
  select created_by into v_user from public.scheduled_jobs where id=nullif(v_row->>'scheduled_job_id','')::uuid and organization_id=v_org;
 elsif TG_TABLE_NAME='notification_deliveries' then
  select recipient_user_id into v_user from public.notifications where id=nullif(v_row->>'notification_id','')::uuid and organization_id=v_org;
 else
  v_user:=coalesce(nullif(v_row->>'actor_user_id',''),nullif(v_row->>'created_by',''),
    nullif(v_row->>'updated_by',''),nullif(v_row->>'assigned_to',''))::uuid;
 end if;
 if v_user is not null then
  perform realtime.send(jsonb_build_object('organization_id',v_org,'resource_type',TG_TABLE_NAME,
    'resource_id',v_id,'status',v_status,'correlation_id',v_row->>'correlation_id','occurred_at',clock_timestamp()),
    'workflow.changed','tenant:'||v_org::text||':user:'||v_user::text||':workflow',true);
 end if;
 if v_other is not null and v_other is distinct from v_user then
  perform realtime.send(jsonb_build_object('organization_id',v_org,'resource_type',TG_TABLE_NAME,
    'resource_id',v_id,'status',v_status,'correlation_id',v_row->>'correlation_id','occurred_at',clock_timestamp()),
    'workflow.changed','tenant:'||v_org::text||':user:'||v_other::text||':workflow',true);
 end if;
 return new;
end $$;
revoke all on function private.broadcast_workflow_change() from public,anon,authenticated;
do $$ declare t text; begin
 foreach t in array array['workflow_runs','workflow_definitions','scheduled_jobs','scheduled_job_executions',
  'approval_records','event_outbox','dead_letter_action_history','notification_deliveries'] loop
  execute format('drop trigger if exists p09_private_workflow_broadcast on public.%I',t);
  execute format('create trigger p09_private_workflow_broadcast after insert or update on public.%I for each row execute function private.broadcast_workflow_change()',t);
 end loop;
end $$;
drop policy if exists notification_private_read on realtime.messages;
create policy notification_private_read on realtime.messages for select to authenticated using (
 extension='broadcast' and realtime.topic() ~ '^tenant:[0-9a-fA-F-]{36}:user:[0-9a-fA-F-]{36}:notifications$'
 and split_part(realtime.topic(),':',4)=(select auth.uid())::text
 and exists(select 1 from public.organization_memberships m
  join public.user_role_assignments a on a.membership_id=m.id and a.user_id=m.user_id
  join public.role_permissions rp on rp.role_id=a.role_id and rp.permission_key='notification:read'
  where m.organization_id=split_part(realtime.topic(),':',2)::uuid and m.user_id=(select auth.uid())
    and m.status='active' and a.revoked_at is null and a.starts_at<=now()
    and (a.expires_at is null or a.expires_at>now()))
);
drop policy if exists workflow_private_read on realtime.messages;
create policy workflow_private_read on realtime.messages for select to authenticated using (
 extension='broadcast' and realtime.topic() ~ '^tenant:[0-9a-fA-F-]{36}:user:[0-9a-fA-F-]{36}:workflow$'
 and split_part(realtime.topic(),':',4)=(select auth.uid())::text
 and exists(select 1 from public.organization_memberships m
  join public.user_role_assignments a on a.membership_id=m.id and a.user_id=m.user_id
  join public.role_permissions rp on rp.role_id=a.role_id
  where m.organization_id=split_part(realtime.topic(),':',2)::uuid and m.user_id=(select auth.uid())
    and m.status='active' and a.revoked_at is null and a.starts_at<=now()
    and (a.expires_at is null or a.expires_at>now())
    and rp.permission_key in ('workflow:read','approval:read','schedule:read','workflow:dead_letter:read'))
);
commit;
