begin;
create unique index if not exists notifications_event_recipient_uidx
  on public.notifications(event_id,recipient_user_id) where event_id is not null;

create or replace function private.broadcast_notification_created()
returns trigger language plpgsql security definer
set search_path=pg_catalog,public,realtime as $$
begin
  perform realtime.send(
    jsonb_build_object('notification_id',new.id,'organization_id',new.organization_id,
      'recipient_user_id',new.recipient_user_id,'created_at',new.created_at),
    'notification.created',
    'tenant:'||new.organization_id::text||':user:'||new.recipient_user_id::text||':notifications',
    true
  );
  return new;
end;
$$;
revoke all on function private.broadcast_notification_created() from public,anon,authenticated;
drop trigger if exists notification_private_broadcast on public.notifications;
create trigger notification_private_broadcast after insert on public.notifications
for each row execute function private.broadcast_notification_created();

drop policy if exists notification_private_read on realtime.messages;
create policy notification_private_read on realtime.messages
for select to authenticated
using (
  extension='broadcast'
  and realtime.topic() ~ '^tenant:[0-9a-fA-F-]{36}:user:[0-9a-fA-F-]{36}:notifications$'
  and split_part(realtime.topic(),':',4)=(select auth.uid())::text
  and exists(
    select 1 from public.organization_memberships m
    where m.organization_id=split_part(realtime.topic(),':',2)::uuid
      and m.user_id=(select auth.uid()) and m.status='active'
  )
);
commit;