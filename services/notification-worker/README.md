# Notification & Workflow Worker

Phase 09 uses the existing FastAPI process and the existing `salesx-api` Railway service. The durable dispatcher is started from the API lifespan in `services/api/app/services/workflow_worker.py`; it is not a fifth Railway service. A PostgreSQL session advisory lock elects one active dispatcher across API replicas. Work is claimed with `FOR UPDATE SKIP LOCKED`, bounded leases and durable receipts.

## Runtime responsibilities

- Transactional event outbox dispatch with versioned event envelopes, idempotent consumer receipts, correlation IDs and bounded retry/dead-letter state.
- Event-to-notification mapping and event-triggered workflow run creation from active, versioned tenant definitions.
- Scheduled `workflow.trigger` and `notification.create` jobs with IANA timezone validation, recurring next-run calculation, durable execution receipts, run-now support, retry/backoff and lease recovery.
- Durable workflow step progression for registered business actions, conditions, delays, event emission and approval pause/resume.
- Business actions are resolved through `services/api/app/services/workflow_actions.py`; each action validates its schema/version, tenant membership and permission, records an idempotency receipt, then calls an existing FastAPI application service. There is no generic SQL action.
- Notification delivery queue processing for in-app, email and Web Push. Delivery attempts, provider receipts, retry state and terminal failure are stored in Supabase.
- Private Realtime Broadcast for recipient-scoped notification and workflow updates. Clients refresh authoritative state through FastAPI.

## Provider adapters and environment schema

Provider interfaces live in `services/api/app/services/notification_providers.py`. SMTP, Gmail API OAuth2 and Web Push adapters are provider-neutral implementations behind `NotificationProvider`. Select SMTP by default; Gmail OAuth requires the four Google OAuth variables and `NOTIFICATION_EMAIL_PROVIDER=gmail_oauth`. No provider secret is committed or fabricated.

| Variable | Purpose |
|---|---|
| `SMTP_HOST`, `SMTP_PORT` | SMTP server endpoint |
| `SMTP_USERNAME`, `SMTP_PASSWORD` | Optional SMTP authentication |
| `SMTP_FROM_EMAIL`, `SMTP_FROM_NAME` | Sender identity |
| `SMTP_STARTTLS`, `SMTP_TIMEOUT_SECONDS` | SMTP transport policy |
| `VAPID_PUBLIC_KEY` | Browser subscription public key |
| `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT` | Server-side Web Push signing |
| `SUPABASE_PUBLISHABLE_KEY` | Private Realtime connection configuration; FastAPI returns the already-verified session JWT |

The corresponding typed configuration fields are defined in `services/api/app/config.py`. Actual production credentials and provider activation remain deployment configuration; when a provider is not configured, its delivery remains queued with a safe provider-not-configured status rather than using dummy credentials.

## Operator/API surface

The authorized Workflow Center is mounted in Customer, Sales, Supervisor, Company, Distributor, Principal and Super Admin portal routes. It provides workflow definitions, execution history, scheduled jobs and history, approval inbox/decisions, and dead-letter replay/resolve controls according to FastAPI action permissions. Expo Mobile Sales provides the applicable workflow/run/approval inbox and notification inbox. Dead-letter controls remain operator-only.

All durable state is held in the bound SalesX-Ai Supabase project. Web and native clients use the shared typed API client; they do not mutate workflow, schedule, approval, event or notification tables directly.
