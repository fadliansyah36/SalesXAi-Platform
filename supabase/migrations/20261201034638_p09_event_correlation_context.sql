-- Source reconciliation for the already-applied Supabase migration 20261201034638.
-- Live project eyofuiyxalbehbqoaeny was verified through schema_migrations and
-- pg_get_functiondef(private.write_phase09_domain_event). This migration is
-- idempotent and preserves the deployed trigger contract.
begin;

create or replace function private.write_phase09_domain_event()
returns trigger
language plpgsql
security definer
set search_path=pg_catalog,public,private
as $$
declare
  v_row jsonb;
  v_org_id uuid;
  v_record_id uuid;
  v_actor_id uuid;
  v_recipient_id uuid;
  v_status text;
  v_event_time timestamptz;
  v_event_type text;
  v_correlation_id text;
  v_key text;
  v_payload jsonb;
begin
  if TG_OP='DELETE' then
    v_row:=to_jsonb(old);
  else
    v_row:=to_jsonb(new);
  end if;

  v_org_id:=nullif(v_row->>'organization_id','')::uuid;
  v_record_id:=nullif(v_row->>'id','')::uuid;
  if v_org_id is null or v_record_id is null then
    return coalesce(new,old);
  end if;

  v_actor_id:=coalesce(
    nullif(v_row->>'requested_by',''),
    nullif(v_row->>'assigned_by',''),
    nullif(v_row->>'actor_user_id',''),
    nullif(v_row->>'decided_by',''),
    nullif(v_row->>'created_by',''),
    nullif(v_row->>'user_id','')
  )::uuid;
  v_status:=coalesce(v_row->>'status',v_row->>'decision',v_row->>'to_status',
    v_row->>'entry_type',v_row->>'event_type');
  v_event_time:=coalesce(
    nullif(v_row->>'updated_at','')::timestamptz,
    nullif(v_row->>'decided_at','')::timestamptz,
    nullif(v_row->>'occurred_at','')::timestamptz,
    nullif(v_row->>'redeemed_at','')::timestamptz,
    clock_timestamp()
  );
  v_event_type:=TG_ARGV[0]||case when TG_OP='INSERT' then '.created' else '.updated' end;
  v_correlation_id:=coalesce(nullif(v_row->>'correlation_id',''),
    nullif(v_row->>'request_id',''),'tx:'||txid_current()::text);

  if TG_TABLE_NAME='smartteam_visits' then
    select sp.user_id into v_recipient_id
    from public.sales_profiles sp
    where sp.id=nullif(v_row->>'sales_profile_id','')::uuid
      and sp.organization_id=v_org_id and sp.status='active';
  elsif TG_TABLE_NAME='smartteam_shifts' then
    v_recipient_id:=nullif(v_row->>'user_id','')::uuid;
  elsif TG_TABLE_NAME='smartteam_attendance_events' then
    v_recipient_id:=nullif(v_row->>'actor_user_id','')::uuid;
  elsif TG_TABLE_NAME='smartteam_visit_events' then
    select sp.user_id into v_recipient_id
    from public.smartteam_visits sv
    join public.sales_profiles sp on sp.id=sv.sales_profile_id
    where sv.id=nullif(v_row->>'visit_id','')::uuid
      and sv.organization_id=v_org_id and sp.organization_id=v_org_id;
  elsif TG_TABLE_NAME in ('reward_approval_requests','reward_redemptions') then
    v_recipient_id:=nullif(v_row->>'requested_by','')::uuid;
  elsif TG_TABLE_NAME='reward_points_ledger' then
    v_recipient_id:=nullif(v_row->>'participant_user_id','')::uuid;
  elsif TG_TABLE_NAME='promotion_redemptions' then
    v_recipient_id:=nullif(v_row->>'customer_user_id','')::uuid;
  elsif TG_TABLE_NAME='order_returns' then
    v_recipient_id:=nullif(v_row->>'requested_by','')::uuid;
  end if;

  v_payload:=jsonb_build_object(
    'resource',TG_TABLE_NAME,
    'record_id',v_record_id,
    'operation',TG_OP,
    'status',v_status,
    'correlation_id',v_correlation_id,
    'occurred_at',v_event_time
  );
  if v_recipient_id is not null then
    v_payload:=v_payload||jsonb_build_object(
      'recipient_user_id',v_recipient_id,
      'category',split_part(TG_ARGV[0],'.',1),
      'title',replace(TG_ARGV[0],'.',' ')||' updated',
      'body',coalesce(v_status,'A business record changed.')
    );
  end if;

  v_key:=TG_TABLE_NAME||':'||v_record_id::text||':'||TG_OP||':'||v_event_time::text;
  insert into public.event_outbox(
    organization_id,event_type,schema_version,aggregate_type,aggregate_id,
    actor_user_id,correlation_id,idempotency_key,payload,occurred_at
  )
  values(
    v_org_id,v_event_type,1,TG_TABLE_NAME,v_record_id,
    v_actor_id,v_correlation_id,v_key,v_payload,v_event_time
  )
  on conflict(organization_id,idempotency_key) do nothing;

  return coalesce(new,old);
end
$$;

revoke all on function private.write_phase09_domain_event() from public,anon,authenticated;
commit;
