from __future__ import annotations

import asyncio
import hashlib
import json
import re
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

import asyncpg

from app.config import get_settings
from app.errors import APIError
from app.services.notification_providers import validate_public_https_endpoint


async def list_notifications(connection: asyncpg.Connection, organization_id: UUID, user_id: UUID, limit: int, unread_only: bool) -> list[dict[str, Any]]:
    rows = await connection.fetch(
        """select id,category,title,body,action_url,metadata,read_at,created_at
           from public.notifications
           where organization_id=$1 and recipient_user_id=$2 and archived_at is null
             and ($3::boolean=false or read_at is null)
           order by created_at desc,id desc limit $4""",
        organization_id,user_id,unread_only,limit,
    )
    return [dict(row) for row in rows]


async def mark_notification_read(connection: asyncpg.Connection, organization_id: UUID, user_id: UUID, notification_id: UUID) -> dict[str, Any]:
    row = await connection.fetchrow(
        """update public.notifications set read_at=coalesce(read_at,now())
           where id=$1 and organization_id=$2 and recipient_user_id=$3 and archived_at is null
           returning id,read_at""",
        notification_id,organization_id,user_id,
    )
    if row is None:
        raise APIError(404,"notification_not_found","The notification does not exist or is not accessible.")
    return dict(row)


async def list_preferences(connection: asyncpg.Connection, organization_id: UUID, user_id: UUID) -> list[dict[str, Any]]:
    rows=await connection.fetch(
        """select event_category,in_app_enabled,email_enabled,push_enabled,quiet_hours,updated_at
           from public.notification_preferences where organization_id=$1 and user_id=$2
           order by event_category""",organization_id,user_id)
    return [dict(row) for row in rows]


async def save_preference(connection: asyncpg.Connection, organization_id: UUID, user_id: UUID, payload: dict[str, Any]) -> dict[str, Any]:
    row=await connection.fetchrow(
        """insert into public.notification_preferences
           (organization_id,user_id,event_category,in_app_enabled,email_enabled,push_enabled,quiet_hours,updated_at)
           values($1,$2,$3,$4,$5,$6,$7::jsonb,now())
           on conflict(organization_id,user_id,event_category) do update set
             in_app_enabled=excluded.in_app_enabled,email_enabled=excluded.email_enabled,
             push_enabled=excluded.push_enabled,quiet_hours=excluded.quiet_hours,updated_at=now()
           returning event_category,in_app_enabled,email_enabled,push_enabled,quiet_hours,updated_at""",
        organization_id,user_id,payload["event_category"],payload.get("in_app_enabled",True),
        payload.get("email_enabled",False),payload.get("push_enabled",False),
        json.dumps(payload.get("quiet_hours",{})),
    )
    return dict(row)



def _localize_schedule_time(local_date: date, local_time, zone) -> datetime:
    naive=datetime.combine(local_date,local_time)
    for minute_shift in range(181):
        wall_time=naive+timedelta(minutes=minute_shift)
        valid=[]
        for fold in (0,1):
            candidate=wall_time.replace(tzinfo=zone,fold=fold)
            round_trip=candidate.astimezone(UTC).astimezone(zone).replace(tzinfo=None)
            if round_trip==wall_time and all(candidate.astimezone(UTC)!=item.astimezone(UTC) for item in valid):
                valid.append(candidate)
        if valid:
            return min(valid,key=lambda item:item.astimezone(UTC))
    raise APIError(422,"schedule_local_time_invalid","The selected local time cannot be resolved in this timezone.")


def calculate_scheduled_next_run(payload: dict[str, Any]) -> datetime:
    from calendar import monthrange
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    kind=payload["schedule_kind"]
    try:
        zone=ZoneInfo(payload["timezone"])
    except (ZoneInfoNotFoundError,ValueError) as exc:
        raise APIError(422,"schedule_timezone_invalid","A valid IANA timezone is required.") from exc
    now=datetime.now(UTC)
    if kind=="once":
        value=payload.get("next_run_at")
        if value is None or value.tzinfo is None or value.utcoffset() is None or value<=now:
            raise APIError(422,"scheduled_once_time_invalid","One-time schedules require a future timezone-aware next_run_at.")
        return value.astimezone(UTC)
    if kind=="interval":
        return now+timedelta(seconds=int(payload["interval_seconds"]))

    local_now=now.astimezone(zone)
    local_time=payload.get("local_time")
    if local_time is None:
        raise APIError(422,"schedule_local_time_required","Calendar schedules require a local time.")
    if kind=="daily":
        candidate_date=local_now.date()
        candidate=_localize_schedule_time(candidate_date,local_time,zone)
        if candidate.astimezone(UTC)<=now:
            candidate=_localize_schedule_time(candidate_date+timedelta(days=1),local_time,zone)
    elif kind=="weekly":
        target=int(payload["day_of_week"])
        current=(local_now.weekday()+1)%7
        candidate_date=local_now.date()+timedelta(days=(target-current)%7)
        candidate=_localize_schedule_time(candidate_date,local_time,zone)
        if candidate.astimezone(UTC)<=now:
            candidate=_localize_schedule_time(candidate_date+timedelta(days=7),local_time,zone)
    elif kind=="monthly":
        target=int(payload["day_of_month"])
        candidate_date=date(local_now.year,local_now.month,min(target,monthrange(local_now.year,local_now.month)[1]))
        candidate=_localize_schedule_time(candidate_date,local_time,zone)
        if candidate.astimezone(UTC)<=now:
            year=local_now.year+(1 if local_now.month==12 else 0)
            month=1 if local_now.month==12 else local_now.month+1
            candidate_date=date(year,month,min(target,monthrange(year,month)[1]))
            candidate=_localize_schedule_time(candidate_date,local_time,zone)
    else:
        raise APIError(422,"schedule_kind_invalid","Unsupported schedule kind.")
    return candidate.astimezone(UTC)

async def get_workflow_definition(connection: asyncpg.Connection, organization_id: UUID,
    workflow_id: UUID) -> dict[str, Any]:
    row=await connection.fetchrow(
        """select id,workflow_key,version,name,description,trigger_type,trigger_config,
                  definition,status,created_by,updated_by,created_at,updated_at
           from public.workflow_definitions where id=$1 and organization_id=$2""",
        workflow_id,organization_id)
    if row is None: raise APIError(404,"workflow_not_found","Workflow definition was not found.")
    return dict(row)


async def list_workflow_definitions(connection: asyncpg.Connection, organization_id: UUID, limit: int) -> list[dict[str, Any]]:
    rows=await connection.fetch(
        """select id,workflow_key,version,name,description,trigger_type,trigger_config,status,created_at,updated_at
           from public.workflow_definitions where organization_id=$1 and status<>'archived'
           order by workflow_key,version desc limit $2""",organization_id,limit)
    return [dict(row) for row in rows]


async def list_workflow_runs(connection: asyncpg.Connection, organization_id: UUID, user_id: UUID, limit: int) -> list[dict[str, Any]]:
    rows=await connection.fetch(
        """select r.id,r.definition_id,d.workflow_key,d.name,r.status,r.current_step_key,
                  r.attempt_count,r.created_at,r.updated_at,r.completed_at,r.last_error_code
           from public.workflow_runs r join public.workflow_definitions d on d.id=r.definition_id
           where r.organization_id=$1 and (r.actor_user_id=$2 or exists(
             select 1 from public.user_role_assignments a
             where a.user_id=$2 and a.membership_id is not null and a.revoked_at is null
               and a.starts_at<=now() and (a.expires_at is null or a.expires_at>now())
               and a.scope_type in ('tenant','platform')))
           order by r.created_at desc limit $3""",organization_id,user_id,limit)
    return [dict(row) for row in rows]


async def create_workflow_run(connection: asyncpg.Connection, organization_id: UUID, user_id: UUID, workflow_id: UUID, payload: dict[str, Any], correlation_id: str | None) -> dict[str, Any]:
    async with connection.transaction():
        definition=await connection.fetchrow(
            """select id,version,definition from public.workflow_definitions
               where id=$1 and organization_id=$2 and status='active' for share""",workflow_id,organization_id)
        if definition is None:
            raise APIError(404,"workflow_not_found","The active workflow definition was not found.")
        row=await connection.fetchrow(
            """insert into public.workflow_runs
               (organization_id,definition_id,definition_version,actor_user_id,idempotency_key,input,correlation_id)
               values($1,$2,$3,$4,$5,$6::jsonb,$7)
               on conflict(organization_id,idempotency_key) do nothing
               returning id,status,definition_id,definition_version,created_at""",
            organization_id,workflow_id,definition["version"],user_id,payload["idempotency_key"],
            json.dumps(payload.get("input",{})),correlation_id)
        if row is None:
            row=await connection.fetchrow(
                """select id,status,definition_id,definition_version,created_at
                   from public.workflow_runs where organization_id=$1 and idempotency_key=$2""",
                organization_id,payload["idempotency_key"])
            return {**dict(row),"deduplicated":True}
        steps=definition["definition"].get("steps",[])
        if not isinstance(steps,list) or len(steps)>100:
            raise APIError(422,"invalid_workflow_definition","Workflow definition must contain at most 100 steps.")
        for index,step in enumerate(steps):
            if not isinstance(step,dict) or not isinstance(step.get("key"),str) or step.get("type") not in {"action","condition","approval","delay","event"}:
                raise APIError(422,"invalid_workflow_step","Each workflow step requires a key and supported type.")
            await connection.execute(
                """insert into public.workflow_steps(run_id,organization_id,step_key,step_order,step_type,input)
                   values($1,$2,$3,$4,$5,$6::jsonb)""",
                row["id"],organization_id,step["key"],index,step["type"],json.dumps(step))
        return {**dict(row),"deduplicated":False}


async def cancel_workflow_run(connection: asyncpg.Connection, organization_id: UUID, user_id: UUID, run_id: UUID) -> dict[str, Any]:
    row=await connection.fetchrow(
        """update public.workflow_runs set status='cancelled',cancelled_at=now(),updated_at=now()
           where id=$1 and organization_id=$2 and actor_user_id=$3
             and status in ('queued','retrying','waiting_approval')
           returning id,status,cancelled_at""",run_id,organization_id,user_id)
    if row is None:
        raise APIError(404,"workflow_run_not_cancellable","The run is not cancellable or is not owned by this user.")
    await connection.execute(
        """update public.workflow_steps set status='cancelled',updated_at=now()
           where run_id=$1 and organization_id=$2 and status in ('pending','waiting_approval')""",run_id,organization_id)
    return dict(row)


async def list_approvals(connection: asyncpg.Connection, organization_id: UUID, user_id: UUID, limit: int) -> list[dict[str, Any]]:
    rows=await connection.fetch(
        """select id,resource_type,resource_id,workflow_run_id,requested_by,assigned_to,status,
                  request_payload,decision_payload,decided_by,decided_at,expires_at,created_at
           from public.approval_records where organization_id=$1
             and (requested_by=$2 or assigned_to=$2 or decided_by=$2)
           order by created_at desc limit $3""",organization_id,user_id,limit)
    return [dict(row) for row in rows]


async def decide_approval(connection: asyncpg.Connection, organization_id: UUID, user_id: UUID, approval_id: UUID, decision: str, note: str | None, correlation_id: str | None = None) -> dict[str, Any]:
    if decision not in {"approved","rejected"}:
        raise APIError(422,"invalid_approval_decision","Decision must be approved or rejected.")
    if not isinstance(note,str) or len(note.strip())<3:
        raise APIError(422,"approval_reason_required","A meaningful decision reason is required.")
    note=note.strip()
    async with connection.transaction():
        row=await connection.fetchrow(
            """update public.approval_records set status=$4,decision_payload=$5::jsonb,
                 decided_by=$3,decided_at=now(),updated_at=now()
               where id=$1 and organization_id=$2 and status='pending'
                 and requested_by<>$3 and (assigned_to is null or assigned_to=$3)
                 and (expires_at is null or expires_at>now())
               returning id,status,decided_by,decided_at,workflow_run_id,requested_by""",
            approval_id,organization_id,user_id,decision,json.dumps({"reason":note} if note else {}))
        if row is None:
            raise APIError(404,"approval_not_actionable","Approval is unavailable, expired, self-requested or assigned to another approver.")
        await connection.execute(
            """insert into public.approval_decision_history(organization_id,approval_id,actor_user_id,
                 action,from_status,to_status,reason,correlation_id)
               values($1,$2,$3,$4,'pending',$4,$5,$6)""",
            organization_id,approval_id,user_id,decision,note,correlation_id)
        if row["workflow_run_id"] is not None:
            await connection.execute(
                """update public.workflow_steps set status=case when $2='approved' then 'completed' else 'failed' end,
                     completed_at=now(),updated_at=now()
                   where run_id=$1 and step_type='approval' and status='waiting_approval'""",
                row["workflow_run_id"],decision)
            await connection.execute(
                """update public.workflow_runs set status=case when $2='approved' then 'queued' else 'failed' end,
                     available_at=now(),updated_at=now(),lease_owner=null,lease_expires_at=null,
                     last_error_code=case when $2='rejected' then 'approval_rejected' else null end,
                     last_error_message=case when $2='rejected' then $3 else null end
                   where id=$1 and organization_id=$4 and status='waiting_approval'""",
                row["workflow_run_id"],decision,note,organization_id)
        return dict(row)


async def create_workflow_definition(connection:asyncpg.Connection,organization_id:UUID,user_id:UUID,payload:dict[str,Any])->dict[str,Any]:
    definition=payload["definition"]
    steps=definition.get("steps")
    if not isinstance(steps,list) or not 1<=len(steps)<=100:
        raise APIError(422,"invalid_workflow_definition","A workflow must define between 1 and 100 steps.")
    seen=set()
    from jsonschema import Draft202012Validator
    for step in steps:
        if not isinstance(step,dict) or not isinstance(step.get("key"),str) or step.get("type") not in {"action","condition","approval","delay","event"}:
            raise APIError(422,"invalid_workflow_step","Each step requires a unique key and supported type.")
        if step["key"] in seen: raise APIError(422,"duplicate_workflow_step","Workflow step keys must be unique.")
        seen.add(step["key"])
        if step["type"]=="action":
            action=step.get("action")
            registry=await connection.fetchrow("select version,input_schema,enabled from public.workflow_action_registry where action_key=$1",action)
            if registry is None or not registry["enabled"]:
                raise APIError(422,"workflow_action_not_registered","The selected action is not enabled in the server registry.")
            errors=list(Draft202012Validator(registry["input_schema"]).iter_errors(step.get("input",{})))
            if errors: raise APIError(422,"workflow_action_input_invalid",errors[0].message[:300])
            step["action_version"]=registry["version"]
        if step["type"]=="delay":
            seconds=step.get("delay_seconds",0)
            if not isinstance(seconds,int) or not 0<=seconds<=2592000:
                raise APIError(422,"workflow_delay_out_of_range","Delay must be between 0 and 30 days.")
        if step["type"]=="event":
            event_type=step.get("event_type")
            if not isinstance(event_type,str) or not event_type or len(event_type)>120:
                raise APIError(422,"workflow_event_type_required","Event steps require a valid event_type.")
    if payload["trigger_type"]=="event":
        event_type=payload.get("trigger_config",{}).get("event_type")
        if not isinstance(event_type,str) or not event_type or len(event_type)>120:
            raise APIError(422,"workflow_trigger_event_required","Event-triggered workflows require trigger_config.event_type.")
    row=await connection.fetchrow(
        """with next_version as (
             select coalesce(max(version),0)+1 version from public.workflow_definitions
             where organization_id=$1 and workflow_key=$2
           )
           insert into public.workflow_definitions
             (organization_id,workflow_key,version,name,description,trigger_type,trigger_config,definition,status,created_by,updated_by)
           select $1,$2,next_version.version,$3,$4,$5,$6::jsonb,$7::jsonb,'draft',$8,$8 from next_version
           returning id,workflow_key,version,name,description,trigger_type,trigger_config,status,created_at,updated_at""",
        organization_id,payload["workflow_key"],payload["name"],payload.get("description"),
        payload["trigger_type"],json.dumps(payload.get("trigger_config",{})),json.dumps(definition),user_id)
    return dict(row)


async def update_workflow_definition_status(connection:asyncpg.Connection,organization_id:UUID,user_id:UUID,workflow_id:UUID,status:str)->dict[str,Any]:
    if status not in {"active","paused","archived"}:
        raise APIError(422,"invalid_workflow_status","Workflow status must be active, paused or archived.")
    row=await connection.fetchrow(
        """update public.workflow_definitions set status=$4,updated_by=$3,updated_at=now()
           where id=$1 and organization_id=$2 and status<>'archived'
           returning id,workflow_key,version,name,status,updated_at""",
        workflow_id,organization_id,user_id,status)
    if row is None: raise APIError(404,"workflow_not_found","Workflow definition was not found.")
    return dict(row)


async def list_scheduled_jobs(connection:asyncpg.Connection,organization_id:UUID,limit:int)->list[dict[str,Any]]:
    rows=await connection.fetch(
        """select id,job_key,job_type,schedule_kind,timezone,local_time,interval_seconds,day_of_week,day_of_month,
                  next_run_at,retry_at,enabled,parameters,attempt_count,max_attempts,last_run_at,last_status,last_error_code,created_at,updated_at
           from public.scheduled_jobs where organization_id=$1 and archived_at is null order by next_run_at,id limit $2""",organization_id,limit)
    return [dict(row) for row in rows]


async def create_scheduled_job(connection:asyncpg.Connection,organization_id:UUID,user_id:UUID,payload:dict[str,Any])->dict[str,Any]:
    from zoneinfo import ZoneInfo,ZoneInfoNotFoundError
    try: ZoneInfo(payload["timezone"])
    except ZoneInfoNotFoundError as exc: raise APIError(422,"invalid_timezone","A valid IANA timezone is required.") from exc
    params=payload.get("parameters",{})
    if payload["job_type"]=="workflow.trigger":
        workflow_id=params.get("workflow_id")
        try: workflow_uuid=UUID(str(workflow_id))
        except (ValueError,TypeError) as exc: raise APIError(422,"workflow_id_required","workflow.trigger requires a valid workflow_id.") from exc
        exists=await connection.fetchval("select exists(select 1 from public.workflow_definitions where id=$1 and organization_id=$2 and status='active')",workflow_uuid,organization_id)
        if not exists: raise APIError(422,"workflow_not_active","Scheduled workflow must reference an active definition in this tenant.")
    elif payload["job_type"]=="notification.create":
        try: recipient=UUID(str(params.get("recipient_user_id")))
        except (ValueError,TypeError) as exc: raise APIError(422,"recipient_required","notification.create requires recipient_user_id.") from exc
        member=await connection.fetchval("select exists(select 1 from public.organization_memberships where organization_id=$1 and user_id=$2 and status='active')",organization_id,recipient)
        if not member: raise APIError(422,"recipient_not_in_tenant","Notification recipient must be an active tenant member.")
        if not isinstance(params.get("title"),str) or not params["title"].strip(): raise APIError(422,"notification_title_required","Notification title is required.")
    else:
        raise APIError(422,"scheduled_job_type_not_allowed","Only workflow.trigger and notification.create are currently registered.")
    row=await connection.fetchrow(
        """insert into public.scheduled_jobs
           (organization_id,job_key,job_type,schedule_kind,timezone,local_time,interval_seconds,day_of_week,day_of_month,
            next_run_at,parameters,max_attempts,created_by)
           values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11::jsonb,$12,$13)
           returning id,job_key,job_type,schedule_kind,timezone,next_run_at,enabled,parameters,created_at""",
        organization_id,payload["job_key"],payload["job_type"],payload["schedule_kind"],payload["timezone"],
        payload.get("local_time"),payload.get("interval_seconds"),payload.get("day_of_week"),payload.get("day_of_month"),
        calculate_scheduled_next_run(payload),json.dumps(params),payload.get("max_attempts",8),user_id)
    return dict(row)


async def set_scheduled_job_enabled(connection:asyncpg.Connection,organization_id:UUID,job_id:UUID,enabled:bool,user_id:UUID|None=None)->dict[str,Any]:
    row=await connection.fetchrow(
        """update public.scheduled_jobs set enabled=$3,lease_owner=null,lease_expires_at=null,
             retry_at=null,attempt_count=case when $3 then 0 else attempt_count end,
             updated_by=$4,updated_at=now()
           where id=$1 and organization_id=$2 and archived_at is null returning id,enabled,updated_at""",job_id,organization_id,enabled,user_id)
    if row is None: raise APIError(404,"scheduled_job_not_found","Scheduled job was not found.")
    return dict(row)


async def mark_all_notifications_read(connection:asyncpg.Connection,organization_id:UUID,user_id:UUID)->dict[str,int]:
    row=await connection.fetchrow(
        """with updated as (
             update public.notifications set read_at=coalesce(read_at,now())
             where organization_id=$1 and recipient_user_id=$2 and archived_at is null and read_at is null
             returning id
           ) select count(*)::int as updated_count from updated""",organization_id,user_id)
    return {"updated_count":row["updated_count"]}


async def create_notification(connection: asyncpg.Connection, organization_id: UUID,
    recipient_user_id: UUID, category: str, title: str, body: str = "",
    action_url: str | None = None, metadata: dict[str, Any] | None = None) -> UUID | None:
    from urllib.parse import urlsplit
    if action_url:
        parsed=urlsplit(action_url)
        if parsed.scheme or parsed.netloc or not action_url.startswith("/") or action_url.startswith("//"):
            raise APIError(422,"notification_action_url_invalid","Notification action URLs must be relative application paths.")
    member=await connection.fetchval(
        "select exists(select 1 from public.organization_memberships where organization_id=$1 and user_id=$2 and status='active')",
        organization_id,recipient_user_id)
    if not member:
        raise APIError(422,"notification_recipient_not_in_tenant","The recipient must be an active member of this organization.")
    preference=await connection.fetchrow(
        """select in_app_enabled,email_enabled,push_enabled from public.notification_preferences
           where organization_id=$1 and user_id=$2 and event_category=$3""",
        organization_id,recipient_user_id,category)
    channels={"in_app":True,"email":False,"push":False}
    if preference:
        channels={"in_app":preference["in_app_enabled"],"email":preference["email_enabled"],"push":preference["push_enabled"]}
    email_provider=get_settings().notification_email_provider
    if not any(channels.values()):
        return None
    async with connection.transaction():
        notification_id=await connection.fetchval(
            """insert into public.notifications(organization_id,recipient_user_id,category,title,body,action_url,metadata)
               values($1,$2,$3,$4,$5,$6,$7::jsonb) returning id""",
            organization_id,recipient_user_id,category,title,body,action_url,json.dumps(metadata or {}))
        if channels["in_app"]:
            await connection.execute(
                """insert into public.notification_deliveries(organization_id,notification_id,channel,status,
                     provider_key,payload,idempotency_key,sent_at,updated_at)
                   values($1,$2,'in_app','sent','in_app',$3::jsonb,$4,now(),now())
                   on conflict(notification_id,channel) do nothing""",
                organization_id,notification_id,json.dumps({"title":title,"body":body}),
                f"notification:{notification_id}:in_app")
        for channel,provider in (("email",email_provider),("push","web_push")):
            if channels[channel]:
                provider_enabled=await connection.fetchval(
                    "select enabled from public.notification_provider_configs where provider_key=$1",
                    provider,
                )
                await connection.execute(
                    """insert into public.notification_deliveries(organization_id,notification_id,channel,status,
                         provider_key,payload,idempotency_key,last_error_code,updated_at)
                       values($1,$2,$3,$4,$5,$6::jsonb,$7,$8,now())
                       on conflict(notification_id,channel) do nothing""",
                    organization_id,notification_id,channel,"queued" if provider_enabled else "skipped",provider,
                    json.dumps({"title":title,"body":body,"action_url":action_url,"metadata":metadata or {}}),
                    f"notification:{notification_id}:{channel}",
                    None if provider_enabled else "notification_provider_disabled")
    return notification_id


async def get_workflow_run(connection: asyncpg.Connection, organization_id: UUID,
    user_id: UUID, run_id: UUID) -> dict[str, Any]:
    run=await connection.fetchrow(
        """select r.*,d.workflow_key,d.name,d.version as current_definition_version
           from public.workflow_runs r join public.workflow_definitions d on d.id=r.definition_id
           where r.id=$1 and r.organization_id=$2 and (r.actor_user_id=$3 or exists(
             select 1 from public.user_role_assignments a where a.user_id=$3 and a.membership_id is not null
               and a.revoked_at is null and a.starts_at<=now() and (a.expires_at is null or a.expires_at>now())
               and a.scope_type in ('tenant','platform')))""",run_id,organization_id,user_id)
    if run is None:
        raise APIError(404,"workflow_run_not_found","The workflow run is not available in this tenant scope.")
    steps=await connection.fetch(
        """select id,step_key,step_order,step_type,status,input,output,attempt_count,max_attempts,
                  started_at,completed_at,retry_at,last_error_code,last_error_message
           from public.workflow_steps where run_id=$1 and organization_id=$2 order by step_order""",
        run_id,organization_id)
    return {"run":dict(run),"steps":[dict(row) for row in steps]}


async def update_workflow_definition(connection: asyncpg.Connection, organization_id: UUID,
    user_id: UUID, workflow_id: UUID, payload: dict[str, Any]) -> dict[str, Any]:
    definition=payload["definition"]
    steps=definition.get("steps")
    if not isinstance(steps,list) or not 1<=len(steps)<=100:
        raise APIError(422,"invalid_workflow_definition","A workflow must define between 1 and 100 steps.")
    seen=set()
    for step in steps:
        if not isinstance(step,dict) or not isinstance(step.get("key"),str) or step.get("type") not in {"action","condition","approval","delay","event"}:
            raise APIError(422,"invalid_workflow_step","Each workflow step requires a unique key and supported type.")
        if step["key"] in seen:
            raise APIError(422,"duplicate_workflow_step","Workflow step keys must be unique.")
        seen.add(step["key"])
        if step["type"]=="action":
            action=step.get("action")
            registry=await connection.fetchrow("select version,input_schema,enabled from public.workflow_action_registry where action_key=$1",action)
            if registry is None or not registry["enabled"]:
                raise APIError(422,"workflow_action_not_registered","The selected action is not enabled in the server registry.")
            from jsonschema import Draft202012Validator
            input_data=step.get("input",{})
            errors=list(Draft202012Validator(registry["input_schema"]).iter_errors(input_data))
            if errors:
                raise APIError(422,"workflow_action_input_invalid",errors[0].message[:300])
            step["action_version"]=registry["version"]
        elif step["type"]=="event":
            event_type=step.get("event_type")
            if not isinstance(event_type,str) or not event_type or len(event_type)>120:
                raise APIError(422,"workflow_event_type_required","Event steps require a valid event_type.")
    row=await connection.fetchrow(
        """update public.workflow_definitions set name=$4,description=$5,trigger_type=$6,
             trigger_config=$7::jsonb,definition=$8::jsonb,updated_by=$3,updated_at=now()
           where id=$1 and organization_id=$2 and status='draft'
           returning id,workflow_key,version,name,description,trigger_type,trigger_config,definition,status,updated_at""",
        workflow_id,organization_id,user_id,payload["name"],payload.get("description"),
        payload["trigger_type"],json.dumps(payload.get("trigger_config",{})),json.dumps(definition))
    if row is None:
        raise APIError(409,"workflow_definition_not_editable","Only a draft workflow version can be edited.")
    return dict(row)


async def list_workflow_action_registry(connection: asyncpg.Connection) -> list[dict[str, Any]]:
    rows=await connection.fetch(
        """select action_key,version,description,required_permission,input_schema,output_schema
           from public.workflow_action_registry where enabled order by action_key""")
    return [dict(row) for row in rows]


async def update_scheduled_job(connection: asyncpg.Connection, organization_id: UUID,
    user_id: UUID, job_id: UUID, payload: dict[str, Any]) -> dict[str, Any]:
    from zoneinfo import ZoneInfo,ZoneInfoNotFoundError
    try:
        ZoneInfo(payload["timezone"])
    except ZoneInfoNotFoundError as exc:
        raise APIError(422,"invalid_timezone","A valid IANA timezone is required.") from exc
    if payload["schedule_kind"]=="interval" and not payload.get("interval_seconds"):
        raise APIError(422,"interval_seconds_required","Interval schedules require interval_seconds.")
    if payload["schedule_kind"] in {"daily","weekly","monthly"} and payload.get("local_time") is None:
        raise APIError(422,"local_time_required","Calendar schedules require local_time.")
    if payload["schedule_kind"]=="weekly" and payload.get("day_of_week") is None:
        raise APIError(422,"day_of_week_required","Weekly schedules require day_of_week.")
    if payload["schedule_kind"]=="monthly" and payload.get("day_of_month") is None:
        raise APIError(422,"day_of_month_required","Monthly schedules require day_of_month.")
    existing=await connection.fetchrow("select job_type from public.scheduled_jobs where id=$1 and organization_id=$2 and archived_at is null",job_id,organization_id)
    if existing is None: raise APIError(404,"scheduled_job_not_found","The scheduled job is not available.")
    params=payload.get("parameters",{})
    if existing["job_type"]=="workflow.trigger":
        try: workflow_uuid=UUID(str(params.get("workflow_id")))
        except (ValueError,TypeError) as exc: raise APIError(422,"workflow_id_required","workflow.trigger requires a valid workflow_id.") from exc
        active=await connection.fetchval("select exists(select 1 from public.workflow_definitions where id=$1 and organization_id=$2 and status='active')",workflow_uuid,organization_id)
        if not active: raise APIError(422,"workflow_not_active","Scheduled workflow must reference an active definition in this tenant.")
    elif existing["job_type"]=="notification.create":
        try: recipient=UUID(str(params.get("recipient_user_id")))
        except (ValueError,TypeError) as exc: raise APIError(422,"recipient_required","notification.create requires recipient_user_id.") from exc
        member=await connection.fetchval("select exists(select 1 from public.organization_memberships where organization_id=$1 and user_id=$2 and status='active')",organization_id,recipient)
        if not member or not isinstance(params.get("title"),str) or not params["title"].strip():
            raise APIError(422,"notification_parameters_invalid","Notification job requires an active tenant recipient and title.")
    row=await connection.fetchrow(
        """update public.scheduled_jobs set job_key=$3,schedule_kind=$4,timezone=$5,local_time=$6,
             interval_seconds=$7,day_of_week=$8,day_of_month=$9,next_run_at=$10,parameters=$11::jsonb,
             max_attempts=$12,updated_by=$13,retry_at=null,attempt_count=0,last_error_code=null,
             last_error_message=null,updated_at=now()
           where id=$1 and organization_id=$2 and archived_at is null
           returning id,job_key,job_type,schedule_kind,timezone,local_time,interval_seconds,day_of_week,
             day_of_month,next_run_at,enabled,parameters,max_attempts,updated_at""",
        job_id,organization_id,payload["job_key"],payload["schedule_kind"],payload["timezone"],
        payload.get("local_time"),payload.get("interval_seconds"),payload.get("day_of_week"),
        payload.get("day_of_month"),calculate_scheduled_next_run(payload),json.dumps(payload.get("parameters",{})),
        payload.get("max_attempts",8),user_id)
    if row is None:
        raise APIError(404,"scheduled_job_not_found","The scheduled job is not available.")
    return dict(row)


async def archive_scheduled_job(connection: asyncpg.Connection, organization_id: UUID,
    job_id: UUID, user_id: UUID) -> dict[str, Any]:
    row=await connection.fetchrow(
        """update public.scheduled_jobs set enabled=false,archived_at=now(),updated_by=$3,
             lease_owner=null,lease_expires_at=null,updated_at=now()
           where id=$1 and organization_id=$2 and archived_at is null returning id,archived_at""",
        job_id,organization_id,user_id)
    if row is None:
        raise APIError(404,"scheduled_job_not_found","The scheduled job is not available.")
    return dict(row)


async def run_scheduled_job_now(connection: asyncpg.Connection, organization_id: UUID,
    job_id: UUID, user_id: UUID) -> dict[str, Any]:
    row=await connection.fetchrow(
        """update public.scheduled_jobs set enabled=true,next_run_at=coalesce(manual_run_requested_at,now()),retry_at=null,
             manual_run_requested_at=coalesce(manual_run_requested_at,now()),updated_by=$3,updated_at=now()
           where id=$1 and organization_id=$2 and archived_at is null returning id,next_run_at,enabled""",
        job_id,organization_id,user_id)
    if row is None:
        raise APIError(404,"scheduled_job_not_found","The scheduled job is not available.")
    return dict(row)


async def list_scheduled_job_executions(connection: asyncpg.Connection, organization_id: UUID,
    job_id: UUID, limit: int) -> list[dict[str, Any]]:
    rows=await connection.fetch(
        """select id,idempotency_key,status,attempt_count,started_at,completed_at,result,
                  error_code,error_message,worker_id,correlation_id
           from public.scheduled_job_executions where organization_id=$1 and scheduled_job_id=$2
           order by started_at desc limit $3""",organization_id,job_id,limit)
    return [dict(row) for row in rows]


async def approval_detail(connection: asyncpg.Connection, organization_id: UUID,
    user_id: UUID, approval_id: UUID) -> dict[str, Any]:
    row=await connection.fetchrow(
        """select * from public.approval_records where id=$1 and organization_id=$2
           and (requested_by=$3 or assigned_to=$3 or decided_by=$3)""",approval_id,organization_id,user_id)
    if row is None:
        raise APIError(404,"approval_not_found","The approval is not available in this user scope.")
    history=await connection.fetch(
        """select id,actor_user_id,action,from_status,to_status,reason,delegated_to,correlation_id,created_at
           from public.approval_decision_history where organization_id=$1 and approval_id=$2 order by created_at""",
        organization_id,approval_id)
    return {"approval":dict(row),"history":[dict(item) for item in history]}


async def delegate_approval(connection: asyncpg.Connection, organization_id: UUID,
    actor_user_id: UUID, approval_id: UUID, delegate_user_id: UUID, reason: str,
    correlation_id: str | None = None) -> dict[str, Any]:
    async with connection.transaction():
        member=await connection.fetchval(
            "select exists(select 1 from public.organization_memberships where organization_id=$1 and user_id=$2 and status='active')",
            organization_id,delegate_user_id)
        if not member or delegate_user_id==actor_user_id:
            raise APIError(422,"approval_delegate_invalid","Delegate must be a different active member of this organization.")
        row=await connection.fetchrow(
            """update public.approval_records set assigned_to=$4,delegated_from=$3,updated_at=now()
               where id=$1 and organization_id=$2 and status in ('pending','revision_requested')
                 and (assigned_to=$3 or assigned_to is null) and requested_by<>$3
               returning id,status,assigned_to,requested_by""",
            approval_id,organization_id,actor_user_id,delegate_user_id)
        if row is None:
            raise APIError(409,"approval_not_delegatable","The approval is not pending or is not assigned to the current user.")
        await connection.execute(
            """insert into public.approval_decision_history(organization_id,approval_id,actor_user_id,action,
                 from_status,to_status,reason,delegated_to,correlation_id)
               values($1,$2,$3,'delegated',$4,$4,$5,$6,$7)""",
            organization_id,approval_id,actor_user_id,row["status"],reason,delegate_user_id,correlation_id)
        return dict(row)


async def request_approval_revision(connection: asyncpg.Connection, organization_id: UUID,
    actor_user_id: UUID, approval_id: UUID, reason: str, correlation_id: str | None = None) -> dict[str, Any]:
    async with connection.transaction():
        row=await connection.fetchrow(
            """update public.approval_records set status='revision_requested',decision_payload=$4::jsonb,
                 decided_by=$3,decided_at=now(),revision_count=revision_count+1,updated_at=now()
               where id=$1 and organization_id=$2 and status='pending' and requested_by<>$3
                 and (assigned_to is null or assigned_to=$3) and (expires_at is null or expires_at>now())
               returning id,status,workflow_run_id,requested_by""",
            approval_id,organization_id,actor_user_id,json.dumps({"reason":reason}))
        if row is None:
            raise APIError(404,"approval_not_actionable","Approval is unavailable, expired, self-requested or assigned to another approver.")
        await connection.execute(
            """insert into public.approval_decision_history(organization_id,approval_id,actor_user_id,action,
                 from_status,to_status,reason,correlation_id)
               values($1,$2,$3,'revision_requested','pending','revision_requested',$4,$5)""",
            organization_id,approval_id,actor_user_id,reason,correlation_id)
        return dict(row)


async def resubmit_approval(connection: asyncpg.Connection, organization_id: UUID,
    actor_user_id: UUID, approval_id: UUID, request_payload: dict[str, Any],
    correlation_id: str | None = None) -> dict[str, Any]:
    async with connection.transaction():
        row=await connection.fetchrow(
            """update public.approval_records set status='pending',request_payload=$4::jsonb,
                 decision_payload=null,decided_by=null,decided_at=null,updated_at=now()
               where id=$1 and organization_id=$2 and requested_by=$3 and status='revision_requested'
               returning id,status,assigned_to""",
            approval_id,organization_id,actor_user_id,json.dumps(request_payload))
        if row is None:
            raise APIError(409,"approval_not_resubmittable","Only the requester can resubmit a revision-requested approval.")
        await connection.execute(
            """insert into public.approval_decision_history(organization_id,approval_id,actor_user_id,action,
                 from_status,to_status,reason,correlation_id)
               values($1,$2,$3,'resubmitted','revision_requested','pending','Requester resubmitted revised details',$4)""",
            organization_id,approval_id,actor_user_id,correlation_id)
        return dict(row)


def _safe_dead_letter_value(value: Any, depth: int = 0) -> Any:
    if depth > 6: return "[depth-limited]"
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            lowered = str(key).lower()
            if any(part in lowered for part in ("password","secret","token","authorization","cookie","credential","private_key","p256dh","auth_secret")):
                continue
            result[str(key)[:120]] = _safe_dead_letter_value(item, depth + 1)
        return result
    if isinstance(value, list):
        return [_safe_dead_letter_value(item, depth + 1) for item in value[:50]]
    if isinstance(value, str):
        text = value[:1000]
        for marker in ("Bearer ", "password=", "secret=", "token=", "api_key="):
            index = text.lower().find(marker.lower())
            if index >= 0:
                end = text.find(" ", index + len(marker))
                if end < 0: end = len(text)
                text = text[:index + len(marker)] + "[redacted]" + text[end:]
        return text
    if isinstance(value, int | float | bool) or value is None: return value
    return str(value)[:500]


async def list_dead_letters(connection: asyncpg.Connection, organization_id: UUID, limit: int) -> list[dict[str, Any]]:
    events=await connection.fetch(
        """select id,'event'::text as resource_type,event_type as title,aggregate_type,aggregate_id,
             attempts as retry_count,max_attempts,last_error_code as error_code,last_error_message as error_message,
             correlation_id,payload,occurred_at as failed_at,resolved_at
           from public.event_outbox where organization_id=$1 and dead_lettered_at is not null
             and resolved_at is null order by dead_lettered_at desc limit $2""",organization_id,limit)
    runs=await connection.fetch(
        """select id,'workflow_run'::text as resource_type,d.name as title,d.workflow_key as aggregate_type,
             id as aggregate_id,attempt_count as retry_count,max_attempts,last_error_code as error_code,
             last_error_message as error_message,correlation_id,input as payload,updated_at as failed_at,resolved_at
           from public.workflow_runs r join public.workflow_definitions d on d.id=r.definition_id
           where r.organization_id=$1 and r.status='dead_lettered' and r.resolved_at is null
           order by r.updated_at desc limit $2""",organization_id,limit)
    jobs=await connection.fetch(
        """select e.id,'scheduled_job'::text as resource_type,j.job_key as title,j.job_type as aggregate_type,
             j.id as aggregate_id,e.attempt_count as retry_count,j.max_attempts,e.error_code,
             e.error_message,e.correlation_id,e.error_details as payload,e.started_at as failed_at,e.resolved_at
           from public.scheduled_job_executions e join public.scheduled_jobs j on j.id=e.scheduled_job_id
           where e.organization_id=$1 and e.status='dead_lettered' and e.resolved_at is null
           order by e.started_at desc limit $2""",organization_id,limit)
    result=[dict(row) for row in sorted([*events,*runs,*jobs],key=lambda x:x["failed_at"],reverse=True)[:limit]]
    for item in result:
        item["payload"]=_safe_dead_letter_value(item.get("payload") or {})
        item["error_message"]=_safe_dead_letter_value(item.get("error_message") or "")
    return result


async def get_dead_letter_history(
    connection: asyncpg.Connection, organization_id: UUID, resource_type: str, resource_id: UUID, limit: int = 50
) -> dict[str, Any]:
    resource: dict[str, Any] | None = None
    steps: list[dict[str, Any]] = []
    executions: list[dict[str, Any]] = []

    if resource_type == "event":
        row = await connection.fetchrow(
            """select id,event_type,schema_version,aggregate_type,aggregate_id,actor_user_id,
                      correlation_id,idempotency_key,payload,attempts,max_attempts,available_at,
                      occurred_at,dead_lettered_at,last_error_code,last_error_message,resolved_at
               from public.event_outbox
               where id=$1 and organization_id=$2 and dead_lettered_at is not null""",
            resource_id, organization_id,
        )
        if row is None:
            raise APIError(404, "dead_letter_not_found", "The event dead letter is not available.")
        resource = dict(row)
        executions = [resource]
    elif resource_type == "workflow_run":
        row = await connection.fetchrow(
            """select id,definition_id,definition_version,status,current_step_key,attempt_count,max_attempts,
                      correlation_id,input,last_error_code,last_error_message,created_at,started_at,
                      completed_at,dead_lettered_at,resolved_at
               from public.workflow_runs r
               where r.id=$1 and r.organization_id=$2
                 and (r.dead_lettered_at is not null or exists(
                   select 1 from public.dead_letter_action_history h
                   where h.organization_id=r.organization_id and h.resource_type='workflow_run'
                     and h.resource_id=r.id))""",
            resource_id, organization_id,
        )
        if row is None:
            raise APIError(404, "dead_letter_not_found", "The workflow dead letter is not available.")
        resource = dict(row)
        rows = await connection.fetch(
            """select id,step_key,step_order,step_type,status,attempt_count,max_attempts,input,output,
                      last_error_code,last_error_message,started_at,completed_at,updated_at
               from public.workflow_steps where run_id=$1 and organization_id=$2
               order by step_order limit $3""",
            resource_id, organization_id, limit,
        )
        steps = [dict(item) for item in rows]
    elif resource_type == "scheduled_job":
        row = await connection.fetchrow(
            """select e.id,e.scheduled_job_id,e.idempotency_key,e.status,e.attempt_count,e.worker_id,
                      e.started_at,e.completed_at,e.error_code,e.error_message,e.error_details,e.resolved_at,
                      j.job_key,j.job_type,j.schedule_kind,j.timezone,j.next_run_at,j.enabled
               from public.scheduled_job_executions e
               join public.scheduled_jobs j on j.id=e.scheduled_job_id
               where e.id=$1 and e.organization_id=$2 and e.status='dead_lettered'""",
            resource_id, organization_id,
        )
        if row is None:
            raise APIError(404, "dead_letter_not_found", "The scheduled job dead letter is not available.")
        resource = dict(row)
        rows = await connection.fetch(
            """select id,idempotency_key,status,attempt_count,worker_id,started_at,completed_at,
                      error_code,error_message,error_details,resolved_at
               from public.scheduled_job_executions
               where scheduled_job_id=$1 and organization_id=$2
               order by started_at desc limit $3""",
            row["scheduled_job_id"], organization_id, limit,
        )
        executions = [dict(item) for item in rows]
    else:
        raise APIError(422, "dead_letter_type_invalid", "Unsupported dead-letter resource type.")

    actions = await connection.fetch(
        """select id,action,actor_user_id,reason,correlation_id,idempotency_key,metadata,created_at
           from public.dead_letter_action_history
           where organization_id=$1 and resource_type=$2 and resource_id=$3
           order by created_at desc limit $4""",
        organization_id, resource_type, resource_id, limit,
    )
    resource = _safe_dead_letter_value(resource or {})
    steps = _safe_dead_letter_value(steps)
    executions = _safe_dead_letter_value(executions)
    action_items = _safe_dead_letter_value([dict(item) for item in actions])
    return {
        "resource_type": resource_type,
        "resource_id": str(resource_id),
        "resource": resource,
        "steps": steps,
        "executions": executions,
        "actions": action_items,
    }


async def act_on_dead_letter(connection: asyncpg.Connection, organization_id: UUID,
    actor_user_id: UUID, resource_type: str, resource_id: UUID, action: str,
    reason: str, idempotency_key: str, correlation_id: str | None = None) -> dict[str, Any]:
    async with connection.transaction():
        action_metadata: dict[str, Any] = {}
        prior=await connection.fetchrow(
            """select id,action,resource_id from public.dead_letter_action_history
               where organization_id=$1 and idempotency_key=$2""",organization_id,idempotency_key)
        if prior:
            return {"action_id":str(prior["id"]),"deduplicated":True,"action":prior["action"]}
        if resource_type=="event":
            row=await connection.fetchrow(
                """select * from public.event_outbox where id=$1 and organization_id=$2
                   and dead_lettered_at is not null and resolved_at is null for update""",resource_id,organization_id)
            if row is None: raise APIError(404,"dead_letter_not_found","The event dead letter is not available.")
            action_metadata["failure_snapshot"]={"event_type":row["event_type"],"attempts":row["attempts"],"max_attempts":row["max_attempts"],"error_code":row["last_error_code"],"error_message":row["last_error_message"],"correlation_id":row["correlation_id"]}
            if action=="replayed":
                replay_id=await connection.fetchval(
                    """insert into public.event_outbox(organization_id,event_type,schema_version,aggregate_type,
                         aggregate_id,actor_user_id,correlation_id,idempotency_key,payload,replay_of)
                       values($1,$2,$3,$4,$5,$6,$7,$8,$9::jsonb,$10) returning id""",
                    organization_id,row["event_type"],row["schema_version"],row["aggregate_type"],row["aggregate_id"],
                    actor_user_id,correlation_id or row["correlation_id"],f"replay:{idempotency_key}",
                    json.dumps(row["payload"]),resource_id)
                result_id=replay_id
            else:
                await connection.execute(
                    """update public.event_outbox set resolved_at=now(),resolved_by=$3,resolution_reason=$4
                       where id=$1 and organization_id=$2""",resource_id,organization_id,actor_user_id,reason)
                result_id=resource_id
        elif resource_type=="workflow_run":
            row=await connection.fetchrow(
                """select id,status,attempt_count,max_attempts,last_error_code,last_error_message
                   from public.workflow_runs where id=$1 and organization_id=$2
                     and status='dead_lettered' and resolved_at is null for update""",resource_id,organization_id)
            if row is None: raise APIError(404,"dead_letter_not_found","The workflow dead letter is not available.")
            failed_steps=await connection.fetch(
                """select step_key,attempt_count,max_attempts,last_error_code,last_error_message
                   from public.workflow_steps where run_id=$1 and organization_id=$2
                     and status='failed' order by step_order""",resource_id,organization_id)
            action_metadata["failure_snapshot"]={"status":row["status"],"attempt_count":row["attempt_count"],"max_attempts":row["max_attempts"],"last_error_code":row["last_error_code"],"last_error_message":row["last_error_message"],"failed_steps":[dict(step) for step in failed_steps]}
            if action=="replayed":
                await connection.execute(
                    """update public.workflow_runs set status='queued',attempt_count=0,dead_lettered_at=null,
                         last_error_code=null,last_error_message=null,available_at=now(),resolved_at=null,
                         resolved_by=null,resolution_reason=null,updated_at=now() where id=$1 and organization_id=$2""",
                    resource_id,organization_id)
                await connection.execute(
                    """update public.workflow_steps set status='pending',attempt_count=0,dead_lettered_at=null,
                         last_error_code=null,last_error_message=null,retry_at=null,updated_at=now()
                       where run_id=$1 and organization_id=$2 and status in ('failed','pending')""",
                    resource_id,organization_id)
            else:
                await connection.execute(
                    """update public.workflow_runs set resolved_at=now(),resolved_by=$3,resolution_reason=$4
                       where id=$1 and organization_id=$2""",resource_id,organization_id,actor_user_id,reason)
            result_id=resource_id
        elif resource_type=="scheduled_job":
            row=await connection.fetchrow(
                """select e.id,e.scheduled_job_id,j.id as job_id,e.error_code,e.error_message,
                      e.attempt_count,e.started_at from public.scheduled_job_executions e
                   join public.scheduled_jobs j on j.id=e.scheduled_job_id
                   where e.id=$1 and e.organization_id=$2 and e.status='dead_lettered'
                     and e.resolved_at is null for update of e,j""",resource_id,organization_id)
            if row is None: raise APIError(404,"dead_letter_not_found","The scheduled job dead letter is not available.")
            action_metadata["failure_snapshot"]={"execution_id":str(row["id"]),"scheduled_job_id":str(row["scheduled_job_id"]),"error_code":row["error_code"],"error_message":row["error_message"],"attempt_count":row["attempt_count"],"started_at":row["started_at"].isoformat() if row["started_at"] else None}
            if action=="replayed":
                await connection.execute(
                    """update public.scheduled_jobs set enabled=true,attempt_count=0,retry_at=null,
                         next_run_at=now(),last_error_code=null,last_error_message=null,updated_at=now()
                       where id=$1 and organization_id=$2""",row["job_id"],organization_id)
                await connection.execute(
                    """update public.scheduled_job_executions set resolved_at=now(),resolved_by=$3,
                         resolution_reason=$4 where id=$1 and organization_id=$2""",
                    resource_id,organization_id,actor_user_id,"Replay requested: "+reason)
            else:
                await connection.execute(
                    """update public.scheduled_job_executions set resolved_at=now(),resolved_by=$3,
                         resolution_reason=$4 where id=$1 and organization_id=$2""",
                    resource_id,organization_id,actor_user_id,reason)
                await connection.execute(
                    "update public.scheduled_jobs set enabled=false,updated_at=now() where id=$1 and organization_id=$2",
                    row["job_id"],organization_id)
            result_id=resource_id
        else:
            raise APIError(422,"dead_letter_type_invalid","Unsupported dead-letter resource type.")
        await connection.execute(
            """insert into public.dead_letter_action_history(organization_id,resource_type,resource_id,
                 actor_user_id,action,reason,correlation_id,idempotency_key,metadata)
               values($1,$2,$3,$4,$5,$6,$7,$8,$9::jsonb)""",
            organization_id,resource_type,resource_id,actor_user_id,action,reason,correlation_id,
            idempotency_key,json.dumps({"result_id":str(result_id),**action_metadata},default=str))
        return {"resource_id":str(result_id),"action":action,"deduplicated":False}


async def subscribe_web_push(connection: asyncpg.Connection, organization_id: UUID,
    user_id: UUID, endpoint: str, p256dh: str, auth_secret: str, endpoint_hash: str,
    expiration_time=None, user_agent: str | None = None) -> dict[str, Any]:
    try:
        await asyncio.to_thread(validate_public_https_endpoint, endpoint)
    except (ValueError, OSError) as exc:
        raise APIError(422,"web_push_endpoint_invalid","A public HTTPS push-service endpoint is required.") from exc
    if hashlib.sha256(endpoint.encode()).hexdigest()!=endpoint_hash:
        raise APIError(422,"web_push_endpoint_hash_invalid","The subscription endpoint hash is invalid.")
    if (not re.fullmatch(r"[A-Za-z0-9_-]{20,512}",p256dh)
        or not re.fullmatch(r"[A-Za-z0-9_-]{8,512}",auth_secret)):
        raise APIError(422,"web_push_keys_invalid","The Web Push subscription keys are invalid.")
    if expiration_time is not None and (expiration_time.tzinfo is None or expiration_time<=datetime.now(UTC)):
        raise APIError(422,"web_push_subscription_expired","An expired Web Push subscription cannot be saved.")
    member=await connection.fetchval(
        "select exists(select 1 from public.organization_memberships where organization_id=$1 and user_id=$2 and status='active')",
        organization_id,user_id)
    if not member: raise APIError(403,"tenant_membership_required","An active organization membership is required.")
    row=await connection.fetchrow(
        """insert into public.web_push_subscriptions(organization_id,user_id,endpoint,endpoint_hash,p256dh,auth_secret,expiration_time,user_agent,updated_at,disabled_at)
           values($1,$2,$3,$4,$5,$6,$7,$8,now(),null)
           on conflict(organization_id,user_id,endpoint_hash) do update set endpoint=excluded.endpoint,
             p256dh=excluded.p256dh,auth_secret=excluded.auth_secret,expiration_time=excluded.expiration_time,
             user_agent=excluded.user_agent,updated_at=now(),disabled_at=null returning id,created_at,updated_at""",
        organization_id,user_id,endpoint,endpoint_hash,p256dh,auth_secret,expiration_time,(user_agent or "")[:500])
    return dict(row)


async def unsubscribe_web_push(connection: asyncpg.Connection, organization_id: UUID,
    user_id: UUID, endpoint_hash: str) -> dict[str, Any]:
    row=await connection.fetchrow(
        """update public.web_push_subscriptions set disabled_at=now(),updated_at=now()
           where organization_id=$1 and user_id=$2 and endpoint_hash=$3 and disabled_at is null
           returning id,disabled_at""",organization_id,user_id,endpoint_hash)
    if row is None: raise APIError(404,"web_push_subscription_not_found","The subscription was not found.")
    return dict(row)
