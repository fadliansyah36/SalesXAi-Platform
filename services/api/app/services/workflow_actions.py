from __future__ import annotations

import json
from dataclasses import dataclass
from collections.abc import Awaitable, Callable
from typing import Any, Literal
from uuid import UUID

import asyncpg
from pydantic import BaseModel, ConfigDict, Field
from starlette.requests import Request

from app.errors import APIError
from app.security.dependencies import Principal, TenantContext
from app.services.authorization import authorization_service
from app.services import workflow_notifications
from app.services.smart_order import smart_order_service
from app.schemas.smart_order import OrderDecision, StockMovementWrite, PromotionWrite, PromotionUpdate
from app.schemas.smart_team import LocationCapture
from app.schemas.smart_reward import RewardEarnWrite, RewardFulfillmentWrite
from app.repositories.smart_reward import SmartRewardRepository
from app.services.smart_reward import smart_reward_service
from app.services.smart_reward_approval import smart_reward_approval_service
from app.schemas.smart_reward import RewardRedemptionDecision, RewardApprovalDecision
from app.services.smart_team import smart_team_service


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NotificationCreateInput(StrictInput):
    recipient_user_id: UUID
    title: str = Field(min_length=1, max_length=180)
    category: str = Field(default="workflow", min_length=1, max_length=80)
    body: str = Field(default="", max_length=4000)
    action_url: str | None = Field(default=None, max_length=2048)
    metadata: dict[str, Any] = Field(default_factory=dict)


class SmartTeamVisitAssignInput(StrictInput):
    visit_id: UUID
    sales_profile_id: UUID
    idempotency_key: str = Field(min_length=8, max_length=128)


class SmartTeamVisitCancelInput(StrictInput):
    visit_id: UUID
    reason: str = Field(min_length=3, max_length=500)


class OrderIdInput(StrictInput):
    order_id: UUID


class OrderCancelInput(OrderIdInput):
    reason: str = Field(min_length=5, max_length=1000)


class OrderDecisionInput(OrderIdInput):
    decision: Literal["approved", "rejected", "revision_requested"]
    reason: str | None = Field(default=None, max_length=1000)


class RedemptionIdInput(StrictInput):
    redemption_id: UUID


class RedemptionDecisionInput(RedemptionIdInput):
    decision: Literal["approved", "rejected"]
    reason: str | None = Field(default=None, max_length=1000)


class RewardApprovalDecisionInput(StrictInput):
    approval_id: UUID
    decision: Literal["approved", "rejected"]
    reason: str = Field(min_length=5, max_length=1000)


class PromotionUpdateActionInput(StrictInput):
    promotion_id: UUID
    update: PromotionUpdate


class RewardFulfillmentActionInput(StrictInput):
    redemption_id: UUID
    fulfillment: RewardFulfillmentWrite


class VisitCheckInActionInput(StrictInput):
    visit_id: UUID
    location: LocationCapture
    idempotency_key: str = Field(min_length=8, max_length=128)


class VisitCheckOutActionInput(VisitCheckInActionInput):
    outcome: Literal["productive", "not_productive", "order_taken", "follow_up", "closed", "no_contact"] | None = None
    notes: str | None = Field(default=None, max_length=4000)


@dataclass(frozen=True)
class ActionSpec:
    key: str
    permission: str
    input_model: type[BaseModel]
    description: str
    handler: Callable[..., Awaitable[dict[str, Any]]]


async def _notification_create(connection, organization_id, actor_user_id, payload, tenant):
    notification_id = await workflow_notifications.create_notification(
        connection, organization_id, payload.recipient_user_id, payload.category,
        payload.title, payload.body, payload.action_url, payload.metadata,
    )
    return {"notification_id": str(notification_id) if notification_id else None}


async def _order_submit(connection, organization_id, actor_user_id, payload, tenant):
    return await smart_order_service.submit_order(
        connection, organization_id, tenant, actor_user_id, payload.order_id
    )


async def _order_cancel(connection, organization_id, actor_user_id, payload, tenant):
    return await smart_order_service.cancel_order(
        connection, organization_id, tenant, actor_user_id, payload.order_id,
        payload.reason,
    )


async def _order_decision(connection, organization_id, actor_user_id, payload, tenant):
    decision = OrderDecision(decision=payload.decision, reason=payload.reason)
    return await smart_order_service.decide_order(
        connection, organization_id, tenant, actor_user_id, payload.order_id,
        decision,
    )


async def _redemption_cancel(connection, organization_id, actor_user_id, payload, tenant):
    smart_reward_service._tenant(organization_id,tenant)
    repository = SmartRewardRepository(connection)
    return await smart_reward_service.cancel_redemption(
        repository, organization_id, actor_user_id, payload.redemption_id
    )


async def _redemption_decide(connection, organization_id, actor_user_id, payload, tenant):
    smart_reward_service._tenant(organization_id,tenant)
    repository = SmartRewardRepository(connection)
    decision = RewardRedemptionDecision(
        decision=payload.decision, reason=payload.reason or "Workflow action"
    )
    return await smart_reward_service.decide_redemption(
        repository, organization_id, actor_user_id, payload.redemption_id,
        decision,
    )



def _worker_request_and_principal(actor_user_id: UUID):
    scope={"type":"http","asgi":{"version":"3.0"},"http_version":"1.1","method":"POST",
        "scheme":"https","path":"/internal/workflow-action","raw_path":b"/internal/workflow-action",
        "query_string":b"","headers":[(b"user-agent",b"SalesXAi durable workflow worker")],
        "client":("127.0.0.1",0),"server":("salesx-internal",443)}
    request=Request(scope)
    request.state.correlation_id=None
    principal=Principal(user_id=actor_user_id,email=None,display_name=None,
        session_id=UUID(int=0),claims={"source":"workflow_worker"})
    return request,principal


async def _smartteam_visit_assign(connection,organization_id,actor_user_id,payload,tenant):
    request,principal=_worker_request_and_principal(actor_user_id)
    smart_team_service._tenant(organization_id,tenant)
    result=await smart_team_service.assign_visit(connection,request,organization_id,tenant,principal,
        payload.visit_id,payload.sales_profile_id,payload.idempotency_key)
    return dict(result)


async def _smartteam_visit_cancel(connection,organization_id,actor_user_id,payload,tenant):
    request,principal=_worker_request_and_principal(actor_user_id)
    smart_team_service._tenant(organization_id,tenant)
    result=await smart_team_service.cancel_visit(connection,request,organization_id,tenant,principal,
        payload.visit_id,payload.reason)
    return dict(result)


async def _reward_approval_decide(connection, organization_id, actor_user_id, payload, tenant):
    smart_reward_service._tenant(organization_id,tenant)
    repository = SmartRewardRepository(connection)
    decision = RewardApprovalDecision(
        decision=payload.decision, reason=payload.reason
    )
    return await smart_reward_approval_service.decide(
        repository, organization_id, actor_user_id, payload.approval_id, decision
    )


async def _stock_move(connection, organization_id, actor_user_id, payload, tenant):
    return await smart_order_service.move_stock(connection, organization_id, tenant, actor_user_id, payload)


async def _promotion_create(connection, organization_id, actor_user_id, payload, tenant):
    return await smart_order_service.create_promotion(connection, organization_id, tenant, actor_user_id, payload)


async def _promotion_update(connection, organization_id, actor_user_id, payload, tenant):
    return await smart_order_service.update_promotion(
        connection, organization_id, tenant, actor_user_id, payload.promotion_id, payload.update
    )


async def _reward_points_issue(connection, organization_id, actor_user_id, payload, tenant):
    smart_reward_service._tenant(organization_id, tenant)
    return await smart_reward_service.issue_points(
        SmartRewardRepository(connection), organization_id, actor_user_id, payload
    )


async def _reward_redemption_fulfill(connection, organization_id, actor_user_id, payload, tenant):
    smart_reward_service._tenant(organization_id, tenant)
    return await smart_reward_service.fulfill_redemption(
        SmartRewardRepository(connection), organization_id, actor_user_id,
        payload.redemption_id, payload.fulfillment
    )


async def _smartteam_visit_check_in(connection, organization_id, actor_user_id, payload, tenant):
    request, principal = _worker_request_and_principal(actor_user_id)
    result = await smart_team_service.check_in(
        connection, request, organization_id, tenant, principal, payload.visit_id,
        payload.location.model_dump(), payload.idempotency_key
    )
    return dict(result)


async def _smartteam_visit_check_out(connection, organization_id, actor_user_id, payload, tenant):
    request, principal = _worker_request_and_principal(actor_user_id)
    result = await smart_team_service.check_out(
        connection, request, organization_id, tenant, principal, payload.visit_id,
        payload.location.model_dump(), payload.outcome, payload.notes, payload.idempotency_key
    )
    return dict(result)


ACTION_REGISTRY: dict[str, ActionSpec] = {
    spec.key: spec for spec in (
        ActionSpec("notification.create", "notification:manage", NotificationCreateInput,
                   "Create a recipient-scoped notification.", _notification_create),
        ActionSpec("smartteam.visit.assign", "smartteam:visit:manage", SmartTeamVisitAssignInput,
                   "Assign a SmartTeam visit through its application service.", _smartteam_visit_assign),
        ActionSpec("smartteam.visit.cancel", "smartteam:visit:manage", SmartTeamVisitCancelInput,
                   "Cancel a SmartTeam visit through its application service.", _smartteam_visit_cancel),
        ActionSpec("smartorder.order.submit", "commerce:order:create", OrderIdInput,
                   "Submit an order through SmartOrder.", _order_submit),
        ActionSpec("smartorder.order.cancel", "commerce:order:cancel", OrderCancelInput,
                   "Cancel an order through SmartOrder.", _order_cancel),
        ActionSpec("smartorder.order.decision", "commerce:order:approve", OrderDecisionInput,
                   "Apply an order approval decision through SmartOrder.", _order_decision),
        ActionSpec("smartreward.redemption.cancel", "smartreward:redemption:create", RedemptionIdInput,
                   "Cancel a redemption through SmartReward ledger compensation.", _redemption_cancel),
        ActionSpec("smartreward.redemption.decide", "smartreward:redemption:approve", RedemptionDecisionInput,
                   "Decide a reward redemption through SmartReward.", _redemption_decide),
        ActionSpec("smartreward.approval.decide", "smartreward:approval:decide", RewardApprovalDecisionInput,
                   "Decide a SmartReward approval through SmartReward.", _reward_approval_decide),
        ActionSpec("smartorder.stock.move", "commerce:inventory:manage", StockMovementWrite,
                   "Move stock through the SmartOrder inventory application service with an idempotency key.", _stock_move),
        ActionSpec("smartorder.promotion.create", "commerce:promotion:manage", PromotionWrite,
                   "Create a validated promotion through the SmartOrder application service.", _promotion_create),
        ActionSpec("smartorder.promotion.update", "commerce:promotion:manage", PromotionUpdateActionInput,
                   "Update a promotion through the SmartOrder application service.", _promotion_update),
        ActionSpec("smartteam.visit.check_in", "smartteam:visit:execute", VisitCheckInActionInput,
                   "Check in to an assigned visit through the SmartTeam application service.", _smartteam_visit_check_in),
        ActionSpec("smartteam.visit.check_out", "smartteam:visit:execute", VisitCheckOutActionInput,
                   "Check out of an assigned visit through the SmartTeam application service.", _smartteam_visit_check_out),
        ActionSpec("smartreward.points.issue", "smartreward:earn:issue", RewardEarnWrite,
                   "Issue eligible points through the SmartReward ledger application service.", _reward_points_issue),
        ActionSpec("smartreward.redemption.fulfill", "smartreward:redemption:fulfill", RewardFulfillmentActionInput,
                   "Fulfil an approved reward redemption through the SmartReward application service.", _reward_redemption_fulfill),
    )
}


def describe_actions() -> list[dict[str, Any]]:
    return [{
        "action_key": item.key,
        "permission": item.permission,
        "description": item.description,
        "input_schema": item.input_model.model_json_schema(),
    } for item in ACTION_REGISTRY.values()]


async def execute_registered_action(
    connection: asyncpg.Connection,
    organization_id: UUID,
    actor_user_id: UUID,
    action_key: str,
    raw_input: dict[str, Any],
    expected_version: int = 1,
) -> dict[str, Any]:
    spec = ACTION_REGISTRY.get(action_key)
    if spec is None:
        raise APIError(422, "workflow_action_not_registered", "The requested action is not registered.")
    from jsonschema import Draft202012Validator
    registry = await connection.fetchrow(
        """select version,required_permission,input_schema,output_schema,enabled
           from public.workflow_action_registry where action_key=$1""",action_key)
    if registry is None or not registry["enabled"] or registry["version"] != expected_version:
        raise APIError(409,"workflow_action_version_unavailable","The workflow action version is no longer enabled.")
    if registry["required_permission"] != spec.permission:
        raise APIError(500,"workflow_action_permission_contract_mismatch","The action permission registry is inconsistent.")
    try:
        payload = spec.input_model.model_validate(raw_input)
        input_errors=list(Draft202012Validator(registry["input_schema"]).iter_errors(raw_input))
        if input_errors: raise ValueError(input_errors[0].message)
    except Exception as exc:
        raise APIError(422, "workflow_action_input_invalid", "The action input does not match its registered schema.") from exc

    memberships = await authorization_service.find_active_memberships(
        connection, actor_user_id, organization_id
    )
    if len(memberships) != 1:
        raise APIError(403, "workflow_action_actor_membership_required", "The workflow actor must have one active membership in this tenant.")
    membership = memberships[0]
    allowed = await authorization_service.has_tenant_permission(
        connection, actor_user_id, membership["membership_id"],
        organization_id, membership["branch_id"], spec.permission,
        {"organization_id": str(organization_id)},
    )
    if not allowed:
        raise APIError(403, "workflow_action_permission_denied", "The workflow actor is not authorized for this business action.")
    tenant = TenantContext(
        organization_id=organization_id,
        membership_id=membership["membership_id"],
        branch_id=membership["branch_id"],
        organization_name=membership["organization_name"],
    )
    result = await spec.handler(connection, organization_id, actor_user_id, payload, tenant)
    output=json.loads(json.dumps(result, default=str))
    output_errors=list(Draft202012Validator(registry["output_schema"]).iter_errors(output))
    if output_errors:
        raise APIError(500,"workflow_action_output_invalid","The registered action returned data outside its output schema.")
    return output
