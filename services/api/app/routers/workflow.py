from datetime import datetime, time
from typing import Literal
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, model_validator

from app.db import get_connection
from app.errors import APIError
from app.security.dependencies import Principal, TenantContext, get_current_principal, require_api_action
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
    note: str | None = Field(default=None,max_length=1000)


class WorkflowDefinitionCreate(BaseModel):
    workflow_key: str = Field(min_length=2,max_length=100,pattern=r"^[a-z0-9][a-z0-9._-]+$")
    name: str = Field(min_length=1,max_length=160)
    description: str | None = Field(default=None,max_length=2000)
    trigger_type: Literal["manual","event","schedule"] = "manual"
    trigger_config: dict = Field(default_factory=dict)
    definition: dict


class WorkflowStatusUpdate(BaseModel):
    status: Literal["active","paused","archived"]


class ScheduledJobCreate(BaseModel):
    job_key: str = Field(min_length=2,max_length=120,pattern=r"^[a-z0-9][a-z0-9._-]+$")
    job_type: str = Field(min_length=2,max_length=120)
    schedule_kind: Literal["once","interval","daily","weekly","monthly"]
    timezone: str = Field(default="UTC",min_length=1,max_length=80)
    local_time: time | None = None
    interval_seconds: int | None = Field(default=None,ge=30,le=2592000)
    day_of_week: int | None = Field(default=None,ge=0,le=6)
    day_of_month: int | None = Field(default=None,ge=1,le=31)
    next_run_at: datetime
    parameters: dict = Field(default_factory=dict)
    max_attempts: int = Field(default=8,ge=1,le=50)

    @model_validator(mode="after")
    def validate_schedule(self):
        if self.next_run_at.tzinfo is None or self.next_run_at.utcoffset() is None:
            raise ValueError("next_run_at must include a timezone offset.")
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


@router.get("/{organization_id}/notifications")
async def notifications_list(organization_id:UUID,limit:int=Query(50,ge=1,le=100),unread_only:bool=False,
    principal:Principal=Depends(get_current_principal),
    tenant:TenantContext=Depends(require_api_action("notification.inbox.read")),
    connection:asyncpg.Connection=Depends(get_connection)):
    if tenant.organization_id!=organization_id: raise APIError(403,"organization_context_mismatch","The requested organization does not match the active tenant context.")
    return await service.list_notifications(connection,organization_id,principal.user_id,limit,unread_only)


@router.post("/{organization_id}/notifications/read-all")
async def notifications_mark_all_read(organization_id:UUID,
    principal:Principal=Depends(get_current_principal),
    tenant:TenantContext=Depends(require_api_action("notification.inbox.mark_all_read")),
    connection:asyncpg.Connection=Depends(get_connection)):
    if tenant.organization_id!=organization_id: raise APIError(403,"organization_context_mismatch","The requested organization does not match the active tenant context.")
    return await service.mark_all_notifications_read(connection,organization_id,principal.user_id)


@router.patch("/{organization_id}/notifications/{notification_id}/read")
async def notifications_mark_read(organization_id:UUID,notification_id:UUID,
    principal:Principal=Depends(get_current_principal),
    tenant:TenantContext=Depends(require_api_action("notification.inbox.mark_read")),
    connection:asyncpg.Connection=Depends(get_connection)):
    if tenant.organization_id!=organization_id: raise ValueError("Organization context mismatch.")
    return await service.mark_notification_read(connection,organization_id,principal.user_id,notification_id)


@router.get("/{organization_id}/notification-preferences")
async def notification_preferences_list(organization_id:UUID,
    principal:Principal=Depends(get_current_principal),
    tenant:TenantContext=Depends(require_api_action("notification.preferences.read")),
    connection:asyncpg.Connection=Depends(get_connection)):
    if tenant.organization_id!=organization_id: raise ValueError("Organization context mismatch.")
    return await service.list_preferences(connection,organization_id,principal.user_id)


@router.put("/{organization_id}/notification-preferences")
async def notification_preferences_save(organization_id:UUID,payload:NotificationPreferenceWrite,
    principal:Principal=Depends(get_current_principal),
    tenant:TenantContext=Depends(require_api_action("notification.preferences.manage")),
    connection:asyncpg.Connection=Depends(get_connection)):
    if tenant.organization_id!=organization_id: raise ValueError("Organization context mismatch.")
    return await service.save_preference(connection,organization_id,principal.user_id,payload.model_dump())


@router.get("/{organization_id}/workflows")
async def workflows_list(organization_id:UUID,limit:int=Query(50,ge=1,le=100),
    tenant:TenantContext=Depends(require_api_action("workflow.definitions.read")),
    connection:asyncpg.Connection=Depends(get_connection)):
    if tenant.organization_id!=organization_id: raise ValueError("Organization context mismatch.")
    return await service.list_workflow_definitions(connection,organization_id,limit)


@router.get("/{organization_id}/workflow-runs")
async def workflow_runs_list(organization_id:UUID,limit:int=Query(50,ge=1,le=100),
    principal:Principal=Depends(get_current_principal),
    tenant:TenantContext=Depends(require_api_action("workflow.runs.read")),
    connection:asyncpg.Connection=Depends(get_connection)):
    if tenant.organization_id!=organization_id: raise ValueError("Organization context mismatch.")
    return await service.list_workflow_runs(connection,organization_id,principal.user_id,limit)


@router.post("/{organization_id}/workflows/{workflow_id}/runs",status_code=202)
async def workflow_run_create(organization_id:UUID,workflow_id:UUID,payload:WorkflowRunCreate,
    principal:Principal=Depends(get_current_principal),
    tenant:TenantContext=Depends(require_api_action("workflow.runs.create")),
    connection:asyncpg.Connection=Depends(get_connection)):
    if tenant.organization_id!=organization_id: raise ValueError("Organization context mismatch.")
    return await service.create_workflow_run(connection,organization_id,principal.user_id,workflow_id,payload.model_dump(),None)


@router.post("/{organization_id}/workflow-runs/{run_id}/cancel")
async def workflow_run_cancel(organization_id:UUID,run_id:UUID,
    principal:Principal=Depends(get_current_principal),
    tenant:TenantContext=Depends(require_api_action("workflow.runs.cancel")),
    connection:asyncpg.Connection=Depends(get_connection)):
    if tenant.organization_id!=organization_id: raise ValueError("Organization context mismatch.")
    return await service.cancel_workflow_run(connection,organization_id,principal.user_id,run_id)



@router.post("/{organization_id}/workflows",status_code=201)
async def workflow_definition_create(organization_id:UUID,payload:WorkflowDefinitionCreate,
    principal:Principal=Depends(get_current_principal),
    tenant:TenantContext=Depends(require_api_action("workflow.definitions.manage")),
    connection:asyncpg.Connection=Depends(get_connection)):
    if tenant.organization_id!=organization_id: raise APIError(403,"organization_context_mismatch","The requested organization does not match the active tenant context.")
    return await service.create_workflow_definition(connection,organization_id,principal.user_id,payload.model_dump())


@router.patch("/{organization_id}/workflows/{workflow_id}/status")
async def workflow_definition_status(organization_id:UUID,workflow_id:UUID,payload:WorkflowStatusUpdate,
    principal:Principal=Depends(get_current_principal),
    tenant:TenantContext=Depends(require_api_action("workflow.definitions.status")),
    connection:asyncpg.Connection=Depends(get_connection)):
    if tenant.organization_id!=organization_id: raise APIError(403,"organization_context_mismatch","The requested organization does not match the active tenant context.")
    return await service.update_workflow_definition_status(connection,organization_id,principal.user_id,workflow_id,payload.status)


@router.get("/{organization_id}/scheduled-jobs")
async def scheduled_jobs_list(organization_id:UUID,limit:int=Query(50,ge=1,le=100),
    tenant:TenantContext=Depends(require_api_action("workflow.schedules.read")),
    connection:asyncpg.Connection=Depends(get_connection)):
    if tenant.organization_id!=organization_id: raise APIError(403,"organization_context_mismatch","The requested organization does not match the active tenant context.")
    return await service.list_scheduled_jobs(connection,organization_id,limit)


@router.post("/{organization_id}/scheduled-jobs",status_code=201)
async def scheduled_job_create(organization_id:UUID,payload:ScheduledJobCreate,
    principal:Principal=Depends(get_current_principal),
    tenant:TenantContext=Depends(require_api_action("workflow.schedules.manage")),
    connection:asyncpg.Connection=Depends(get_connection)):
    if tenant.organization_id!=organization_id: raise APIError(403,"organization_context_mismatch","The requested organization does not match the active tenant context.")
    return await service.create_scheduled_job(connection,organization_id,principal.user_id,payload.model_dump())


@router.patch("/{organization_id}/scheduled-jobs/{job_id}")
async def scheduled_job_update(organization_id:UUID,job_id:UUID,payload:ScheduledJobEnabled,
    tenant:TenantContext=Depends(require_api_action("workflow.schedules.update")),
    connection:asyncpg.Connection=Depends(get_connection)):
    if tenant.organization_id!=organization_id: raise APIError(403,"organization_context_mismatch","The requested organization does not match the active tenant context.")
    return await service.set_scheduled_job_enabled(connection,organization_id,job_id,payload.enabled)


@router.get("/{organization_id}/approvals")
async def approvals_list(organization_id:UUID,limit:int=Query(50,ge=1,le=100),
    principal:Principal=Depends(get_current_principal),
    tenant:TenantContext=Depends(require_api_action("workflow.approvals.read")),
    connection:asyncpg.Connection=Depends(get_connection)):
    if tenant.organization_id!=organization_id: raise ValueError("Organization context mismatch.")
    return await service.list_approvals(connection,organization_id,principal.user_id,limit)


@router.post("/{organization_id}/approvals/{approval_id}/decision")
async def approval_decide(organization_id:UUID,approval_id:UUID,payload:ApprovalDecision,
    principal:Principal=Depends(get_current_principal),
    tenant:TenantContext=Depends(require_api_action("workflow.approvals.decide")),
    connection:asyncpg.Connection=Depends(get_connection)):
    if tenant.organization_id!=organization_id: raise ValueError("Organization context mismatch.")
    return await service.decide_approval(connection,organization_id,principal.user_id,approval_id,payload.decision,payload.note)
