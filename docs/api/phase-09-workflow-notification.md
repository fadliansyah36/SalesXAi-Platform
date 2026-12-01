# Phase 09 — Workflow, Scheduling & Notification API

Base path: `/api/v1/organizations/{organization_id}`

All endpoints require a valid SalesX-Ai user session, an active organization context matching `organization_id`, and the action permission listed below. Business mutations are served by FastAPI application services. The browser and Expo clients use `@salesx-ai/api-client`; they must not write workflow, schedule, approval, notification, delivery, or outbox tables directly.

## Workflow definitions and execution

| Method | Path | Required API action |
|---|---|---|
| GET | `/workflow-actions` | `workflow.actions.read` |
| GET | `/workflows` | `workflow.definitions.read` |
| GET | `/workflows/{workflow_id}` | `workflow.definitions.detail` |
| POST | `/workflows` | `workflow.definitions.manage` |
| PATCH | `/workflows/{workflow_id}` | `workflow.definitions.update` |
| PATCH | `/workflows/{workflow_id}/status` | `workflow.definitions.status` |
| GET | `/workflow-runs` | `workflow.runs.read` |
| GET | `/workflow-runs/{run_id}` | `workflow.runs.detail` |
| POST | `/workflows/{workflow_id}/runs` | `workflow.runs.create` |
| POST | `/workflow-runs/{run_id}/cancel` | `workflow.runs.cancel` |

Workflow definitions are versioned per tenant. Trigger types are `manual`, `event` and `schedule`. Supported durable step types are `action`, `condition`, `approval`, `delay` and `event`. Action inputs are validated against the versioned server registry before a definition can be saved and again before execution. Runs and action receipts use tenant-scoped idempotency keys.

## Scheduled jobs

| Method | Path | Required API action |
|---|---|---|
| GET | `/scheduled-jobs` | `workflow.schedules.read` |
| POST | `/scheduled-jobs` | `workflow.schedules.manage` |
| PUT | `/scheduled-jobs/{job_id}` | `workflow.schedules.edit` |
| PATCH | `/scheduled-jobs/{job_id}` | `workflow.schedules.update` |
| POST | `/scheduled-jobs/{job_id}/run` | `workflow.schedules.run` |
| GET | `/scheduled-jobs/{job_id}/executions` | `workflow.schedules.executions.read` |
| DELETE | `/scheduled-jobs/{job_id}` | `workflow.schedules.delete` |

Schedule kinds: `once`, `interval`, `daily`, `weekly`, `monthly`. Calendar schedules require a valid IANA timezone and local wall-clock time. The backend computes and persists the next UTC instant; recurring execution, retries and execution history are owned by the durable worker. DELETE archives a schedule and preserves execution history. Supported job types are deliberately allow-listed: `workflow.trigger` and `notification.create`.

## Approval inbox

| Method | Path | Required API action |
|---|---|---|
| GET | `/approvals` | `workflow.approvals.read` |
| GET | `/approvals/{approval_id}` | `workflow.approvals.detail` |
| POST | `/approvals/{approval_id}/decision` | `workflow.approvals.decide` |
| POST | `/approvals/{approval_id}/revision` | `workflow.approvals.revision` |
| POST | `/approvals/{approval_id}/delegate` | `workflow.approvals.delegate` |
| POST | `/approvals/{approval_id}/resubmit` | `workflow.approvals.resubmit` |

Decisions and revisions require a reason in the request payload. Approvers must be active tenant members, cannot approve their own request, and must be the assigned approver or an unassigned eligible approver. Every transition is recorded in `approval_decision_history`. Workflow approval steps pause in `waiting_approval`; approval resumes the run, rejection fails it, and revision keeps it waiting until requester resubmission and a subsequent decision.

## Dead-letter operator controls

| Method | Path | Required API action |
|---|---|---|
| GET | `/dead-letters` | `workflow.dead_letters.read` |
| POST | `/dead-letters/{resource_type}/{resource_id}/replay` | `workflow.dead_letters.replay` |
| POST | `/dead-letters/{resource_type}/{resource_id}/resolve` | `workflow.dead_letters.resolve` |

Allowed resource types: `event`, `workflow_run`, `scheduled_job`. Requests require both a reason and an idempotency key. Payloads are redacted before display. Replay creates a new event with `replay_of` lineage or safely requeues the failed durable resource. Resolve preserves the failure record and writes an operator audit entry; there is no delete endpoint.

## Notifications and Web Push

| Method | Path | Required API action |
|---|---|---|
| POST | `/realtime-token` | `notification.realtime.token` |
| GET | `/notifications` | `notification.inbox.read` |
| POST | `/notifications/read-all` | `notification.inbox.mark_all_read` |
| PATCH | `/notifications/{notification_id}/read` | `notification.inbox.mark_read` |
| GET | `/notification-preferences` | `notification.preferences.read` |
| PUT | `/notification-preferences` | `notification.preferences.manage` |
| GET | `/push-config` | `notification.push.config` |
| POST | `/push-subscriptions` | `notification.push.subscribe` |
| DELETE | `/push-subscriptions` | `notification.push.unsubscribe` |

Web Push endpoints must use HTTPS and include the browser `p256dh` and `auth` keys. Unsubscribe is scoped to the authenticated user and endpoint hash. Notification deliveries are queued by preference and channel; the worker records attempts, provider receipts, retry/failure state and disables expired push subscriptions on provider 404/410 responses.

## Private Realtime

`POST /realtime-token` returns the already-verified Supabase session JWT only when the server-side Supabase JWT signing and publishable-key configuration is present. It returns private user/tenant topics for notification and workflow changes. Realtime Broadcast is delivery-only: clients refresh the authoritative resource from the FastAPI endpoints above. The private channel policy requires both the authenticated user identity and active organization membership. Clients renew tokens, reconnect with bounded backoff and unsubscribe on unmount/context change.

## Event envelope and producer coverage

The transactional outbox stores `event_type`, positive `schema_version`, `organization_id`, aggregate identity, actor, correlation/idempotency identifiers, occurrence time and a minimal JSON payload. Consumers use `event_inbox` receipts and lease-based dispatch. Producers cover Orders, order approvals/status/returns, SmartTeam visits/shifts/attendance, SmartOrder inventory, promotions/redemptions, and SmartReward approvals/redemptions/points ledger. Private internal event and delivery tables deny direct authenticated client access.

## Provider configuration

Provider interfaces and SMTP, Gmail API OAuth2 and Web Push adapters are in `services/api/app/services/notification_providers.py`; environment fields are defined in `services/api/app/config.py`. Set `NOTIFICATION_EMAIL_PROVIDER=gmail_oauth` only when the four Google OAuth variables are supplied. SMTP remains the default. Required production credentials are intentionally not fabricated or committed. See `services/notification-worker/README.md` for the provider environment contract and existing-service runtime boundary.
