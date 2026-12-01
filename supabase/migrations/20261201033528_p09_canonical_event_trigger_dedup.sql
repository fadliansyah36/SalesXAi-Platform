begin;

-- Remove overlapping generic/specific producer triggers so each business row emits once.
-- Retain the original generic producer for domains whose lifecycle prefix is already canonical.
drop trigger if exists p09_orders_outbox on public.orders;
drop trigger if exists p09_order_approvals_outbox on public.order_approvals;
drop trigger if exists p09_smartteam_visits_outbox on public.smartteam_visits;
drop trigger if exists p09_reward_approvals_outbox on public.reward_approval_requests;
drop trigger if exists p09_reward_redemptions_outbox on public.reward_redemptions;

-- Replace generic underscore-derived event names with the canonical dotted event types
-- used by notification_event_mappings.
drop trigger if exists p09_domain_event_outbox on public.smartteam_shifts;
drop trigger if exists p09_domain_event_outbox on public.smartteam_attendance_events;
drop trigger if exists p09_domain_event_outbox on public.smartteam_visit_events;
drop trigger if exists p09_domain_event_outbox on public.order_status_history;
drop trigger if exists p09_domain_event_outbox on public.order_returns;
drop trigger if exists p09_domain_event_outbox on public.promotions;
drop trigger if exists p09_domain_event_outbox on public.promotion_redemptions;
drop trigger if exists p09_domain_event_outbox on public.reward_points_ledger;

drop trigger if exists p09_smartteam_shifts_outbox on public.smartteam_shifts;
create trigger p09_smartteam_shifts_outbox after insert or update on public.smartteam_shifts
for each row execute function private.write_phase09_domain_event('smartteam.shift');

drop trigger if exists p09_smartteam_attendance_events_outbox on public.smartteam_attendance_events;
create trigger p09_smartteam_attendance_events_outbox after insert or update on public.smartteam_attendance_events
for each row execute function private.write_phase09_domain_event('smartteam.attendance.events');

drop trigger if exists p09_smartteam_visit_events_outbox on public.smartteam_visit_events;
create trigger p09_smartteam_visit_events_outbox after insert or update on public.smartteam_visit_events
for each row execute function private.write_phase09_domain_event('smartteam.visit.events');

drop trigger if exists p09_order_status_history_outbox on public.order_status_history;
create trigger p09_order_status_history_outbox after insert or update on public.order_status_history
for each row execute function private.write_phase09_domain_event('commerce.order.status.history');

drop trigger if exists p09_order_returns_outbox on public.order_returns;
create trigger p09_order_returns_outbox after insert or update on public.order_returns
for each row execute function private.write_phase09_domain_event('commerce.order.return');

drop trigger if exists p09_promotions_outbox on public.promotions;
create trigger p09_promotions_outbox after insert or update on public.promotions
for each row execute function private.write_phase09_domain_event('commerce.promotion');

drop trigger if exists p09_promotion_redemptions_outbox on public.promotion_redemptions;
create trigger p09_promotion_redemptions_outbox after insert or update on public.promotion_redemptions
for each row execute function private.write_phase09_domain_event('commerce.promotion.redemption');

drop trigger if exists p09_reward_points_ledger_outbox on public.reward_points_ledger;
create trigger p09_reward_points_ledger_outbox after insert on public.reward_points_ledger
for each row execute function private.write_phase09_domain_event('smartreward.points.ledger');

commit;

