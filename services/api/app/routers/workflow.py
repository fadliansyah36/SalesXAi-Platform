from datetime import UTC, datetime, time
from hashlib import sha256
from typing import Literal
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field, model_validator

from app.db import get_connection
from app.errors import APIError
from app.security.dependencies import Principal, TenantContext, get_current_principal, require_api_action
from app.services.authorization import authorization_service
from app.services import workflow_notifications as service

router=APIRouter(prefix="/organizations",tags=["workflow-notifications"])


class NotificationPreferenceWrite(BaseModel):
    event_category: str = Field(min_length=1,max_length=80,pattern=r"^[a-z0-9_.-]+$")
    in_app_enabled: bool = True
    email_enabled: bool = False
    push_enabled: bool = False
    quiet_hours: dict = Field(default_factory=dict)


class WorkflowRunCreate(BaseModel):
    idempotency_key: str = Field(min_length=8,max_length=160)
    input: dict = Field(default_factory=dict)


class ApprovalDecision(BaseModel):
    decision: Literal["approved","rejected"]
    note: str = Field(min_length=3,max_length=1000)


class ApprovalRevisionRequest(BaseModel):
    reason: str = Field(min_length=3,max_length=1000)


class ApprovalDelegateRequest(BaseModel):
    delegate_user_id: UUID
    reason: str = Field(min_length=3,max_length=1000)


class ApprovalResubmitRequest(BaseModel):
    request_payload: dict = Field(default_factory=dict)


class DeadLetterActionRequest(BaseModel):
    reason: str = Field(min_length=3,max_length=1000)
    idempotency_key: str = Field(min_length=8,max_length=160)


class WorkflowDefinitionCreate(BaseModel):
    workflow_key: str = Field(min_length=2,max_length=100,pattern=r"^[a-z0-9][a-z0-9._-]+$")
    name: str = Field(min_length=1,max_length=160)
    description: str | None = Field(default=None,max_length=2000)
    trigger_type: Literal["manual","event","schedule"] = "manual"
    trigger_config: dict = Field(default_factory=dict)
    definition: dict


class WorkflowDefinitionUpdate(BaseModel):
    name: str = Field(min_length=1,max_length=160)
    description: str | None = Field(default=None,max_length=2000)
    trigger_type: Literal["manual","event","schedule"] = "manual"
    trigger_config: dict = Field(default_factory=dict)
    definition: dict


class WorkflowStatusUpdate(BaseModel):
    status: Literal["active","paused","archived"]


class ScheduledJobCreate(BaseModel):
    job_key: str = Field(min_length=2,max_length=120,pattern=r"^[a-z0-9][a-z0-9._-]+$")
    job_type: Literal["workflow.trigger","notification.create"]
    schedule_kind: Literal["once","interval","daily","weekly","monthly"]
    timezone: str = Field(default="UTC",min_length=1,max_length=80)
    local_time: time | None = None
    interval_seconds: int | None = Field(default=None,ge=30,le=2592000)
    day_of_week: int | None = Field(default=None,ge=0,le=6)
    day_of_month: int | None = Field(default=None,ge=1,le=31)
    next_run_at: datetime | None = None
    parameters: dict = Field(default_factory=dict)
    max_attempts: int = Field(default=8,ge=1,le=50)

    @model_validator(mode="after")
    def validate_schedule(self):
        if self.schedule_kind=="once" and self.next_run_at is None:
            raise ValueError("next_run_at is required for one-time schedules.")
        if self.schedule_kind=="interval" and self.interval_seconds is None:
            raise ValueError("interval_seconds is required for interval schedules.")
        if self.schedule_kind in {"daily","weekly","monthly"} and self.local_time is None:
            raise ValueError("local_time is required for calendar schedules.")
        if self.schedule_kind=="weekly" and self.day_of_week is None:
            raise ValueError("day_of_week is required for weekly schedules.")
        if self.schedule_kind=="monthly" and self.day_of_month is None:
            raise ValueError("day_of_month is required for monthly schedules.")
        return self


class ScheduledJobUpdate(BaseModel):
    job_key: str = Field(min_length=2,max_length=120,pattern=r"^[a-z0-9][a-z0-9._-]+$")
    schedule_kind: Literal["once","interval","daily","weekly","monthly"]
    timezone: str = Field(default="UTC",min_length=1,max_length=80)
    local_time: time | None = None
    interval_seconds: int | None = Field(default=None,ge=30,le=2592000)
    day_of_week: int | None = Field(default=None,ge=0,le=6)
    day_of_month: int | None = Field(default=None,ge=1,le=31)
    next_run_at: datetime | None = None
    parameters: dict = Field(default_factory=dict)
    max_attempts: int = Field(default=8,ge=1,le=50)

    @model_validator(mode="after")
    def validate_schedule(self):
        if self.schedule_kind=="once" and self.next_run_at is None:
            raise ValueError("next_run_at is required for one-time schedules.")
        if self.schedule_kind=="interval" and self.interval_seconds is None:
            raise ValueError("interval_seconds is required for interval schedules.")
        if self.schedule_kind in {"daily","weekly","monthly"} and self.local_time is None:
            raise ValueError("local_time is required for calendar schedules.")
        if self.schedule_kind=="weekly" and self.day_of_week is None:
            raise ValueError("day_of_week is required for weekly schedules.")
        if self.schedule_kind=="monthly" and self.day_of_month is None:
            raise ValueError("day_of_month is required for monthly schedules.")
        return self


class ScheduledJobEnabled(BaseModel):
    enabled: bool


class WebPushSubscriptionWrite(BaseModel):
    endpoint: str = Field(min_length=12,max_length=4096)
    keys: dict
    expiration_time: datetime | None = None


class WebPushUnsubscribe(BaseModel):
    endpoint_hash: str = Field(min_length=32,max_length=64)


def _assert_tenant(tenant:TenantContext,organization_id:UUID):
    if tenant.organization_id!=organization_id:
        raise APIError(403,"organization_context_mismatch","The requested organization does not match the active tenant context.")

@router.post("/{organization_id}/realtime-token")
async def realtime_token(organization_id:UUID,request:Request,principal:Principal=Depends(get_current_principal),
    tenant:TenantContext=Depends(require_api_action("notification.realtime.token")),
    connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    settings=request.app.state.settings
    if settings.supabase_publishable_key is None:
        raise APIError(503,"realtime_not_configured","SUPABASE_PUBLISHABLE_KEY must be configured server-side before private Realtime subscriptions can connect.")
    authorization=request.headers.get("authorization","")
    scheme,separator,access_token=authorization.partition(" ")
    if not separator or scheme.lower()!="bearer" or not access_token.strip():
        raise APIError(401,"realtime_session_token_missing","A verified Supabase session token is required.")
    now=int(datetime.now(UTC).timestamp())
    try:
        expires_in=int(principal.claims["exp"])-now
    except (KeyError,TypeError,ValueError) as exc:
        raise APIError(401,"realtime_session_expiry_missing","The verified session token has no valid expiry.") from exc
    if expires_in<=0:
        raise APIError(401,"realtime_session_expired","The Supabase session token has expired.")
    topics=[f"tenant:{organization_id}:user:{principal.user_id}:notifications"]
    workflow_permissions=("workflow:read","approval:read","schedule:read","workflow:dead_letter:read")
    for permission in workflow_permissions:
        if await authorization_service.has_tenant_permission(
            connection,principal.user_id,tenant.membership_id,organization_id,tenant.branch_id,permission
        ):
            topics.append(f"tenant:{organization_id}:user:{principal.user_id}:workflow")
            break
    realtime_url=str(settings.supabase_url).replace("https://","wss://").replace("http://","ws://").rstrip("/")+"/realtime/v1/websocket"
    return {"access_token":access_token.strip(),"expires_in":expires_in,
        "publishable_key":settings.supabase_publishable_key.get_secret_value(),
        "realtime_url":realtime_url,"topics":topics}



@router.get("/{organization_id}/notifications")
async def notifications_list(organization_id:UUID,limit:int=Query(50,ge=1,le=100),unread_only:bool=False,
    principal:Principal=Depends(get_current_principal),tenant:TenantContext=Depends(require_api_action("notification.inbox.read")),
    connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.list_notifications(connection,organization_id,principal.user_id,limit,unread_only)


@router.post("/{organization_id}/notifications/read-all")
async def notifications_mark_all_read(organization_id:UUID,principal:Principal=Depends(get_current_principal),
    tenant:TenantContext=Depends(require_api_action("notification.inbox.mark_all_read")),
    connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.mark_all_notifications_read(connection,organization_id,principal.user_id)


@router.patch("/{organization_id}/notifications/{notification_id}/read")
async def notifications_mark_read(organization_id:UUID,notification_id:UUID,principal:Principal=Depends(get_current_principal),
    tenant:TenantContext=Depends(require_api_action("notification.inbox.mark_read")),
    connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.mark_notification_read(connection,organization_id,principal.user_id,notification_id)


@router.get("/{organization_id}/notification-preferences")
async def notification_preferences_list(organization_id:UUID,principal:Principal=Depends(get_current_principal),
    tenant:TenantContext=Depends(require_api_action("notification.preferences.read")),
    connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.list_preferences(connection,organization_id,principal.user_id)


@router.put("/{organization_id}/notification-preferences")
async def notification_preferences_save(organization_id:UUID,payload:NotificationPreferenceWrite,
    principal:Principal=Depends(get_current_principal),tenant:TenantContext=Depends(require_api_action("notification.preferences.manage")),
    connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.save_preference(connection,organization_id,principal.user_id,payload.model_dump())


@router.get("/{organization_id}/push-config")
async def push_config(organization_id:UUID,request:Request,
    tenant:TenantContext=Depends(require_api_action("notification.push.config"))):
    _assert_tenant(tenant,organization_id)
    settings=request.app.state.settings
    return {"enabled":bool(settings.vapid_public_key),"public_key":settings.vapid_public_key}


@router.post("/{organization_id}/push-subscriptions",status_code=201)
async def push_subscription_create(organization_id:UUID,payload:WebPushSubscriptionWrite,request:Request,
    principal:Principal=Depends(get_current_principal),tenant:TenantContext=Depends(require_api_action("notification.push.subscribe")),
    connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    p256dh=payload.keys.get("p256dh"); auth_secret=payload.keys.get("auth")
    if not isinstance(p256dh,str) or not isinstance(auth_secret,str):
        raise APIError(422,"web_push_keys_invalid","Subscription must include p256dh and auth keys.")
    return await service.subscribe_web_push(connection,organization_id,principal.user_id,payload.endpoint,
        p256dh,auth_secret,sha256(payload.endpoint.encode()).hexdigest(),payload.expiration_time,
        request.headers.get("user-agent"))


@router.delete("/{organization_id}/push-subscriptions")
async def push_subscription_delete(organization_id:UUID,payload:WebPushUnsubscribe,
    principal:Principal=Depends(get_current_principal),tenant:TenantContext=Depends(require_api_action("notification.push.unsubscribe")),
    connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.unsubscribe_web_push(connection,organization_id,principal.user_id,payload.endpoint_hash)


@router.get("/{organization_id}/workflow-actions")
async def workflow_actions_list(organization_id:UUID,tenant:TenantContext=Depends(require_api_action("workflow.actions.read")),
    connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.list_workflow_action_registry(connection)


@router.get("/{organization_id}/workflows")
async def workflows_list(organization_id:UUID,limit:int=Query(50,ge=1,le=100),
    tenant:TenantContext=Depends(require_api_action("workflow.definitions.read")),connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.list_workflow_definitions(connection,organization_id,limit)


@router.get("/{organization_id}/workflows/{workflow_id}")
async def workflow_detail(organization_id:UUID,workflow_id:UUID,
    tenant:TenantContext=Depends(require_api_action("workflow.definitions.detail")),connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.get_workflow_definition(connection,organization_id,workflow_id)


@router.post("/{organization_id}/workflows",status_code=201)
async def workflow_definition_create(organization_id:UUID,payload:WorkflowDefinitionCreate,principal:Principal=Depends(get_current_principal),
    tenant:TenantContext=Depends(require_api_action("workflow.definitions.manage")),connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.create_workflow_definition(connection,organization_id,principal.user_id,payload.model_dump())


@router.patch("/{organization_id}/workflows/{workflow_id}")
async def workflow_definition_update(organization_id:UUID,workflow_id:UUID,payload:WorkflowDefinitionUpdate,
    principal:Principal=Depends(get_current_principal),tenant:TenantContext=Depends(require_api_action("workflow.definitions.update")),
    connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.update_workflow_definition(connection,organization_id,principal.user_id,workflow_id,payload.model_dump())


@router.patch("/{organization_id}/workflows/{workflow_id}/status")
async def workflow_definition_status(organization_id:UUID,workflow_id:UUID,payload:WorkflowStatusUpdate,
    principal:Principal=Depends(get_current_principal),tenant:TenantContext=Depends(require_api_action("workflow.definitions.status")),
    connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.update_workflow_definition_status(connection,organization_id,principal.user_id,workflow_id,payload.status)


@router.get("/{organization_id}/workflow-runs")
async def workflow_runs_list(organization_id:UUID,limit:int=Query(50,ge=1,le=100),principal:Principal=Depends(get_current_principal),
    tenant:TenantContext=Depends(require_api_action("workflow.runs.read")),connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.list_workflow_runs(connection,organization_id,principal.user_id,limit)


@router.get("/{organization_id}/workflow-runs/{run_id}")
async def workflow_run_detail(organization_id:UUID,run_id:UUID,principal:Principal=Depends(get_current_principal),
    tenant:TenantContext=Depends(require_api_action("workflow.runs.detail")),connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.get_workflow_run(connection,organization_id,principal.user_id,run_id)


@router.post("/{organization_id}/workflows/{workflow_id}/runs",status_code=202)
async def workflow_run_create(organization_id:UUID,workflow_id:UUID,payload:WorkflowRunCreate,request:Request,
    principal:Principal=Depends(get_current_principal),tenant:TenantContext=Depends(require_api_action("workflow.runs.create")),
    connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.create_workflow_run(connection,organization_id,principal.user_id,workflow_id,payload.model_dump(),
        getattr(request.state,"correlation_id",None))


@router.post("/{organization_id}/workflow-runs/{run_id}/cancel")
async def workflow_run_cancel(organization_id:UUID,run_id:UUID,principal:Principal=Depends(get_current_principal),
    tenant:TenantContext=Depends(require_api_action("workflow.runs.cancel")),connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.cancel_workflow_run(connection,organization_id,principal.user_id,run_id)


@router.get("/{organization_id}/scheduled-jobs")
async def scheduled_jobs_list(organization_id:UUID,limit:int=Query(50,ge=1,le=100),
    tenant:TenantContext=Depends(require_api_action("workflow.schedules.read")),connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.list_scheduled_jobs(connection,organization_id,limit)


@router.post("/{organization_id}/scheduled-jobs",status_code=201)
async def scheduled_job_create(organization_id:UUID,payload:ScheduledJobCreate,principal:Principal=Depends(get_current_principal),
    tenant:TenantContext=Depends(require_api_action("workflow.schedules.manage")),connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.create_scheduled_job(connection,organization_id,principal.user_id,payload.model_dump())


@router.patch("/{organization_id}/scheduled-jobs/{job_id}")
async def scheduled_job_enabled(organization_id:UUID,job_id:UUID,payload:ScheduledJobEnabled,
    principal:Principal=Depends(get_current_principal),tenant:TenantContext=Depends(require_api_action("workflow.schedules.update")),
    connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.set_scheduled_job_enabled(connection,organization_id,job_id,payload.enabled,principal.user_id)


@router.put("/{organization_id}/scheduled-jobs/{job_id}")
async def scheduled_job_update(organization_id:UUID,job_id:UUID,payload:ScheduledJobUpdate,
    principal:Principal=Depends(get_current_principal),tenant:TenantContext=Depends(require_api_action("workflow.schedules.edit")),
    connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.update_scheduled_job(connection,organization_id,principal.user_id,job_id,payload.model_dump())


@router.post("/{organization_id}/scheduled-jobs/{job_id}/run")
async def scheduled_job_run_now(organization_id:UUID,job_id:UUID,principal:Principal=Depends(get_current_principal),
    tenant:TenantContext=Depends(require_api_action("workflow.schedules.run")),connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.run_scheduled_job_now(connection,organization_id,job_id,principal.user_id)


@router.get("/{organization_id}/scheduled-jobs/{job_id}/executions")
async def scheduled_job_executions(organization_id:UUID,job_id:UUID,limit:int=Query(50,ge=1,le=100),
    tenant:TenantContext=Depends(require_api_action("workflow.schedules.executions.read")),connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.list_scheduled_job_executions(connection,organization_id,job_id,limit)


@router.delete("/{organization_id}/scheduled-jobs/{job_id}",status_code=200)
async def scheduled_job_archive(organization_id:UUID,job_id:UUID,principal:Principal=Depends(get_current_principal),
    tenant:TenantContext=Depends(require_api_action("workflow.schedules.delete")),connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.archive_scheduled_job(connection,organization_id,job_id,principal.user_id)


@router.get("/{organization_id}/approvals")
async def approvals_list(organization_id:UUID,limit:int=Query(50,ge=1,le=100),principal:Principal=Depends(get_current_principal),
    tenant:TenantContext=Depends(require_api_action("workflow.approvals.read")),connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.list_approvals(connection,organization_id,principal.user_id,limit)


@router.get("/{organization_id}/approvals/{approval_id}")
async def approval_detail(organization_id:UUID,approval_id:UUID,principal:Principal=Depends(get_current_principal),
    tenant:TenantContext=Depends(require_api_action("workflow.approvals.detail")),connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.approval_detail(connection,organization_id,principal.user_id,approval_id)


@router.post("/{organization_id}/approvals/{approval_id}/decision")
async def approval_decide(organization_id:UUID,approval_id:UUID,payload:ApprovalDecision,request:Request,
    principal:Principal=Depends(get_current_principal),tenant:TenantContext=Depends(require_api_action("workflow.approvals.decide")),
    connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.decide_approval(connection,organization_id,principal.user_id,approval_id,payload.decision,
        payload.note,getattr(request.state,"correlation_id",None))


@router.post("/{organization_id}/approvals/{approval_id}/revision")
async def approval_request_revision(organization_id:UUID,approval_id:UUID,payload:ApprovalRevisionRequest,request:Request,
    principal:Principal=Depends(get_current_principal),tenant:TenantContext=Depends(require_api_action("workflow.approvals.revision")),
    connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.request_approval_revision(connection,organization_id,principal.user_id,approval_id,payload.reason,
        getattr(request.state,"correlation_id",None))


@router.post("/{organization_id}/approvals/{approval_id}/delegate")
async def approval_delegate(organization_id:UUID,approval_id:UUID,payload:ApprovalDelegateRequest,request:Request,
    principal:Principal=Depends(get_current_principal),tenant:TenantContext=Depends(require_api_action("workflow.approvals.delegate")),
    connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.delegate_approval(connection,organization_id,principal.user_id,approval_id,payload.delegate_user_id,
        payload.reason,getattr(request.state,"correlation_id",None))


@router.post("/{organization_id}/approvals/{approval_id}/resubmit")
async def approval_resubmit(organization_id:UUID,approval_id:UUID,payload:ApprovalResubmitRequest,request:Request,
    principal:Principal=Depends(get_current_principal),tenant:TenantContext=Depends(require_api_action("workflow.approvals.resubmit")),
    connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.resubmit_approval(connection,organization_id,principal.user_id,approval_id,payload.request_payload,
        getattr(request.state,"correlation_id",None))


@router.get("/{organization_id}/dead-letters")
async def dead_letters_list(organization_id:UUID,limit:int=Query(50,ge=1,le=100),
    tenant:TenantContext=Depends(require_api_action("workflow.dead_letters.read")),connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.list_dead_letters(connection,organization_id,limit)


@router.get("/{organization_id}/dead-letters/{resource_type}/{resource_id}/history")
async def dead_letter_history(organization_id:UUID,resource_type:Literal["event","workflow_run","scheduled_job"],resource_id:UUID,
    limit:int=Query(50,ge=1,le=100),tenant:TenantContext=Depends(require_api_action("workflow.dead_letters.history")),
    connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.get_dead_letter_history(connection,organization_id,resource_type,resource_id,limit)


@router.post("/{organization_id}/dead-letters/{resource_type}/{resource_id}/replay")
async def dead_letter_replay(organization_id:UUID,resource_type:Literal["event","workflow_run","scheduled_job"],resource_id:UUID,
    payload:DeadLetterActionRequest,request:Request,principal:Principal=Depends(get_current_principal),
    tenant:TenantContext=Depends(require_api_action("workflow.dead_letters.replay")),connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.act_on_dead_letter(connection,organization_id,principal.user_id,resource_type,resource_id,
        "replayed",payload.reason,payload.idempotency_key,getattr(request.state,"correlation_id",None))


@router.post("/{organization_id}/dead-letters/{resource_type}/{resource_id}/resolve")
async def dead_letter_resolve(organization_id:UUID,resource_type:Literal["event","workflow_run","scheduled_job"],resource_id:UUID,
    payload:DeadLetterActionRequest,request:Request,principal:Principal=Depends(get_current_principal),
    tenant:TenantContext=Depends(require_api_action("workflow.dead_letters.resolve")),connection:asyncpg.Connection=Depends(get_connection)):
    _assert_tenant(tenant,organization_id)
    return await service.act_on_dead_letter(connection,organization_id,principal.user_id,resource_type,resource_id,
        "resolved",payload.reason,payload.idempotency_key,getattr(request.state,"correlation_id",None))
