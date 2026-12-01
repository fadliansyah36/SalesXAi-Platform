begin;
delete from public.notification_event_mappings where organization_id is null and event_type in
 ('commerce.order_status_history.created','smartteam.attendance_events.created');
insert into public.notification_event_mappings(organization_id,event_type,category,recipient_selector)
values
 (null,'commerce.order.status.history.created','commerce','actor_user_id'),
 (null,'smartteam.attendance.events.created','smartteam','actor_user_id')
on conflict do nothing;
commit;
