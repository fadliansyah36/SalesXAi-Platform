-- Expand analytics authorization to the tenant -> branch -> team/territory -> salesperson hierarchy.
begin;

create or replace function public.analytics_period_metrics(
  p_organization_id uuid,
  p_user_id uuid,
  p_period_start date,
  p_period_end date,
  p_period_grain text,
  p_scope_type text default null,
  p_scope_id uuid default null
)
returns table(
  metric_key text,
  period_grain text,
  period_start date,
  period_end date,
  scope_type text,
  scope_id uuid,
  metric_value numeric,
  dimensions jsonb,
  source_watermark timestamptz,
  calculated_at timestamptz
)
language plpgsql
security definer
set search_path=pg_catalog,public
as $function$
declare
  v_timezone text;
begin
  if p_organization_id is null or p_user_id is null
     or p_period_start is null or p_period_end is null
     or p_period_end < p_period_start or p_period_end-p_period_start > 366
     or p_period_grain not in ('day','week','month')
     or (p_scope_type is null and p_scope_id is not null)
     or (p_scope_type is not null and p_scope_type not in ('tenant','branch','team','territory','user'))
     or (p_scope_type='tenant' and p_scope_id is not null)
     or (p_scope_type is not null and p_scope_type<>'tenant' and p_scope_id is null) then
    raise exception 'invalid_analytics_period_query' using errcode='22023';
  end if;

  select coalesce(o.timezone,'UTC') into v_timezone
  from public.organizations o where o.id=p_organization_id;
  if v_timezone is null then
    raise exception 'analytics_organization_not_found' using errcode='23503';
  end if;

  if p_scope_type is not null and not exists (
    select 1
    from public.organization_memberships m
    join public.user_role_assignments ura on ura.membership_id=m.id
    join public.roles r on r.id=ura.role_id
    join public.role_permissions rp on rp.role_id=ura.role_id
    where m.organization_id=p_organization_id and m.user_id=p_user_id and m.status='active'
      and ura.revoked_at is null and ura.starts_at<=now()
      and (ura.expires_at is null or ura.expires_at>now())
      and rp.permission_key='analytics:dashboard:read'
      and (
        (ura.scope_type in ('tenant','organization') and ura.scope_id=m.organization_id)
        or (ura.scope_type=p_scope_type and ura.scope_id=p_scope_id
            and (p_scope_type<>'branch' or r.key='supervisor'))
        or (ura.scope_type='branch' and r.key='supervisor' and (
          (p_scope_type='team' and exists(select 1 from public.teams t
            where t.id=p_scope_id and t.organization_id=p_organization_id and t.branch_id=ura.scope_id))
          or (p_scope_type='territory' and exists(select 1 from public.territories tr
            where tr.id=p_scope_id and tr.organization_id=p_organization_id and tr.branch_id=ura.scope_id))
          or (p_scope_type='user' and exists(select 1 from public.sales_profiles sp
            left join public.organization_memberships sm
              on sm.id=sp.membership_id and sm.organization_id=sp.organization_id
            left join public.teams t on t.id=sp.team_id and t.organization_id=sp.organization_id
            left join public.territories tr on tr.id=sp.territory_id and tr.organization_id=sp.organization_id
            where sp.organization_id=p_organization_id and sp.user_id=p_scope_id
              and coalesce(sm.branch_id,t.branch_id,tr.branch_id)=ura.scope_id))
        ))
        or (ura.scope_type='team' and p_scope_type='user' and exists(
          select 1 from public.sales_profiles sp
          where sp.organization_id=p_organization_id and sp.user_id=p_scope_id and sp.team_id=ura.scope_id))
        or (ura.scope_type='territory' and p_scope_type='user' and exists(
          select 1 from public.sales_profiles sp
          where sp.organization_id=p_organization_id and sp.user_id=p_scope_id and sp.territory_id=ura.scope_id))
        or (p_scope_type='user' and p_scope_id=p_user_id)
      )
  ) then
    raise exception 'analytics_scope_denied' using errcode='42501';
  end if;

  return query
  with daily as (
    select s.metric_key,s.period_start,s.scope_type,s.scope_id,s.metric_value,
           s.source_watermark,s.calculated_at,d.aggregation
    from public.analytics_metric_snapshots s
    join public.analytics_metric_definitions d on d.metric_key=s.metric_key and d.is_active
    where s.organization_id=p_organization_id
      and s.period_grain='day'
      and s.period_start between p_period_start and p_period_end
      and s.metric_key<>'outlets.covered'
      and (p_scope_type is null or
        (s.scope_type=p_scope_type and
          ((p_scope_type='tenant' and s.scope_id is null) or (p_scope_type<>'tenant' and s.scope_id=p_scope_id))))
      and exists (
        select 1
        from public.organization_memberships m
        join public.user_role_assignments ura on ura.membership_id=m.id
        join public.roles r on r.id=ura.role_id
        join public.role_permissions rp on rp.role_id=ura.role_id
        where m.organization_id=s.organization_id and m.user_id=p_user_id and m.status='active'
          and ura.revoked_at is null and ura.starts_at<=now()
          and (ura.expires_at is null or ura.expires_at>now())
          and rp.permission_key='analytics:dashboard:read'
          and (
            (s.scope_type='tenant' and ura.scope_type in ('tenant','organization') and ura.scope_id=m.organization_id)
            or (s.scope_type='branch' and ura.scope_type='branch' and r.key='supervisor' and ura.scope_id=s.scope_id)
            or (s.scope_type='team' and (
              (ura.scope_type='team' and ura.scope_id=s.scope_id)
              or (ura.scope_type='branch' and r.key='supervisor' and exists(
                select 1 from public.teams t where t.id=s.scope_id and t.organization_id=s.organization_id and t.branch_id=ura.scope_id))
              or (ura.scope_type in ('tenant','organization') and ura.scope_id=m.organization_id)
            ))
            or (s.scope_type='territory' and (
              (ura.scope_type='territory' and ura.scope_id=s.scope_id)
              or (ura.scope_type='branch' and r.key='supervisor' and exists(
                select 1 from public.territories tr where tr.id=s.scope_id and tr.organization_id=s.organization_id and tr.branch_id=ura.scope_id))
              or (ura.scope_type in ('tenant','organization') and ura.scope_id=m.organization_id)
            ))
            or (s.scope_type='user' and (
              s.scope_id=p_user_id
              or (ura.scope_type='user' and ura.scope_id=s.scope_id)
              or (ura.scope_type='branch' and r.key='supervisor' and exists(
                select 1 from public.sales_profiles sp
                left join public.organization_memberships sm on sm.id=sp.membership_id and sm.organization_id=sp.organization_id
                left join public.teams t on t.id=sp.team_id and t.organization_id=sp.organization_id
                left join public.territories tr on tr.id=sp.territory_id and tr.organization_id=sp.organization_id
                where sp.organization_id=s.organization_id and sp.user_id=s.scope_id
                  and coalesce(sm.branch_id,t.branch_id,tr.branch_id)=ura.scope_id))
              or (ura.scope_type='team' and exists(
                select 1 from public.sales_profiles sp where sp.organization_id=s.organization_id
                  and sp.user_id=s.scope_id and sp.team_id=ura.scope_id))
              or (ura.scope_type='territory' and exists(
                select 1 from public.sales_profiles sp where sp.organization_id=s.organization_id
                  and sp.user_id=s.scope_id and sp.territory_id=ura.scope_id))
              or (ura.scope_type in ('tenant','organization') and ura.scope_id=m.organization_id)
            ))
          )
      )
  ), bucketed as (
    select d.*,
      case p_period_grain
        when 'day' then d.period_start
        when 'week' then date_trunc('week',d.period_start)::date
        else date_trunc('month',d.period_start)::date
      end bucket_start,
      case p_period_grain
        when 'day' then d.period_start
        when 'week' then date_trunc('week',d.period_start)::date+6
        else (date_trunc('month',d.period_start)::date+interval '1 month - 1 day')::date
      end bucket_end
    from daily d
  ), aggregated as (
    select b.metric_key,
      greatest(b.bucket_start,p_period_start) period_start,
      least(b.bucket_end,p_period_end) period_end,
      b.scope_type,b.scope_id,
      case when b.aggregation='latest'
        then (array_agg(b.metric_value order by b.period_start desc))[1]
        else sum(b.metric_value)
      end metric_value,
      max(b.source_watermark) source_watermark,
      max(b.calculated_at) calculated_at
    from bucketed b
    group by b.metric_key,b.bucket_start,b.bucket_end,b.scope_type,b.scope_id,b.aggregation
  )
  select a.metric_key,p_period_grain,a.period_start,a.period_end,a.scope_type,a.scope_id,
         a.metric_value,'{}'::jsonb,a.source_watermark,a.calculated_at
  from aggregated a;

  if p_scope_type is not null then
    return query
    select 'outlets.covered'::text,p_period_grain,p_period_start,p_period_end,
           p_scope_type,p_scope_id,count(distinct v.outlet_id)::numeric,
           jsonb_build_object('aggregation','distinct_count','window','selected_period'),
           max(v.updated_at),now()
    from public.smartteam_visits v
    left join public.sales_profiles sp
      on sp.id=v.sales_profile_id and sp.organization_id=v.organization_id
    left join public.organization_memberships m
      on m.id=sp.membership_id and m.organization_id=sp.organization_id
    left join public.teams t on t.id=sp.team_id and t.organization_id=sp.organization_id
    left join public.territories tr on tr.id=sp.territory_id and tr.organization_id=sp.organization_id
    where v.organization_id=p_organization_id
      and v.check_in_at is not null and v.check_out_at is not null
      and v.check_in_at >= (p_period_start::timestamp at time zone v_timezone)
      and v.check_in_at < ((p_period_end+1)::timestamp at time zone v_timezone)
      and (
        (p_scope_type='tenant' and p_scope_id is null)
        or (p_scope_type='branch' and coalesce(v.branch_id,m.branch_id,t.branch_id,tr.branch_id)=p_scope_id)
        or (p_scope_type='team' and coalesce(v.team_id,sp.team_id)=p_scope_id)
        or (p_scope_type='territory' and sp.territory_id=p_scope_id)
        or (p_scope_type='user' and sp.user_id=p_scope_id)
      );
  end if;
end;
$function$;

revoke all on function public.analytics_period_metrics(uuid,uuid,date,date,text,text,uuid)
  from public,anon,authenticated;
grant execute on function public.analytics_period_metrics(uuid,uuid,date,date,text,text,uuid)
  to service_role;

commit;
