begin;
alter table public.workflow_action_execution_receipts
 add column if not exists action_version integer not null default 1 check(action_version>0);
create index if not exists workflow_action_receipt_action_version_idx
 on public.workflow_action_execution_receipts(action_key,action_version,started_at desc);
commit;
