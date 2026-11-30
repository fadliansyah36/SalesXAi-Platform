begin;
-- FastAPI is the only business API. Clients must not access workflow or notification tables directly.
revoke all on public.notifications, public.notification_preferences, public.workflow_definitions,
  public.workflow_runs, public.workflow_steps, public.scheduled_jobs,
  public.scheduled_job_executions, public.approval_records from anon, authenticated;
grant all on public.notifications, public.notification_preferences, public.workflow_definitions,
  public.workflow_runs, public.workflow_steps, public.scheduled_jobs,
  public.scheduled_job_executions, public.approval_records to service_role;
insert into public.permissions(key,resource,action,description) values
 ('notification:read','notification','read','Read own in-app notification inbox through FastAPI'),
 ('notification:manage','notification_preference','manage','Manage own notification preferences through FastAPI')
on conflict(key) do update set description=excluded.description;
insert into public.role_permissions(role_id,permission_key)
select r.id,p.key from public.roles r cross join public.permissions p
where p.key in ('notification:read','notification:manage')
and r.key in ('tenant_owner','company_admin','supervisor','sales_rep','distributor_user','principal_user','customer_user')
on conflict do nothing;
commit;