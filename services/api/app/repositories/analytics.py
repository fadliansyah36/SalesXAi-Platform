from __future__ import annotations

import json
from uuid import UUID

import asyncpg


class AnalyticsRepository:
    async def organization_timezone(self,connection,organization_id):
        return await connection.fetchval(
            "select coalesce(timezone,'UTC') from public.organizations where id=$1",
            organization_id,
        )

    async def list_scopes(self, connection: asyncpg.Connection, organization_id: UUID, user_id: UUID):
        return await connection.fetch(
            """with assignments as (
                 select m.organization_id,m.user_id,m.branch_id,ura.scope_type,ura.scope_id,r.key
                 from public.organization_memberships m
                 join public.user_role_assignments ura on ura.membership_id=m.id
                 join public.roles r on r.id=ura.role_id
                 join public.role_permissions rp on rp.role_id=ura.role_id
                 where m.organization_id=$1 and m.user_id=$2 and m.status='active'
                   and ura.revoked_at is null and ura.starts_at<=now()
                   and (ura.expires_at is null or ura.expires_at>now())
                   and rp.permission_key='analytics:dashboard:read'
               ), allowed_scopes as (
                 select distinct
                   case when a.key='sales_rep' then 'user'
                        when a.scope_type in ('tenant','organization') then 'tenant'
                        else a.scope_type end scope_type,
                   case when a.key='sales_rep' then a.user_id
                        when a.scope_type in ('tenant','organization') then null::uuid
                        else a.scope_id end scope_id
                 from assignments a
                 union
                 select 'branch'::text,b.id
                 from public.branches b join assignments a on a.organization_id=b.organization_id
                 where (a.scope_type in ('tenant','organization') and a.scope_id=a.organization_id)
                    or (a.scope_type='branch' and a.key='supervisor' and a.scope_id=b.id)
                 union
                 select 'team'::text,t.id
                 from public.teams t join assignments a on a.organization_id=t.organization_id
                 where (a.scope_type in ('tenant','organization') and a.scope_id=a.organization_id)
                    or (a.scope_type='branch' and a.key='supervisor' and t.branch_id=a.scope_id)
                    or (a.scope_type='team' and t.id=a.scope_id)
                 union
                 select 'territory'::text,tr.id
                 from public.territories tr join assignments a on a.organization_id=tr.organization_id
                 where (a.scope_type in ('tenant','organization') and a.scope_id=a.organization_id)
                    or (a.scope_type='branch' and a.key='supervisor' and tr.branch_id=a.scope_id)
                    or (a.scope_type='territory' and tr.id=a.scope_id)
                 union
                 select 'user'::text,sp.user_id
                 from public.sales_profiles sp
                 left join public.organization_memberships sm
                   on sm.id=sp.membership_id and sm.organization_id=sp.organization_id
                 left join public.teams t on t.id=sp.team_id and t.organization_id=sp.organization_id
                 left join public.territories tr on tr.id=sp.territory_id and tr.organization_id=sp.organization_id
                 join assignments a on a.organization_id=sp.organization_id
                 where sp.status='active' and sp.effective_from<=current_date
                   and (sp.effective_until is null or sp.effective_until>=current_date)
                   and (
                     (a.scope_type in ('tenant','organization') and a.scope_id=a.organization_id)
                     or (a.scope_type='branch' and a.key='supervisor'
                         and coalesce(sm.branch_id,t.branch_id,tr.branch_id)=a.scope_id)
                     or (a.scope_type='team' and sp.team_id=a.scope_id)
                     or (a.scope_type='territory' and sp.territory_id=a.scope_id)
                   )
               )
               select distinct scope_type,scope_id from allowed_scopes
               where scope_type='tenant' or scope_id is not null
               order by scope_type,scope_id""",
            organization_id,user_id,
        )

    async def dashboard_metrics(self,connection,organization_id,user_id,start,end,grain,scope_type=None,scope_id=None):
        return await connection.fetch(
            """select metric_key,period_grain,period_start,period_end,scope_type,scope_id,
                      metric_value,dimensions,source_watermark,calculated_at
               from public.analytics_period_metrics($1,$2,$3,$4,$5,$6,$7)
               order by period_start,metric_key,scope_type,scope_id""",
            organization_id,user_id,start,end,grain,scope_type,scope_id,
        )

    async def dashboard_freshness(self,connection,organization_id,start,end,grain):
        return await connection.fetchval(
            """select max(calculated_at) from public.analytics_metric_snapshots
               where organization_id=$1 and period_grain=$2 and period_end >= $3 and period_start <= $4""",
            organization_id,grain,start,end,
        )

    async def can_access_scope(self,connection,organization_id,user_id,scope_type,scope_id,permission):
        if scope_type=="tenant":
            return bool(await connection.fetchval(
                """select exists(select 1 from public.organization_memberships m
                   join public.user_role_assignments ura on ura.membership_id=m.id
                   join public.role_permissions rp on rp.role_id=ura.role_id
                   where m.organization_id=$1 and m.user_id=$2 and m.status='active'
                     and ura.revoked_at is null and ura.starts_at<=now()
                     and (ura.expires_at is null or ura.expires_at>now())
                     and rp.permission_key=$3 and ura.scope_type in ('tenant','organization')
                     and ura.scope_id=m.organization_id)""",
                organization_id,user_id,permission,
            ))
        if scope_type=="user" and scope_id==user_id:
            return bool(await connection.fetchval(
                """select exists(select 1 from public.organization_memberships m
                   join public.user_role_assignments ura on ura.membership_id=m.id
                   join public.role_permissions rp on rp.role_id=ura.role_id
                   where m.organization_id=$1 and m.user_id=$2 and m.status='active'
                     and ura.revoked_at is null and ura.starts_at<=now()
                     and (ura.expires_at is null or ura.expires_at>now())
                     and rp.permission_key=$3)""",
                organization_id,user_id,permission,
            ))
        return bool(await connection.fetchval(
            """select exists(
                 select 1 from public.organization_memberships m
                 join public.user_role_assignments ura on ura.membership_id=m.id
                 join public.roles r on r.id=ura.role_id
                 join public.role_permissions rp on rp.role_id=ura.role_id
                 where m.organization_id=$1 and m.user_id=$2 and m.status='active'
                   and ura.revoked_at is null and ura.starts_at<=now()
                   and (ura.expires_at is null or ura.expires_at>now())
                   and rp.permission_key=$5
                   and (
                     (ura.scope_type in ('tenant','organization') and ura.scope_id=m.organization_id)
                     or (ura.scope_type=$3 and ura.scope_id=$4 and ($3<>'branch' or r.key='supervisor'))
                     or (ura.scope_type='branch' and r.key='supervisor' and (
                       ($3='team' and exists(select 1 from public.teams t
                         where t.id=$4 and t.organization_id=$1 and t.branch_id=ura.scope_id))
                       or ($3='territory' and exists(select 1 from public.territories tr
                         where tr.id=$4 and tr.organization_id=$1 and tr.branch_id=ura.scope_id))
                       or ($3='user' and exists(select 1 from public.sales_profiles sp
                         left join public.organization_memberships sm
                           on sm.id=sp.membership_id and sm.organization_id=sp.organization_id
                         left join public.teams t on t.id=sp.team_id and t.organization_id=sp.organization_id
                         left join public.territories tr on tr.id=sp.territory_id and tr.organization_id=sp.organization_id
                         where sp.organization_id=$1 and sp.user_id=$4
                           and coalesce(sm.branch_id,t.branch_id,tr.branch_id)=ura.scope_id))
                     ))
                     or (ura.scope_type='team' and $3='user' and exists(
                       select 1 from public.sales_profiles sp
                       where sp.organization_id=$1 and sp.user_id=$4 and sp.team_id=ura.scope_id))
                     or (ura.scope_type='territory' and $3='user' and exists(
                       select 1 from public.sales_profiles sp
                       where sp.organization_id=$1 and sp.user_id=$4 and sp.territory_id=ura.scope_id))
                   )
               )""",
            organization_id,user_id,scope_type,scope_id,permission,
        ))

    async def list_reports(self,connection,organization_id,user_id,limit):
        return await connection.fetch(
            """select r.id,r.report_key,r.period_start,r.period_end,r.period_grain,r.scope_type,r.scope_id,
                      r.status,r.requested_at,r.started_at,r.completed_at,r.data_as_of,r.row_count,r.error_code,
                      e.id export_id,e.status export_status,e.requested_at export_requested_at,
                      e.completed_at export_completed_at,e.artifact_bytes,e.expires_at,
                      (e.status='completed' and e.artifact_path is not null and e.expires_at>now()) download_available
               from public.analytics_report_runs r
               left join lateral (
                 select x.* from public.analytics_report_exports x
                 where x.report_run_id=r.id and x.organization_id=r.organization_id
                 order by x.requested_at desc limit 1
               ) e on true
               where r.organization_id=$1 and exists (
                   select 1 from public.organization_memberships m
                   join public.user_role_assignments ura on ura.membership_id=m.id
                   join public.roles role on role.id=ura.role_id
                   join public.role_permissions rp on rp.role_id=ura.role_id
                   where m.organization_id=r.organization_id and m.user_id=$2 and m.status='active'
                     and ura.revoked_at is null and ura.starts_at<=now()
                     and (ura.expires_at is null or ura.expires_at>now())
                     and rp.permission_key='analytics:reports:read'
                     and (
                       (ura.scope_type in ('tenant','organization') and ura.scope_id=m.organization_id)
                       or (ura.scope_type=r.scope_type and ura.scope_id=r.scope_id
                           and (r.scope_type<>'branch' or role.key='supervisor'))
                       or (ura.scope_type='branch' and role.key='supervisor' and (
                         (r.scope_type='team' and exists(select 1 from public.teams t
                           where t.id=r.scope_id and t.organization_id=r.organization_id and t.branch_id=ura.scope_id))
                         or (r.scope_type='territory' and exists(select 1 from public.territories tr
                           where tr.id=r.scope_id and tr.organization_id=r.organization_id and tr.branch_id=ura.scope_id))
                         or (r.scope_type='user' and exists(select 1 from public.sales_profiles sp
                           left join public.organization_memberships sm on sm.id=sp.membership_id and sm.organization_id=sp.organization_id
                           left join public.teams t on t.id=sp.team_id and t.organization_id=sp.organization_id
                           left join public.territories tr on tr.id=sp.territory_id and tr.organization_id=sp.organization_id
                           where sp.organization_id=r.organization_id and sp.user_id=r.scope_id
                             and coalesce(sm.branch_id,t.branch_id,tr.branch_id)=ura.scope_id))
                       ))
                       or (ura.scope_type='team' and r.scope_type='user' and exists(select 1 from public.sales_profiles sp
                         where sp.organization_id=r.organization_id and sp.user_id=r.scope_id and sp.team_id=ura.scope_id))
                       or (ura.scope_type='territory' and r.scope_type='user' and exists(select 1 from public.sales_profiles sp
                         where sp.organization_id=r.organization_id and sp.user_id=r.scope_id and sp.territory_id=ura.scope_id))
                       or (r.scope_type='user' and r.scope_id=$2)
                     )
                 )
               order by r.requested_at desc limit $3""",
            organization_id,user_id,limit,
        )

    async def create_report(self,connection,organization_id,user_id,payload):
        row=await connection.fetchrow(
            """insert into public.analytics_report_runs
               (organization_id,report_key,requested_by,period_start,period_end,period_grain,
                scope_type,scope_id,idempotency_key,parameters)
               values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10::jsonb)
               on conflict(organization_id,requested_by,idempotency_key)
               do update set idempotency_key=excluded.idempotency_key
               returning id,report_key,status,period_start,period_end,period_grain,scope_type,scope_id,requested_at""",
            organization_id,payload["report_key"],user_id,payload["period_start"],payload["period_end"],
            payload["period_grain"],payload["scope_type"],payload.get("scope_id"),
            payload["idempotency_key"],json.dumps(payload.get("parameters",{})),
        )
        export=await connection.fetchrow(
            """insert into public.analytics_report_exports
               (organization_id,report_run_id,requested_by,format,idempotency_key)
               values($1,$2,$3,'csv',$4)
               on conflict(organization_id,requested_by,idempotency_key)
               do update set idempotency_key=excluded.idempotency_key
               returning id,status,requested_at""",
            organization_id,row["id"],user_id,payload["idempotency_key"]+":csv",
        )
        return {**dict(row),"export_id":export["id"],"export_status":export["status"]}

    async def record_report_access(self,connection,organization_id,user_id,report_run_id,event_type):
        await connection.execute(
            """insert into public.analytics_report_access_events
               (organization_id,report_run_id,actor_user_id,event_type)
               values($1,$2,$3,$4)""",
            organization_id,report_run_id,user_id,event_type,
        )

    async def completed_report_artifact(self,connection,organization_id,user_id,report_run_id):
        return await connection.fetchrow(
            """select r.id report_run_id,r.scope_type,r.scope_id,e.artifact_path,e.status
               from public.analytics_report_runs r
               join public.analytics_report_exports e on e.report_run_id=r.id
                    and e.organization_id=r.organization_id
               where r.id=$1 and r.organization_id=$2 and e.status='completed'
                 and e.artifact_path is not null and e.expires_at>now()
                 and exists (
                   select 1 from public.organization_memberships m
                   join public.user_role_assignments ura on ura.membership_id=m.id
                   join public.roles role on role.id=ura.role_id
                   join public.role_permissions rp on rp.role_id=ura.role_id
                   where m.organization_id=r.organization_id and m.user_id=$3 and m.status='active'
                     and ura.revoked_at is null and ura.starts_at<=now()
                     and (ura.expires_at is null or ura.expires_at>now())
                     and rp.permission_key='analytics:reports:read'
                     and (
                       (ura.scope_type in ('tenant','organization') and ura.scope_id=m.organization_id)
                       or (ura.scope_type=r.scope_type and ura.scope_id=r.scope_id
                           and (r.scope_type<>'branch' or role.key='supervisor'))
                       or (ura.scope_type='branch' and role.key='supervisor' and (
                         (r.scope_type='team' and exists(select 1 from public.teams t
                           where t.id=r.scope_id and t.organization_id=r.organization_id and t.branch_id=ura.scope_id))
                         or (r.scope_type='territory' and exists(select 1 from public.territories tr
                           where tr.id=r.scope_id and tr.organization_id=r.organization_id and tr.branch_id=ura.scope_id))
                         or (r.scope_type='user' and exists(select 1 from public.sales_profiles sp
                           left join public.organization_memberships sm on sm.id=sp.membership_id and sm.organization_id=sp.organization_id
                           left join public.teams t on t.id=sp.team_id and t.organization_id=sp.organization_id
                           left join public.territories tr on tr.id=sp.territory_id and tr.organization_id=sp.organization_id
                           where sp.organization_id=r.organization_id and sp.user_id=r.scope_id
                             and coalesce(sm.branch_id,t.branch_id,tr.branch_id)=ura.scope_id))
                       ))
                       or (ura.scope_type='team' and r.scope_type='user' and exists(select 1 from public.sales_profiles sp
                         where sp.organization_id=r.organization_id and sp.user_id=r.scope_id and sp.team_id=ura.scope_id))
                       or (ura.scope_type='territory' and r.scope_type='user' and exists(select 1 from public.sales_profiles sp
                         where sp.organization_id=r.organization_id and sp.user_id=r.scope_id and sp.territory_id=ura.scope_id))
                       or (r.scope_type='user' and r.scope_id=$3)
                     )
                 )
               order by e.completed_at desc limit 1""",
            report_run_id,organization_id,user_id,
        )


analytics_repository=AnalyticsRepository()
