-- Allow sales representatives to export only reports within their own assigned user scope.
-- The API service and report repository continue to enforce actor scope on every request.
begin;
insert into public.role_permissions(role_id,permission_key)
select r.id,p.permission_key
from public.roles r
cross join (values ('analytics:reports:read'),('analytics:reports:manage')) as p(permission_key)
where r.key='sales_rep'
on conflict(role_id,permission_key) do nothing;
commit;
