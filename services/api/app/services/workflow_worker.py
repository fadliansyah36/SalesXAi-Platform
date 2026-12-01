from __future__ import annotations

import asyncio
import json
import logging
from string import Template
from uuid import UUID, uuid4

import asyncpg

from app.services.workflow_actions import execute_registered_action
from app.services.workflow_notifications import create_notification
from app.services.notification_providers import (
    ProviderNotConfigured,
    get_notification_provider,
)

logger=logging.getLogger("salesx.workflow.worker")
LOCK_ID=88090909
BATCH_SIZE=25


async def _insert_notification(connection,organization_id,recipient_user_id,category,title,body,action_url,metadata,event_id=None):
    return await create_notification(
        connection,organization_id,UUID(str(recipient_user_id)),category,title,body,action_url,metadata
    )


async def _dispatch_event(connection:asyncpg.Connection,event:asyncpg.Record,worker_id:str)->None:
    async with connection.transaction():
        inbox=await connection.fetchval(
            """insert into public.event_inbox(consumer_key,event_id)
               values('workflow-notification-dispatcher',$1)
               on conflict(consumer_key,event_id) do update set received_at=now(),outcome=null,error_code=null,processed_at=null
               where public.event_inbox.processed_at is null returning event_id""",event["id"])
        if inbox:
            payload=event["payload"] or {}
            recipient=payload.get("recipient_user_id")
            if recipient:
                await _insert_notification(
                    connection,event["organization_id"],recipient,
                    payload.get("category",event["event_type"].split(".")[0]),
                    payload.get("title",event["event_type"]),
                    payload.get("body",""),payload.get("action_url"),payload.get("metadata",{}),event["id"])
            if event["organization_id"] is not None and not recipient:
                mappings=await connection.fetch(
                    """select category,recipient_selector from public.notification_event_mappings
                       where enabled and event_type=$1 and (organization_id is null or organization_id=$2)
                       order by (organization_id is not null) desc""",
                    event["event_type"],event["organization_id"])
                for mapping in mappings:
                    target=(payload.get(mapping["recipient_selector"]) if mapping["recipient_selector"]!="actor_user_id"
                            else event["actor_user_id"])
                    if target:
                        await _insert_notification(
                            connection,event["organization_id"],target,mapping["category"],
                            payload.get("title",event["event_type"]),
                            payload.get("body",payload.get("status","A business event occurred.")),
                            payload.get("action_url"),{"event_type":event["event_type"],"aggregate_id":str(event["aggregate_id"]) if event["aggregate_id"] else None},
                            event["id"])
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
                                """insert into public.workflow_steps(run_id,organization_id,step_key,step_order,step_type,input,
                                     correlation_id,idempotency_key)
                                   values($1,$2,$3,$4,$5,$6::jsonb,$7,$8) on conflict(run_id,step_key) do nothing""",
                                run["id"],event["organization_id"],step["key"],index,step["type"],json.dumps(step),
                                event["correlation_id"],f"{run['id']}:{step['key']}")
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
             where published_at is null and dead_lettered_at is null and resolved_at is null
               and available_at<=now() and (lease_owner is null or lease_expires_at<now())
             order by occurred_at,id for update skip locked limit $2
           )
           update public.event_outbox e set lease_owner=$1,lease_expires_at=now()+interval '2 minutes',
             attempts=attempts+1 from picked where e.id=picked.id returning e.*""",worker_id,BATCH_SIZE)


async def _fail_event(connection:asyncpg.Connection,event,worker_id:str,exc:Exception):
    dead=event["attempts"]>=event["max_attempts"]
    await connection.execute(
        """update public.event_outbox set
             dead_lettered_at=case when $3 then now() else null end,
             available_at=case when $3 then available_at else now()+make_interval(secs=>least(power(2,attempts)::int,3600)) end,
             lease_owner=null,lease_expires_at=null,last_error_code='event_dispatch_failed',
             last_error_message=$4 where id=$1 and lease_owner=$2""",
        event["id"],worker_id,dead,str(exc)[:1000])
    await connection.execute(
        """insert into public.event_inbox(consumer_key,event_id,outcome,error_code)
           values('workflow-notification-dispatcher',$1,'failed','event_dispatch_failed')
           on conflict(consumer_key,event_id) do update set outcome='failed',error_code='event_dispatch_failed'""",
        event["id"])


async def _process_scheduled_jobs(connection:asyncpg.Connection,worker_id:str):
    jobs=await connection.fetch(
        """with picked as (
             select id from public.scheduled_jobs
             where enabled and archived_at is null and coalesce(retry_at,next_run_at)<=now()
               and (lease_owner is null or lease_expires_at<now())
             order by coalesce(retry_at,next_run_at),id
             for update skip locked limit 10
           )
           update public.scheduled_jobs j set lease_owner=$1,lease_expires_at=now()+interval '2 minutes',
             attempt_count=attempt_count+1,last_run_at=now(),updated_at=now()
           from picked where j.id=picked.id returning j.*""",worker_id)
    for job in jobs:
        key=f"{job['id']}:{job['next_run_at'].isoformat()}"
        execution_id=None
        try:
            async with connection.transaction():
                execution_id=await connection.fetchval(
                    """insert into public.scheduled_job_executions
                       (organization_id,scheduled_job_id,idempotency_key,status,attempt_count,worker_id)
                       values($1,$2,$3,'running',$4,$5)
                       on conflict(organization_id,idempotency_key) do update set
                         status='running',attempt_count=excluded.attempt_count,started_at=now(),
                         completed_at=null,error_code=null,error_message=null,error_details='{}'::jsonb,
                         worker_id=excluded.worker_id
                       where public.scheduled_job_executions.status in ('failed','dead_lettered') or (public.scheduled_job_executions.status='running' and public.scheduled_job_executions.started_at<now()-interval '2 minutes')
                       returning id""",job["organization_id"],job["id"],key,job["attempt_count"],worker_id)
                if execution_id:
                    params=job["parameters"] or {}
                    if job["job_type"]=="workflow.trigger":
                        definition=await connection.fetchrow(
                            """select id,version,definition from public.workflow_definitions
                               where id=$1 and organization_id=$2 and status='active'""",
                            UUID(str(params.get("workflow_id"))),job["organization_id"])
                        if not definition: raise ValueError("scheduled_workflow_not_active")
                        run=await connection.fetchrow(
                            """insert into public.workflow_runs
                               (organization_id,definition_id,definition_version,actor_user_id,idempotency_key,input,correlation_id)
                               values($1,$2,$3,$4,$5,$6::jsonb,$7)
                               on conflict(organization_id,idempotency_key) do nothing returning id""",
                            job["organization_id"],definition["id"],definition["version"],job["created_by"],
                            f"schedule:{key}",json.dumps(params.get("input",{})),f"schedule:{job['id']}")
                        if run:
                            for index,step in enumerate(definition["definition"].get("steps",[])):
                                await connection.execute(
                                    """insert into public.workflow_steps(run_id,organization_id,step_key,step_order,step_type,input,
                                         correlation_id,idempotency_key)
                                       values($1,$2,$3,$4,$5,$6::jsonb,$7,$8)""",
                                    run["id"],job["organization_id"],step["key"],index,step["type"],json.dumps(step),
                                    f"schedule:{job['id']}",f"{run['id']}:{step['key']}")
                    elif job["job_type"]=="notification.create":
                        await _insert_notification(connection,job["organization_id"],params["recipient_user_id"],
                            params.get("category","system"),params["title"],params.get("body",""),
                            params.get("action_url"),params.get("metadata",{}))
                    else:
                        raise ValueError("unsupported_scheduled_job_type")
                    await connection.execute(
                        "update public.scheduled_job_executions set status='completed',completed_at=now(),result=$2::jsonb where id=$1",
                        execution_id,json.dumps({"accepted":True}))
                if job["schedule_kind"]=="once":
                    await connection.execute(
                        """update public.scheduled_jobs set enabled=false,last_status='completed',retry_at=null,
                           lease_owner=null,lease_expires_at=null,manual_run_requested_at=null,updated_at=now() where id=$1""",job["id"])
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
                           lease_owner=null,lease_expires_at=null,manual_run_requested_at=null,updated_at=now() where id=$1""",job["id"])
        except Exception as exc:
            dead=job["attempt_count"]>=job["max_attempts"]
            async with connection.transaction():
                await connection.execute(
                    """insert into public.scheduled_job_executions
                       (organization_id,scheduled_job_id,idempotency_key,status,attempt_count,worker_id,
                        error_code,error_message,error_details,completed_at)
                       values($1,$2,$3,$4,$5,$6,'scheduled_job_failed',$7,$8::jsonb,now())
                       on conflict(organization_id,idempotency_key) do update set status=excluded.status,
                         attempt_count=excluded.attempt_count,error_code=excluded.error_code,
                         error_message=excluded.error_message,error_details=excluded.error_details,
                         completed_at=now(),worker_id=excluded.worker_id""",
                    job["organization_id"],job["id"],key,"dead_lettered" if dead else "failed",
                    job["attempt_count"],worker_id,str(exc)[:1000],json.dumps({"exception":type(exc).__name__}))
                await connection.execute(
                    """update public.scheduled_jobs set enabled=case when $3 then false else enabled end,
                       last_status='failed',last_error_code='scheduled_job_failed',last_error_message=$4,
                       retry_at=case when $3 then null else now()+make_interval(secs=>least(power(2,attempt_count)::int,3600)) end,
                       lease_owner=null,lease_expires_at=null,updated_at=now() where id=$1 and organization_id=$2""",
                    job["id"],job["organization_id"],dead,str(exc)[:1000])


async def _process_workflow_runs(connection:asyncpg.Connection,worker_id:str):
    runs=await connection.fetch(
        """with picked as (
             select id from public.workflow_runs
             where ((status in ('queued','retrying') and available_at<=now())
                or (status='running' and lease_expires_at<now()))
             order by available_at,created_at for update skip locked limit 10
           )
           update public.workflow_runs r set status='running',attempt_count=attempt_count+1,
             started_at=coalesce(started_at,now()),lease_owner=$1,
             lease_expires_at=now()+interval '2 minutes',updated_at=now()
           from picked where r.id=picked.id returning r.*""",worker_id)
    for run in runs:
        step=None
        try:
            async with connection.transaction():
                step=await connection.fetchrow(
                    """select * from public.workflow_steps where run_id=$1 and organization_id=$2
                       and status='pending' and coalesce(retry_at,now())<=now()
                       order by step_order limit 1 for update""",
                    run["id"],run["organization_id"])
                if step is None:
                    failed=await connection.fetchval(
                        "select exists(select 1 from public.workflow_steps where run_id=$1 and status='failed')",
                        run["id"])
                    if failed:
                        await connection.execute(
                            """update public.workflow_runs set status='dead_lettered',dead_lettered_at=now(),
                                 lease_owner=null,lease_expires_at=null,updated_at=now() where id=$1""",run["id"])
                    else:
                        await connection.execute(
                            """update public.workflow_runs set status='completed',completed_at=now(),
                                 lease_owner=null,lease_expires_at=null,updated_at=now() where id=$1""",run["id"])
                    continue
                data=step["input"] or {}
                await connection.execute(
                    """update public.workflow_steps set status='running',attempt_count=attempt_count+1,
                         started_at=coalesce(started_at,now()),updated_at=now() where id=$1""",step["id"])
                if step["step_type"]=="delay":
                    seconds=int(data.get("delay_seconds",0))
                    if not 0<=seconds<=2592000: raise ValueError("workflow_delay_out_of_range")
                    await connection.execute(
                        "update public.workflow_steps set status='completed',completed_at=now(),output=$2::jsonb,updated_at=now() where id=$1",
                        step["id"],json.dumps({"delay_seconds":seconds}))
                    await connection.execute(
                        """update public.workflow_runs set status='queued',available_at=now()+make_interval(secs=>$2),
                             current_step_key=$3,lease_owner=null,lease_expires_at=null,updated_at=now() where id=$1""",
                        run["id"],seconds,step["step_key"])
                    continue
                if step["step_type"]=="condition":
                    context=run["input"] or {}
                    path=data.get("path","")
                    value=context
                    for part in path.split(".") if path else []:
                        value=value.get(part) if isinstance(value,dict) else None
                    passed=("equals" not in data or value==data.get("equals")) and (not data.get("exists") or value is not None)
                    await connection.execute(
                        "update public.workflow_steps set status=$2,output=$3::jsonb,completed_at=now(),updated_at=now() where id=$1",
                        step["id"],"completed" if passed else "skipped",json.dumps({"passed":passed,"value":value}))
                    if not passed:
                        await connection.execute(
                            "update public.workflow_steps set status='skipped',updated_at=now() where run_id=$1 and step_order>$2 and status='pending'",
                            run["id"],step["step_order"])
                elif step["step_type"]=="approval":
                    requested_by=run["actor_user_id"]
                    if requested_by is None: raise ValueError("workflow_approval_requires_actor")
                    assigned_to=UUID(str(data["assigned_to"])) if data.get("assigned_to") else None
                    if assigned_to is not None:
                        member=await connection.fetchval(
                            "select exists(select 1 from public.organization_memberships where organization_id=$1 and user_id=$2 and status='active')",
                            run["organization_id"],assigned_to)
                        if not member: raise ValueError("workflow_approval_assignee_not_in_tenant")
                    approval_id=await connection.fetchval(
                        """insert into public.approval_records
                           (organization_id,resource_type,resource_id,workflow_run_id,requested_by,assigned_to,request_payload,expires_at)
                           values($1,'workflow_run',$2,$2,$3,$4,$5::jsonb,$6) returning id""",
                        run["organization_id"],run["id"],requested_by,assigned_to,
                        json.dumps(data.get("request_payload",{})),data.get("expires_at"))
                    await connection.execute(
                        """insert into public.approval_decision_history(organization_id,approval_id,actor_user_id,
                             action,from_status,to_status,reason,correlation_id)
                           values($1,$2,$3,'requested',null,'pending','Workflow approval requested',$4)""",
                        run["organization_id"],approval_id,requested_by,run["correlation_id"])
                    await connection.execute(
                        "update public.workflow_steps set status='waiting_approval',updated_at=now() where id=$1",step["id"])
                    await connection.execute(
                        """update public.workflow_runs set status='waiting_approval',current_step_key=$2,
                             lease_owner=null,lease_expires_at=null,updated_at=now() where id=$1""",
                        run["id"],step["step_key"])
                    continue
                elif step["step_type"]=="event":
                    event_type=data.get("event_type")
                    if not isinstance(event_type,str) or not event_type: raise ValueError("workflow_event_type_required")
                    await connection.execute(
                        """insert into public.event_outbox(organization_id,event_type,schema_version,aggregate_type,
                           aggregate_id,actor_user_id,correlation_id,idempotency_key,payload)
                           values($1,$2,1,'workflow_run',$3,$4,$5,$6,$7::jsonb)
                           on conflict(organization_id,idempotency_key) do nothing""",
                        run["organization_id"],event_type,run["id"],run["actor_user_id"],run["correlation_id"],
                        f"workflow:{run['id']}:{step['step_key']}",json.dumps(data.get("payload",{})))
                    await connection.execute(
                        "update public.workflow_steps set status='completed',completed_at=now(),updated_at=now() where id=$1",step["id"])
                elif step["step_type"]=="action":
                    action=data.get("action")
                    action_input=data.get("input")
                    if not isinstance(action_input,dict):
                        action_input={key:value for key,value in data.items() if key not in {"key","type","action"}}
                    if run["actor_user_id"] is None:
                        raise ValueError("workflow_action_requires_actor")
                    action_version=int(data.get("action_version",1))
                    receipt_key=f"workflow:{run['id']}:{step['step_key']}:{action}:v{action_version}"
                    receipt=await connection.fetchrow(
                        """insert into public.workflow_action_execution_receipts
                           (organization_id,workflow_run_id,workflow_step_id,action_key,action_version,actor_user_id,idempotency_key,status,input)
                           values($1,$2,$3,$4,$5,$6,$7,'running',$8::jsonb)
                           on conflict(organization_id,idempotency_key) do nothing returning id""",
                        run["organization_id"],run["id"],step["id"],action,action_version,run["actor_user_id"],
                        receipt_key,json.dumps(action_input))
                    if receipt is None:
                        existing=await connection.fetchrow(
                            "select id,status,output from public.workflow_action_execution_receipts where organization_id=$1 and idempotency_key=$2",
                            run["organization_id"],receipt_key)
                        if existing and existing["status"]=="succeeded":
                            action_result=existing["output"]
                        else:
                            raise ValueError("workflow_action_receipt_incomplete")
                    else:
                        action_result=await execute_registered_action(
                            connection,run["organization_id"],run["actor_user_id"],action,action_input,action_version)
                        await connection.execute(
                            "update public.workflow_action_execution_receipts set status='succeeded',output=$2::jsonb,completed_at=now() where id=$1",
                            receipt["id"],json.dumps(action_result,default=str))
                    await connection.execute(
                        "update public.workflow_steps set status='completed',output=$2::jsonb,completed_at=now(),updated_at=now() where id=$1",
                        step["id"],json.dumps(action_result,default=str))
                else:
                    raise ValueError("unsupported_workflow_step_type")
                await connection.execute(
                    """update public.workflow_runs set status='queued',available_at=now(),
                         current_step_key=$2,lease_owner=null,lease_expires_at=null,updated_at=now() where id=$1""",
                    run["id"],step["step_key"])
        except Exception as exc:
            dead=False
            if step is not None:
                step_state=await connection.fetchrow(
                    """update public.workflow_steps set attempt_count=attempt_count+1,
                         status=case when attempt_count+1>=max_attempts then 'failed' else 'pending' end,
                         retry_at=case when attempt_count+1>=max_attempts then null else now()+make_interval(secs=>least(power(2,attempt_count+1)::int,3600)) end,
                         dead_lettered_at=case when attempt_count+1>=max_attempts then now() else null end,
                         last_error_code='workflow_step_failed',last_error_message=$2,updated_at=now()
                       where id=$1 and status in ('pending','running') returning status""",
                    step["id"],str(exc)[:1000])
                dead=bool(step_state and step_state["status"]=="failed")
            dead=dead or run["attempt_count"]>=run["max_attempts"]
            await connection.execute(
                """update public.workflow_runs set
                     status=case when $2 then 'dead_lettered' else 'retrying' end,
                     dead_lettered_at=case when $2 then now() else null end,
                     available_at=now()+make_interval(secs=>least(power(2,attempt_count)::int,3600)),
                     last_error_code='workflow_step_failed',last_error_message=$3,
                     lease_owner=null,lease_expires_at=null,updated_at=now()
                   where id=$1""",run["id"],dead,str(exc)[:1000])
            logger.exception("workflow_step_failed",extra={"run_id":str(run["id"]),"step_key":step["step_key"] if step else None})


async def _render_notification_template(connection,delivery,notification):
    template=await connection.fetchrow(
        """select subject_template,body_template from public.notification_templates
           where enabled and channel=$3 and template_key=$2
             and (organization_id=$1 or organization_id is null)
           order by (organization_id is not null) desc,version desc limit 1""",
        delivery["organization_id"],notification["category"],delivery["channel"],notification["category"])
    if template is None:
        return {"title":notification["title"],"subject":notification["title"],
                "body":notification["body"],"action_url":notification["action_url"],
                "notification_id":str(notification["id"])}
    values={"title":notification["title"],"body":notification["body"],
            "action_url":notification["action_url"] or "/"}
    subject=Template(template["subject_template"] or "$title").safe_substitute(values)
    body=Template(template["body_template"]).safe_substitute(values)
    return {"title":subject,"subject":subject,"body":body,"action_url":values["action_url"],
            "notification_id":str(notification["id"])}


async def _process_notification_deliveries(connection:asyncpg.Connection,worker_id:str):
    deliveries=await connection.fetch(
        """with picked as (
             select id from public.notification_deliveries
             where channel in ('email','push') and status in ('queued','failed','sending')
               and next_attempt_at<=now() and (lease_owner is null or lease_expires_at<now())
             order by next_attempt_at,id for update skip locked limit 20
           )
           update public.notification_deliveries d set status='sending',attempt_count=attempt_count+1,
             lease_owner=$1,lease_expires_at=now()+interval '90 seconds',updated_at=now()
           from picked where d.id=picked.id returning d.*""",worker_id)
    for delivery in deliveries:
        notification=await connection.fetchrow(
            """select id,organization_id,recipient_user_id,category,title,body,action_url,metadata
               from public.notifications where id=$1 and organization_id=$2""",
            delivery["notification_id"],delivery["organization_id"])
        if notification is None:
            await connection.execute(
                "update public.notification_deliveries set status='skipped',last_error_code='notification_missing',lease_owner=null,lease_expires_at=null,updated_at=now() where id=$1",
                delivery["id"])
            continue
        payload=await _render_notification_template(connection,delivery,notification)
        try:
            provider_key=delivery["provider_key"] or ("smtp" if delivery["channel"]=="email" else "web_push")
            provider_config=await connection.fetchrow(
                "select enabled from public.notification_provider_configs where provider_key=$1",provider_key)
            if provider_config is None or not provider_config["enabled"]:
                raise ProviderNotConfigured("notification_provider_disabled")
            provider=get_notification_provider(provider_key)
            if delivery["channel"]=="email":
                address=await connection.fetchval("select email from auth.users where id=$1",notification["recipient_user_id"])
                if not address: raise ValueError("notification_recipient_email_missing")
                receipt=await provider.send(address,payload)
            else:
                subscriptions=await connection.fetch(
                    """select id,endpoint,p256dh,auth_secret from public.web_push_subscriptions
                       where organization_id=$1 and user_id=$2 and disabled_at is null""",
                    notification["organization_id"],notification["recipient_user_id"])
                if not subscriptions:
                    await connection.execute(
                        "update public.notification_deliveries set status='skipped',last_error_code='no_active_push_subscription',lease_owner=null,lease_expires_at=null,updated_at=now() where id=$1",
                        delivery["id"])
                    continue
                receipts=[]
                for subscription in subscriptions:
                    try:
                        receipts.append(await provider.send(subscription["endpoint"],{
                            **payload,"subscription":{"endpoint":subscription["endpoint"],
                            "keys":{"p256dh":subscription["p256dh"],"auth":subscription["auth_secret"]}}
                        }))
                    except Exception as push_error:
                        status=getattr(getattr(push_error,"response",None),"status_code",None)
                        if status in (404,410):
                            await connection.execute(
                                "update public.web_push_subscriptions set disabled_at=now(),updated_at=now() where id=$1",
                                subscription["id"])
                        raise
                receipt=receipts[0]
            await connection.execute(
                """update public.notification_deliveries set status='sent',sent_at=now(),
                     provider_message_id=$2,last_error_code=null,last_error_message=null,
                     lease_owner=null,lease_expires_at=null,updated_at=now() where id=$1""",
                delivery["id"],receipt.message_id)
        except ProviderNotConfigured as exc:
            await connection.execute(
                """update public.notification_deliveries set status='queued',attempt_count=greatest(attempt_count-1,0),
                     next_attempt_at=now()+interval '15 minutes',last_error_code='provider_not_configured',
                     last_error_message=$2,lease_owner=null,lease_expires_at=null,updated_at=now() where id=$1""",
                delivery["id"],str(exc)[:500])
        except Exception as exc:
            dead=delivery["attempt_count"]>=delivery["max_attempts"]
            await connection.execute(
                """update public.notification_deliveries set status=case when $2 then 'dead_lettered' else 'queued' end,
                     next_attempt_at=case when $2 then next_attempt_at else now()+make_interval(secs=>least(power(2,attempt_count)::int,3600)) end,
                     last_error_code='notification_delivery_failed',last_error_message=$3,
                     lease_owner=null,lease_expires_at=null,updated_at=now() where id=$1""",
                delivery["id"],dead,str(exc)[:1000])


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
                        await _process_notification_deliveries(connection,worker_id)
                finally:
                    await lock_connection.fetchval("select pg_advisory_unlock($1)",LOCK_ID)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("workflow_worker_iteration_failed")
            await asyncio.sleep(2)
