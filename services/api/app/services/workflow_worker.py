from __future__ import annotations

import asyncio
import json
import logging
from uuid import UUID, uuid4

import asyncpg

logger=logging.getLogger("salesx.workflow.worker")
LOCK_ID=88090909
BATCH_SIZE=25


async def _insert_notification(connection:asyncpg.Connection,organization_id,recipient_user_id,category,title,body,action_url,metadata,event_id=None):
    member=await connection.fetchval(
        "select exists(select 1 from public.organization_memberships where organization_id=$1 and user_id=$2 and status='active')",
        organization_id,recipient_user_id)
    if not member:
        return None
    pref=await connection.fetchrow(
        """select in_app_enabled from public.notification_preferences
           where organization_id=$1 and user_id=$2 and event_category=$3""",
        organization_id,recipient_user_id,category)
    if pref is not None and not pref["in_app_enabled"]:
        return None
    row=await connection.fetchrow(
        """insert into public.notifications
           (organization_id,recipient_user_id,event_id,category,title,body,action_url,metadata)
           values($1,$2,$3,$4,$5,$6,$7,$8::jsonb)
           on conflict do nothing returning id""",
        organization_id,recipient_user_id,event_id,category,title,body,action_url,json.dumps(metadata or {}))
    if row:
        await connection.execute(
            """insert into public.notification_deliveries(organization_id,notification_id,channel,status)
               values($1,$2,'in_app','sent') on conflict(notification_id,channel) do nothing""",
            organization_id,row["id"])
    return row["id"] if row else None


async def _dispatch_event(connection:asyncpg.Connection,event:asyncpg.Record,worker_id:str)->None:
    async with connection.transaction():
        inbox=await connection.fetchval(
            """insert into public.event_inbox(consumer_key,event_id)
               values('workflow-notification-dispatcher',$1)
               on conflict(consumer_key,event_id) do nothing returning event_id""",event["id"])
        if inbox:
            payload=event["payload"] or {}
            recipient=payload.get("recipient_user_id")
            if recipient:
                await _insert_notification(
                    connection,event["organization_id"],recipient,
                    payload.get("category",event["event_type"].split(".")[0]),
                    payload.get("title",event["event_type"]),
                    payload.get("body",""),payload.get("action_url"),payload.get("metadata",{}),event["id"])
            if event["organization_id"] is not None:
                definitions=await connection.fetch(
                    """select id,version,definition from public.workflow_definitions
                       where organization_id=$1 and trigger_type='event' and status='active'
                         and trigger_config->>'event_type'=$2""",
                    event["organization_id"],event["event_type"])
                for definition in definitions:
                    run=await connection.fetchrow(
                        """insert into public.workflow_runs
                           (organization_id,definition_id,definition_version,trigger_event_id,actor_user_id,
                            idempotency_key,input,correlation_id)
                           values($1,$2,$3,$4,$5,$6,$7::jsonb,$8)
                           on conflict(organization_id,idempotency_key) do nothing returning id""",
                        event["organization_id"],definition["id"],definition["version"],event["id"],
                        event["actor_user_id"],f"event:{event['id']}:{definition['id']}",
                        json.dumps({"event_type":event["event_type"],"payload":event["payload"]}),
                        event["correlation_id"])
                    if run:
                        for index,step in enumerate(definition["definition"].get("steps",[])):
                            await connection.execute(
                                """insert into public.workflow_steps(run_id,organization_id,step_key,step_order,step_type,input)
                                   values($1,$2,$3,$4,$5,$6::jsonb) on conflict(run_id,step_key) do nothing""",
                                run["id"],event["organization_id"],step["key"],index,step["type"],json.dumps(step))
        await connection.execute(
            "update public.event_inbox set processed_at=now(),outcome='processed' where consumer_key='workflow-notification-dispatcher' and event_id=$1",
            event["id"])
        await connection.execute(
            """update public.event_outbox set published_at=now(),lease_owner=null,lease_expires_at=null,
                 last_error_code=null,last_error_message=null where id=$1 and lease_owner=$2""",
            event["id"],worker_id)


async def _claim_events(connection:asyncpg.Connection,worker_id:str):
    return await connection.fetch(
        """with picked as (
             select id from public.event_outbox
             where published_at is null and dead_lettered_at is null and available_at<=now()
               and (lease_owner is null or lease_expires_at<now())
             order by occurred_at,id for update skip locked limit $2
           )
           update public.event_outbox e set lease_owner=$1,lease_expires_at=now()+interval '2 minutes',
             attempts=attempts+1 from picked where e.id=picked.id returning e.*""",worker_id,BATCH_SIZE)


async def _fail_event(connection:asyncpg.Connection,event,worker_id:str,exc:Exception):
    await connection.execute(
        """update public.event_outbox set
             dead_lettered_at=case when attempts>=max_attempts then now() else null end,
             available_at=case when attempts>=max_attempts then available_at else now()+make_interval(secs=>least(power(2,attempts)::int,3600)) end,
             lease_owner=null,lease_expires_at=null,last_error_code='event_dispatch_failed',
             last_error_message=$3 where id=$1 and lease_owner=$2""",
        event["id"],worker_id,str(exc)[:1000])


async def _process_scheduled_jobs(connection:asyncpg.Connection,worker_id:str):
    jobs=await connection.fetch(
        """with picked as (
             select id from public.scheduled_jobs
             where enabled and coalesce(retry_at,next_run_at)<=now()
               and (lease_owner is null or lease_expires_at<now())
             order by coalesce(retry_at,next_run_at),id
             for update skip locked limit $2
           )
           update public.scheduled_jobs j set lease_owner=$1,lease_expires_at=now()+interval '2 minutes',
             attempt_count=attempt_count+1,last_run_at=now(),updated_at=now()
           from picked where j.id=picked.id returning j.*""",worker_id,10)
    for job in jobs:
        key=f"{job['id']}:{job['next_run_at'].isoformat()}"
        try:
            async with connection.transaction():
                execution=await connection.fetchval(
                    """insert into public.scheduled_job_executions
                       (organization_id,scheduled_job_id,idempotency_key,status,attempt_count)
                       values($1,$2,$3,'running',$4) on conflict(organization_id,idempotency_key)
                       do nothing returning id""",job["organization_id"],job["id"],key,job["attempt_count"])
                if execution:
                    params=job["parameters"] or {}
                    if job["job_type"]=="workflow.trigger":
                        definition=await connection.fetchrow(
                            """select id,version,definition from public.workflow_definitions
                               where id=$1 and organization_id=$2 and status='active'""",
                            UUID(str(params.get("workflow_id"))),job["organization_id"])
                        if not definition: raise ValueError("scheduled_workflow_not_active")
                        run=await connection.fetchrow(
                            """insert into public.workflow_runs
                               (organization_id,definition_id,definition_version,actor_user_id,idempotency_key,input)
                               values($1,$2,$3,$4,$5,$6::jsonb)
                               on conflict(organization_id,idempotency_key) do nothing returning id""",
                            job["organization_id"],definition["id"],definition["version"],job["created_by"],
                            f"schedule:{key}",json.dumps(params.get("input",{})))
                        if run:
                            for index,step in enumerate(definition["definition"].get("steps",[])):
                                await connection.execute(
                                    """insert into public.workflow_steps(run_id,organization_id,step_key,step_order,step_type,input)
                                       values($1,$2,$3,$4,$5,$6::jsonb)""",
                                    run["id"],job["organization_id"],step["key"],index,step["type"],json.dumps(step))
                    elif job["job_type"]=="notification.create":
                        await _insert_notification(connection,job["organization_id"],UUID(str(params["recipient_user_id"])),
                            params.get("category","system"),params["title"],params.get("body",""),
                            params.get("action_url"),params.get("metadata",{}))
                    else:
                        raise ValueError("unsupported_scheduled_job_type")
                    await connection.execute(
                        "update public.scheduled_job_executions set status='completed',completed_at=now() where id=$1",execution)
                if job["schedule_kind"]=="once":
                    await connection.execute(
                        """update public.scheduled_jobs set enabled=false,last_status='completed',retry_at=null,
                           lease_owner=null,lease_expires_at=null,updated_at=now() where id=$1""",job["id"])
                else:
                    await connection.execute(
                        """update public.scheduled_jobs set
                           next_run_at=case
                             when schedule_kind='interval' then now()+make_interval(secs=>interval_seconds)
                             when schedule_kind='daily' then ((now() at time zone timezone)::date+1+local_time) at time zone timezone
                             when schedule_kind='weekly' then ((now() at time zone timezone)::date+
                               ((day_of_week-extract(dow from (now() at time zone timezone))::int+7)%7)+
                               case when local_time<=((now() at time zone timezone)::time) then 7 else 0 end+local_time) at time zone timezone
                             when schedule_kind='monthly' then ((date_trunc('month',now() at time zone timezone)::date+interval '1 month'+
                               (least(day_of_month,extract(day from (date_trunc('month',now() at time zone timezone)+interval '2 month - 1 day'))::int)-1)*interval '1 day')::date+local_time) at time zone timezone
                           end,
                           retry_at=null,attempt_count=0,last_status='completed',last_error_code=null,last_error_message=null,
                           lease_owner=null,lease_expires_at=null,updated_at=now() where id=$1""",job["id"])
        except Exception as exc:
            await connection.execute(
                """update public.scheduled_jobs set enabled=case when attempt_count>=max_attempts then false else enabled end,\n                   last_status='failed',last_error_code='scheduled_job_failed',
                   last_error_message=$2,retry_at=case when attempt_count<max_attempts then now()+make_interval(secs=>least(power(2,attempt_count)::int,3600)) else null end,
                   lease_owner=null,lease_expires_at=null,updated_at=now() where id=$1""",job["id"],str(exc)[:1000])


async def _process_workflow_runs(connection:asyncpg.Connection,worker_id:str):
    runs=await connection.fetch(
        """with picked as (
             select id from public.workflow_runs where status in ('queued','retrying') and available_at<=now()
             order by available_at,created_at for update skip locked limit 10
           )
           update public.workflow_runs r set status='running',
             started_at=coalesce(started_at,now()),updated_at=now()
           from picked where r.id=picked.id returning r.*""")
    for run in runs:
        step=None
        try:
            async with connection.transaction():
                step=await connection.fetchrow(
                    """select * from public.workflow_steps where run_id=$1 and organization_id=$2
                       and status='pending' order by step_order limit 1 for update""",
                    run["id"],run["organization_id"])
                if step is None:
                    await connection.execute(
                        "update public.workflow_runs set status='completed',completed_at=now(),updated_at=now() where id=$1",
                        run["id"])
                    continue
                data=step["input"] or {}
                await connection.execute(
                    "update public.workflow_steps set status='running',attempt_count=attempt_count+1,started_at=now(),updated_at=now() where id=$1",
                    step["id"])
                if step["step_type"]=="delay":
                    seconds=int(data.get("delay_seconds",0))
                    if not 0<=seconds<=2592000: raise ValueError("workflow_delay_out_of_range")
                    await connection.execute(
                        """update public.workflow_steps set status='completed',completed_at=now(),updated_at=now() where id=$1""",step["id"])
                    await connection.execute(
                        """update public.workflow_runs set status='queued',available_at=now()+make_interval(secs=>$2),
                           current_step_key=$3,updated_at=now() where id=$1""",run["id"],seconds,step["step_key"])
                    continue
                if step["step_type"]=="condition":
                    context=run["input"] or {}
                    path=data.get("path","")
                    value=context
                    for part in path.split(".") if path else []:
                        value=value.get(part) if isinstance(value,dict) else None
                    passed=("equals" not in data or value==data.get("equals")) and (not data.get("exists") or value is not None)
                    await connection.execute(
                        "update public.workflow_steps set status=$2,completed_at=now(),updated_at=now() where id=$1",
                        step["id"],"completed" if passed else "skipped")
                elif step["step_type"]=="approval":
                    requested_by=run["actor_user_id"]
                    if requested_by is None: raise ValueError("workflow_approval_requires_actor")
                    await connection.execute(
                        """insert into public.approval_records
                           (organization_id,resource_type,resource_id,workflow_run_id,requested_by,assigned_to,request_payload,expires_at)
                           values($1,'workflow_run',$2,$2,$3,$4,$5::jsonb,$6)""",
                        run["organization_id"],run["id"],requested_by,data.get("assigned_to"),
                        json.dumps(data.get("request_payload",{})),data.get("expires_at"))
                    await connection.execute(
                        "update public.workflow_steps set status='waiting_approval',updated_at=now() where id=$1",step["id"])
                    await connection.execute(
                        "update public.workflow_runs set status='waiting_approval',current_step_key=$2,updated_at=now() where id=$1",
                        run["id"],step["step_key"])
                    continue
                elif step["step_type"]=="event":
                    event_type=data.get("event_type")
                    if not isinstance(event_type,str) or not event_type: raise ValueError("workflow_event_type_required")
                    await connection.execute(
                        """insert into public.event_outbox(organization_id,event_type,schema_version,aggregate_type,
                           aggregate_id,actor_user_id,correlation_id,payload)
                           values($1,$2,1,'workflow_run',$3,$4,$5,$6::jsonb)""",
                        run["organization_id"],event_type,run["id"],run["actor_user_id"],run["correlation_id"],
                        json.dumps(data.get("payload",{})))
                    await connection.execute(
                        "update public.workflow_steps set status='completed',completed_at=now(),updated_at=now() where id=$1",step["id"])
                elif step["step_type"]=="action":
                    action=data.get("action")
                    if action!="notification.create": raise ValueError("workflow_action_not_registered")
                    await _insert_notification(connection,run["organization_id"],data["recipient_user_id"],
                        data.get("category","workflow"),data["title"],data.get("body",""),
                        data.get("action_url"),data.get("metadata",{}))
                    await connection.execute(
                        "update public.workflow_steps set status='completed',completed_at=now(),updated_at=now() where id=$1",step["id"])
                else:
                    raise ValueError("unsupported_workflow_step_type")
                await connection.execute(
                    """update public.workflow_runs set status='queued',available_at=now(),
                       current_step_key=$2,updated_at=now() where id=$1""",run["id"],step["step_key"])
        except Exception as exc:
            if step is not None:
                await connection.execute(
                    """update public.workflow_steps set attempt_count=attempt_count+1,status=case when attempt_count+1 >= $2 then 'failed' else 'pending' end,
                       last_error_code='workflow_step_failed',last_error_message=$3,updated_at=now()
                       where id=$1 and status='pending'""",
                    step["id"],run["max_attempts"],str(exc)[:1000])
            await connection.execute(
                """update public.workflow_runs set
                     attempt_count=attempt_count+1,status=case when attempt_count+1>=max_attempts then 'dead_lettered' else 'retrying' end,
                     available_at=now()+make_interval(secs=>least(power(2,attempt_count+1)::int,3600)),
                     last_error_code='workflow_step_failed',last_error_message=$2,updated_at=now()
                   where id=$1""",run["id"],str(exc)[:1000])
            logger.exception("workflow_step_failed",extra={"run_id":str(run["id"]),"step_key":step["step_key"] if 'step' in locals() else None})


async def workflow_worker_loop(pool:asyncpg.Pool)->None:
    worker_id=f"api-worker-{uuid4()}"
    async with pool.acquire() as lock_connection:
        while True:
            try:
                locked=await lock_connection.fetchval("select pg_try_advisory_lock($1)",LOCK_ID)
                if not locked:
                    await asyncio.sleep(5)
                    continue
                try:
                    async with pool.acquire() as connection:
                        events=await _claim_events(connection,worker_id)
                        for event in events:
                            try: await _dispatch_event(connection,event,worker_id)
                            except Exception as exc: await _fail_event(connection,event,worker_id,exc)
                        await _process_scheduled_jobs(connection,worker_id)
                        await _process_workflow_runs(connection,worker_id)
                finally:
                    await lock_connection.fetchval("select pg_advisory_unlock($1)",LOCK_ID)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("workflow_worker_iteration_failed")
            await asyncio.sleep(2)
