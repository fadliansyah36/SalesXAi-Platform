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
    actor_user_id,idempotency_key,payload,occurred_at
  )
  values(
    v_org_id,v_event_type,1,TG_TABLE_NAME,v_record_id,
    v_actor_id,v_key,v_payload,v_event_time
  )
  on conflict(organization_id,idempotency_key) do nothing;

  return coalesce(new,old);
end
$$;

revoke all on function private.write_phase09_domain_event() from public,anon,authenticated;

drop trigger if exists p09_smartteam_shifts_outbox on public.smartteam_shifts;
create trigger p09_smartteam_shifts_outbox
after insert or update on public.smartteam_shifts
for each row execute function private.write_phase09_domain_event('smartteam.shift');

drop trigger if exists p09_smartteam_attendance_events_outbox on public.smartteam_attendance_events;
create trigger p09_smartteam_attendance_events_outbox
after insert or update on public.smartteam_attendance_events
for each row execute function private.write_phase09_domain_event('smartteam.attendance');

drop trigger if exists p09_smartteam_visit_events_outbox on public.smartteam_visit_events;
create trigger p09_smartteam_visit_events_outbox
after insert or update on public.smartteam_visit_events
for each row execute function private.write_phase09_domain_event('smartteam.visit.lifecycle');

drop trigger if exists p09_order_status_history_outbox on public.order_status_history;
create trigger p09_order_status_history_outbox
after insert or update on public.order_status_history
for each row execute function private.write_phase09_domain_event('commerce.order.status');

drop trigger if exists p09_order_returns_outbox on public.order_returns;
create trigger p09_order_returns_outbox
after insert or update on public.order_returns
for each row execute function private.write_phase09_domain_event('commerce.order.return');

drop trigger if exists p09_promotions_outbox on public.promotions;
create trigger p09_promotions_outbox
after insert or update on public.promotions
for each row execute function private.write_phase09_domain_event('commerce.promotion');

drop trigger if exists p09_promotion_redemptions_outbox on public.promotion_redemptions;
create trigger p09_promotion_redemptions_outbox
after insert or update on public.promotion_redemptions
for each row execute function private.write_phase09_domain_event('commerce.promotion.redemption');

drop trigger if exists p09_inventory_balances_outbox on public.inventory_balances;
create trigger p09_inventory_balances_outbox
after insert or update on public.inventory_balances
for each row execute function private.write_phase09_domain_event('smartorder.inventory');

drop trigger if exists p09_reward_points_ledger_outbox on public.reward_points_ledger;
create trigger p09_reward_points_ledger_outbox
after insert on public.reward_points_ledger
for each row execute function private.write_phase09_domain_event('smartreward.points.ledger');

commit;
