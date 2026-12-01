begin;
create or replace function private.write_phase09_domain_event()
returns trigger language plpgsql security definer set search_path=pg_catalog,public,private as $$
declare
 v_row jsonb; v_org_id uuid; v_record_id uuid; v_actor_id uuid; v_recipient_id uuid;
 v_status text; v_event_time timestamptz; v_event_type text; v_key text;
 v_payload jsonb; v_correlation_id text;
begin
 if TG_OP='DELETE' then v_row:=to_jsonb(old); else v_row:=to_jsonb(new); end if;
 v_org_id:=nullif(v_row->>'organization_id','')::uuid;
 v_record_id:=nullif(v_row->>'id','')::uuid;
 if v_org_id is null or v_record_id is null then
  if TG_OP='DELETE' then return old; else return new; end if;
 end if;
 v_actor_id:=coalesce(nullif(v_row->>'requested_by',''),nullif(v_row->>'assigned_by',''),
  nullif(v_row->>'actor_user_id',''),nullif(v_row->>'decided_by',''),
  nullif(v_row->>'created_by',''),nullif(v_row->>'updated_by',''),nullif(v_row->>'user_id',''))::uuid;
 v_status:=coalesce(v_row->>'status',v_row->>'decision',v_row->>'state');
 v_event_time:=coalesce(nullif(v_row->>'updated_at','')::timestamptz,
  nullif(v_row->>'occurred_at','')::timestamptz,nullif(v_row->>'decided_at','')::timestamptz,
  nullif(v_row->>'created_at','')::timestamptz,clock_timestamp());
 v_correlation_id:=coalesce(nullif(v_row->>'correlation_id',''),gen_random_uuid()::text);
 v_event_type:=TG_ARGV[0]||case when TG_OP='INSERT' then '.created'
  when TG_OP='DELETE' then '.deleted' else '.updated' end;
 if TG_TABLE_NAME='smartteam_visits' then
  select sp.user_id into v_recipient_id from public.sales_profiles sp
   where sp.id=nullif(v_row->>'sales_profile_id','')::uuid and sp.organization_id=v_org_id and sp.status='active';
 elsif TG_TABLE_NAME in ('reward_approval_requests','reward_redemptions') then
  v_recipient_id:=nullif(v_row->>'requested_by','')::uuid;
 else
  v_recipient_id:=nullif(v_row->>'recipient_user_id','')::uuid;
 end if;
 v_payload:=jsonb_build_object('resource',TG_TABLE_NAME,'record_id',v_record_id,
  'operation',TG_OP,'status',v_status,'occurred_at',v_event_time,
  'correlation_id',v_correlation_id,'actor_user_id',v_actor_id);
 if v_recipient_id is not null then
  v_payload:=v_payload||jsonb_build_object('recipient_user_id',v_recipient_id,
   'category',split_part(TG_ARGV[0],'.',1),'title',replace(TG_ARGV[0],'.',' ')||' updated',
   'body',coalesce(v_status,'A business record changed.'));
 end if;
 v_key:=TG_TABLE_NAME||':'||v_record_id::text||':'||TG_OP||':'||v_event_time::text;
 insert into public.event_outbox(organization_id,event_type,schema_version,aggregate_type,
  aggregate_id,actor_user_id,correlation_id,idempotency_key,payload,occurred_at)
 values(v_org_id,v_event_type,1,TG_TABLE_NAME,v_record_id,v_actor_id,v_correlation_id,
  v_key,v_payload,v_event_time)
 on conflict(organization_id,idempotency_key) do nothing;
 if TG_OP='DELETE' then return old; else return new; end if;
end $$;
revoke all on function private.write_phase09_domain_event() from public,anon,authenticated;
do $$ declare t text; prefix text; begin
 foreach t in array array[
  'orders','order_approvals','order_status_history','order_partner_decisions','order_returns',
  'fulfillments','shipping_provider_events','products','product_prices','promotions',
  'promotion_redemptions','stock_movements','stock_transfers',
  'smartteam_visits','smartteam_visit_events','smartteam_shifts','smartteam_attendance_events',
  'smartteam_activities','smartteam_targets',
  'reward_approval_requests','reward_redemptions','reward_points_ledger','reward_redemption_history',
  'reward_approval_history','reward_audit_events','approval_records'
 ] loop
  prefix:=case
   when t='orders' then 'commerce.order'
   when t='order_approvals' then 'commerce.order_approval'
   when t='smartteam_visits' then 'smartteam.visit'
   when t='reward_approval_requests' then 'smartreward.approval'
   when t='reward_redemptions' then 'smartreward.redemption'
   when t='approval_records' then 'workflow.approval'
   when t like 'smartteam_%' then 'smartteam.'||replace(t,'smartteam_','')
   when t like 'reward_%' then 'smartreward.'||replace(t,'reward_','')
   else 'commerce.'||replace(t,'_','.')
  end;
  execute format('drop trigger if exists p09_domain_event_outbox on public.%I',t);
  execute format('create trigger p09_domain_event_outbox after insert or update or delete on public.%I for each row execute function private.write_phase09_domain_event(%L)',t,prefix);
 end loop;
end $$;
insert into public.notification_provider_configs(provider_key,channel,enabled,configuration,secret_env_names)
values
 ('smtp','email',true,'{"transport":"smtp","tls":"starttls"}'::jsonb,'["SMTP_HOST","SMTP_PORT","SMTP_USERNAME","SMTP_PASSWORD","SMTP_FROM_EMAIL"]'::jsonb),
 ('web_push','web_push',true,'{"protocol":"web-push","ttl_seconds":3600}'::jsonb,'["VAPID_PUBLIC_KEY","VAPID_PRIVATE_KEY","VAPID_SUBJECT"]'::jsonb)
on conflict(provider_key) do update set channel=excluded.channel,configuration=excluded.configuration,
 secret_env_names=excluded.secret_env_names,updated_at=now();
insert into public.notification_templates(organization_id,template_key,channel,locale,subject_template,body_template,enabled,version)
select null,k,channel,'id-ID','$title','$body',true,1
from unnest(array['system','workflow','approval','commerce','smartteam','smartreward']) as k
cross join unnest(array['email','push']) as channel
on conflict do nothing;
update public.workflow_action_registry
set input_schema=jsonb_set(input_schema,'{properties,reason,minLength}','5'::jsonb,true),updated_at=now()
where action_key='smartreward.approval.decide';
insert into public.notification_event_mappings(organization_id,event_type,category,recipient_selector)
values
 (null,'workflow.approval.updated','approval','actor_user_id'),
 (null,'smartreward.approval.updated','smartreward','actor_user_id'),
 (null,'smartreward.redemption.updated','smartreward','actor_user_id'),
 (null,'commerce.order.status.history.updated','commerce','actor_user_id'),
 (null,'smartteam.attendance.events.updated','smartteam','actor_user_id')
on conflict do nothing;
commit;
