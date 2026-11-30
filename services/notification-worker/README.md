# Notification & Workflow Worker

Phase 09 durable dispatcher implementation currently runs from the FastAPI lifespan in `services/api/app/services/workflow_worker.py`. It uses a PostgreSQL advisory lock to ensure one active dispatcher across API replicas and `FOR UPDATE SKIP LOCKED` leases for safe concurrent claiming.

Current handlers:
- Transactional event outbox dispatch with idempotent consumer receipts.
- Event-triggered workflow run creation from active, versioned tenant definitions.
- Scheduled `workflow.trigger` and `notification.create` jobs with durable execution receipts, timezone-aware recurrence, bounded retry and lease recovery.
- Durable workflow step progression for registered notification actions, event emission, conditions, delays and approval pause/resume.
- In-app notification creation with recipient membership and preference checks; private Realtime Broadcast is delivered only to the recipient's tenant/user topic.

External email and push provider adapters, additional business action handlers, worker-specific deployment isolation and operator-facing dead-letter replay controls remain Phase 09 work. No provider credentials or mock integrations are embedded.
