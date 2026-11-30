begin;
drop policy if exists event_outbox_deny_client on public.event_outbox;
create policy event_outbox_deny_client on public.event_outbox for all to authenticated using (false) with check (false);
drop policy if exists event_inbox_deny_client on public.event_inbox;
create policy event_inbox_deny_client on public.event_inbox for all to authenticated using (false) with check (false);
drop policy if exists notification_deliveries_deny_client on public.notification_deliveries;
create policy notification_deliveries_deny_client on public.notification_deliveries for all to authenticated using (false) with check (false);
commit;