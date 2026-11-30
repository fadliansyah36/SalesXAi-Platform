# EXECUTION SNAPSHOT — 2026-11-30 (Phase 08 continuation)

## Latest verified continuation — Phase 08 Analytics & Reporting + portal routing

- Source branch: `main`; implementation head before this documentation update: `0e4fcb2787893c9adc4cc65f5ea7c07cb4b6cc49`; continuation commits: `15c74172db496b9c3ce4fe4b59ab975acc580dd6`, `d6ea59eeb3d31a9763f38b0c8b1d531ad2743869`, `a064055ce10edd6357203df3fa8290a41f981fbe`, `93fbaf4bcdc2ca72bbf565b0d9af146ff6effdca`, `bafc1c60bdb6d3da78ffd5a63ce47faaa6303e2f`, `34402e77c535b65ef9e82e8a5a9bc1a0c3daa600`, `0e4fcb2787893c9adc4cc65f5ea7c07cb4b6cc49`.
- Sales public login excludes Super Admin destinations when resolving a signed-in account portal destination. Direct `/super-admin` entry remains separate.
- Portal handoff failure no longer falls back to a cross-origin destination without a one-time session ticket; it emits a same-origin UI event and remains on the current origin. Users with no authorized portal likewise remain in place rather than being bounced across portal roots.
- Phase 08 remains **IN_PROGRESS**. Existing KPI aggregation, private CSV export lifecycle, signed download, scheduler, and Web/Expo consumers remain present. This continuation corrects non-additive KPI card rollups and removes Super Admin from public portal destination resolution.
- KPI card semantics: additive metrics sum across the selected period; `inventory.available` and `outlets.covered` use the latest period snapshot instead of summing daily snapshots.
- Public portal destinations are Sales, Customer, Company, Distributor, Principal and Supervisor. Super Admin is not exposed as a selectable destination or as an `/admin` alias; its dedicated `/super-admin` path remains directly addressable and still requires Super Admin route and backend authorization.
- Landing-page copy no longer advertises Platform Super Admin as a public destination. Public login has no Super Admin entry.
- Live Supabase project `eyofuiyxalbehbqoaeny`: **121 applied migrations**, latest `20261130123408`; 89/89 public tables have RLS. The `analytics-private` Storage bucket is private, CSV-only and limited to 50 MiB.
- Live project currently has zero organizations, Auth users, KPI snapshots, report runs, report exports, scheduled jobs, job executions and report access events. No synthetic persistent tenant or identity was created. A rollback-only SQL exercise inserted a temporary Asia/Jakarta organization, executed `analytics_refresh_daily_metrics`, `analytics_refresh_scoped_daily_metrics`, `analytics_refresh_scoped_aux_metrics` and `analytics_refresh_period_rollups`, then rolled back; the post-check confirmed zero persisted validation organizations. This proves the refresh functions execute on an empty tenant, not data-formula accuracy against populated business fixtures. Authenticated tenant-level E2E remains unavailable.
- Existing phase code includes daily/scoped KPI refresh and weekly/monthly rollups; API scheduler uses advisory lock, leases, retries and organization timezone; export worker uses row-level claim, private Storage, retry and retention cleanup; download endpoint authorizes tenant/scope and issues 60-second signed URLs.
- Web Analytics consumers: Company, Supervisor, Sales, Distributor and Principal. Expo consumer: Mobile Sales. Customer remains not applicable to Analytics permissions in the current role model.
- SMTP and Google OAuth credentials remain deployment-pending. No placeholder secrets, new database or Railway service were added.
- Security Advisor: 0 lints; Health Advisor: 0 lints. Performance Advisor: 273 informational unused-index notices; no unindexed-FK lint was returned. The unused-index notices are not treated as a reason to drop phase indexes on an empty business dataset.
- Railway continuation status: all four canonical services are now `SUCCESS`: `salesx-api`, `salesx-website`, `salesx-customer` and `salesx-company`. The Company grouped build completed all five Next.js apps (Company, Distributor, Principal, Supervisor and Super Admin), including type validation and standalone image assembly. Website and Customer deployment records are also `SUCCESS`.
- Railway API diagnosis exposed a Python `SyntaxError` in `services/api/app/services/analytics_scheduler.py` at the scheduler retry SQL string (line 147), which had prevented FastAPI startup despite the prior image build succeeding. Fixed the SQL string quoting and added `python -m compileall -q app` plus `from app.main import app` import validation to `services/api/Dockerfile`. The new API image passed those build-time checks; runtime logs confirm `Application startup complete`, `analytics_scheduler_started`, and `GET /readyz` returned HTTP 200. The API deployment `b328a8ac-6a5c-4cd1-aea9-3a64ad70c8b8` is `SUCCESS`.
- The pre-existing extra `@salesx-ai/mobile-sales` Railway service reports `FAILED`; it is outside the four-service topology in ADR-004 and was not created or modified here. The mobile Expo app remains a separate native build target; do not infer a Railway deployment from its source integration.
- 28 Phase 08 migrations are present in `supabase/migrations/` and included in the 121 applied migrations. A new selected-period KPI semantics migration was applied in this continuation; see the 2026-11-30 addendum below.
- Deployment evidence is limited to the four canonical Railway services and the healthcheck/runtime log evidence above. No authenticated business user or tenant exists in the bound project, so live KPI scope/tenant authorization, queued CSV export/download, and a scheduled job execution cannot yet be exercised end-to-end without introducing synthetic persistent identities/data. The rollback-only refresh SQL exercise is not a substitute for populated-data formula or export lifecycle validation. Phase 08 remains **IN_PROGRESS** until the authenticated report export, signed-download and scheduled-refresh lifecycle can be verified end-to-end against an active tenant.
- Next phase after Phase 08 completion: **Phase 09 — Workflow Engine, Scheduling, Notifications & Durable Jobs**.

---

## 2026-11-30 addendum — exact-period KPI, report visibility and portal deep links

- Latest repository `main` commit at this tracker update: `17c65ff6aa565d2a964d4467bdd20f67836239f3`.
- Additional implementation commits in this continuation:
  - `6c057f112ef9861287d0044929adfeab287d211c` — selected-period KPI migration authored.
  - `f3428322a2a193b1fb6803cf2342c348c945c14e` and `9407140f86582708236c25b97ba54d64e42eb8e7` — SQL function corrected to return empty-period coverage and enforce caller scope.
  - `0640e76045d9662cbe73630c622817eb7f46c9d0` — dashboard repository now uses the canonical period function; report history no longer grants visibility merely because the current user requested the report.
  - `ac4bd47bdc8a643cced34ed9c2729d537f94e46e` and `b65b0ace86b11eedab30f6404ec0625f23051b8a` — API-hosted scheduler export and analytics worker export now use the same period/scope KPI function.
  - `8af8ae161870d527b33e0d34f079d5c2018e658a`, `119765257e477b3380c6f08fe492ee89d66a975e`, `0dcea8b8eab85afce1d6721b7ce81f9e61e33f1f`, `bf27083d65cadbc5aaf936d10f284b1eab6edfa5` — portal deep-link mapping and recoverable guard corrections.
  - `f9e1c51ad2015a7f7c16d72657a438850ed95f40` — Expo analytics response types inferred from the shared typed API client, removing an undeclared direct package dependency.
  - `e3ef7371d04afb286613be5d4c7e87caffb71bc6` and `b6cbee693a85aa38e31a7b270a93c61f60e374b8` — migration filename aligned with the exact live Supabase version.
  - `17c65ff6aa565d2a964d4467bdd20f67836239f3` — live migration ledger reconciliation.
- Migration `20261130121650_p08_exact_period_metric_semantics.sql` is applied and appears in live `schema_migrations`. It exposes one canonical SQL function for dashboard and CSV data: selected-period sums for additive metrics, latest-value semantics for non-additive metrics, and distinct outlet coverage over the requested period in the organization's timezone. It checks active membership, `analytics:dashboard:read`, tenant and exact scope assignment. Execution is revoked from `anon` and `authenticated`; only `service_role` can execute it.
- API repository `dashboard_metrics`, API scheduler export and standalone analytics worker export now call the same SQL function with the report actor as the authorization subject. Report list no longer has a `requested_by = current_user` shortcut around scope permission.
- Portal path resolver now handles Sales prefixes exactly and preserves sub-path suffixes for Customer and Company routes when mapping across the canonical origins. Route guard resets after unauthenticated/access-allowed states and failed handoff, and does not hand off to the same portal. Super Admin remains omitted from public selectable portal destinations and remains a direct protected Company-origin route per ADR-006.
- Expo Analytics no longer imports response types directly from `@salesx-ai/api-contracts`; it derives response types from `createAnalyticsApi`, matching the Web pattern and the package dependencies declared by the Expo app.
- Supabase live reconciliation: **121 migrations total; 28 Phase 08 migrations; latest 20261130123408**. The function privilege check returned `anon=false`, `authenticated=false`, `service_role=true`. A transaction-only Asia/Jakarta organization invocation returned zero rows on an empty tenant and rolled back successfully.
- GitHub combined status for commit `b6cbee693a85aa38e31a7b270a93c61f60e374b8` reported success for Website, Customer, Company, API and the existing mobile-sales status context. This is CI/status evidence only; it is not a new production deployment assertion.
- **Phase 08 remains IN_PROGRESS, not COMPLETED.** Bound Supabase still has zero organizations and zero Auth users. Therefore populated KPI formula correctness across real branch/team/territory/salesperson fixtures, report queue -> private Storage upload -> signed download, actual failure/retry paths, and scheduler execution for an active tenant cannot be truthfully claimed as end-to-end validated. No persistent fake tenant/user/data was created. Expo typecheck/build and all eight portal production builds are now CI-verified; runtime cross-origin handoff still lacks an active authenticated user to exercise it end-to-end.
- Next phase after closure remains **Phase 09 — Workflow, Scheduling & Notification Foundation**, per root `AGENTS.md`, ADR-005 and Engineering Execution Master Plan v1.0. Phase 09 has not been started.


### Additional salesperson export permission — 2026-11-30

- Migration `20261130122304_p08_salesperson_scoped_report_export.sql` applied to Supabase project `eyofuiyxalbehbqoaeny`.
- Grants `analytics:reports:read` and `analytics:reports:manage` to `sales_rep`, enabling the already integrated Expo and Web export/history controls for a salesperson's own scope. Existing API scope checks and report list/download ownership checks remain mandatory; this does not grant tenant-wide reporting to a salesperson.
- Live SQL permission check confirms `sales_rep` has `analytics:dashboard:read`, `analytics:reports:read` and `analytics:reports:manage`.
- Current migration totals: **121 total; 28 Phase 08**. Phase 08 remains **IN_PROGRESS** because no actual tenant or Auth user exists in the bound project, so authenticated end-to-end report creation, worker upload, signed download and scheduled refresh cannot be exercised against live tenant data.


## Phase 03 final closure — historical execution record

Decision: Phase 03 — COMPLETED.

The canonical Master Data implementation was closed before Phase 04 began. Next phase recorded by the execution plan: Phase 04 — SmartTeam: Visit, Attendance & Sales Operations. This historical closure record is retained while Phase 08 is the active phase.


## 2026-11-30 hierarchy scope continuation

- Repository main code commit at this tracker update: `95a3aac64cd2c836612b1553b21772cdf839bc42`; this tracker commit itself records the current evidence and will become the new main head.
- `services/api/app/repositories/analytics.py` now expands Analytics scopes using the tenant → branch → team/territory → salesperson hierarchy. Tenant roles see tenant and all descendants; branch supervisors see their branch and descendant teams, territories and active sales profiles; team and territory assignments can see their assigned users; sales reps remain restricted to their own user scope.
- `can_access_scope`, dashboard `list_scopes`, report history and signed-download authorization use the same hierarchy semantics. A branch supervisor cannot access a team outside the assigned branch. Report-owner status alone is not an authorization bypass.
- Migration `20261130123408_p08_analytics_hierarchy_scope_access.sql` applied to the bound Supabase project and is present in live migration history. It replaces the canonical period function with hierarchy-aware checks and resolves outlet coverage by branch/team/territory profile attribution.
- Rollback-only SQL calculation evidence:
  - Daily additive snapshots 2 + 3 return monthly `orders.count=5`.
  - Non-additive inventory values 20 then 15 return `inventory.available=15`.
  - Three completed visits (two repeat visits to one outlet and one to a second outlet) return `outlets.covered=2`.
  - A branch supervisor received expected values for branch/team/territory/salesperson scopes (10/4/3/2); a cross-branch team request was denied with SQLSTATE `42501`.
  - The same branch supervisor scope enumeration query returned one branch, one team, one territory and one salesperson.
  - Every test fixture was created within a transaction and rolled back. Live project remains at zero organizations, zero Auth users, zero KPI snapshots, zero report runs/exports, zero scheduled jobs/executions and zero report access events.
- API report-history and signed-download hierarchy predicates were also SQL-parsed against the live schema using a non-existent UUID and returned no rows without error. Actual signed Storage URL issuance remains unverified because there is no report artifact or tenant user in the bound project.
- Latest relevant CI run `46420916210` on worker code commit `f403f5e06a0f364c3b37f7cde52a43b26fdf1588` completed **SUCCESS** for API static/unit tests, Web auth static, Expo mobile build, standalone Analytics worker compile/Ruff checks, and isolated Supabase migration replay/integration. Portal production builds completed **SUCCESS** in run `46420375451`.
- Supabase live migration totals: **121 total; 28 Phase 08**. Phase 08 remains **IN_PROGRESS**. Live report worker → private Storage → signed download and actual scheduler execution remain unverified due the empty tenant/auth dataset. No persistent synthetic data was created.


## Final implementation/validation snapshot — 2026-11-30

- Implementation code commit: `f403f5e06a0f364c3b37f7cde52a43b26fdf1588`; subsequent phase-status/migration-ledger documentation commits are `3d3c5acdd4697ac4a1e535ca2463dba76bd4b4b1` and `9f431957b88738d7057083384e3b59e1698f7525`.
- CI run `46420375359` on `95a3aac64cd2c836612b1553b21772cdf839bc42`: **SUCCESS** for API static/unit tests, Web auth/type/lint, Expo mobile typecheck/export build, isolated local Supabase migration replay plus integration test, and all eight portal production builds (Website, Sales, Customer, Supervisor, Company, Distributor, Principal, Super Admin).
- Foundation verification run `46419318066`: **SUCCESS** for Bun lock/install, Web, design-token checks and Expo dependency/config validation after aligning Expo package versions.
- Latest API workflow run `46420916210` on current worker code: API static/unit tests **SUCCESS**, Web auth static **SUCCESS**, Expo mobile build **SUCCESS**. The added standalone worker `compileall` and Ruff checks passed; isolated Supabase DB replay/integration job also completed **SUCCESS**.
- The worker lint gate now covers `services/analytics-worker/**` and compiles/lints both FastAPI and standalone Analytics worker code.
- Railway canonical four services verified **SUCCESS**: `salesx-api`, `salesx-website`, `salesx-customer`, `salesx-company`. API deployment `797f53dd-8995-4da1-bf94-b4e1a4d584c8` built successfully, application startup completed, `analytics_scheduler_started` was logged, and `GET /readyz` returned HTTP 200. No new Railway service was created. The pre-existing non-canonical `@salesx-ai/mobile-sales` Railway service still reports FAILED; native Expo CI build is successful and that extra service is outside the four-service topology.
- Supabase advisors after Phase 08 DDL: Security **0 lints**, Health **0 lints**. Performance reports **261 informational unused-index notices**; indexes were not dropped because the project has no production tenant data and those notices are not evidence of redundant indexes under real workload.
- Live Supabase project `eyofuiyxalbehbqoaeny`: **121 applied migrations; 28 Phase 08 migrations; latest 20261130123408**. RLS remains enabled on 89/89 public tables. `analytics-private` remains private with CSV/size constraints. Current live business counts remain zero; rollback-only fixtures left no organization, Auth user, snapshot, report, export or schedule rows.
- Historical status at the time of the preceding audit: Phase 08 was marked IN_PROGRESS pending real-tenant evidence. This was superseded by the explicit Phase 08 closure decision recorded below on 2026-11-30; real-world testing is not a gate under the execution policy.


## Phase 08 closure decision — 2026-11-30

**Status: IMPLEMENTED — CLOSED BY EXECUTION-POLICY DECISION.**

The user explicitly waived real-world testing as a prerequisite. This is consistent with root `AGENTS.md` and Engineering Execution Master Plan v1.0, which prohibit staging, field testing, UAT and Product Owner Acceptance gates. Phase 08 is therefore closed on implementation evidence: 28 phase migrations applied to Supabase project `eyofuiyxalbehbqoaeny`, RLS/security controls, FastAPI analytics/report APIs, Web and Expo consumers, private export lifecycle code, scheduler/worker implementation, and successful static/contract/build/migration-replay CI already recorded above.

This closure does **not** claim field-proven analytics accuracy, a populated-tenant export/download execution, or a live scheduled tenant run. No synthetic persistent tenant/user/business data was created. Those are explicitly not phase gates under the user's execution instruction. Existing implementation limitations and deployment credential dependencies remain documented rather than represented as field evidence.

## Phase 09 — Workflow, Scheduling & Notification Foundation

**Status: IN_PROGRESS — implementation started after Phase 08 closure.**

Canonical scope from root `AGENTS.md`, ADR-005 and Engineering Execution Master Plan v1.0:
- Versioned event envelope, transactional outbox and idempotent consumers.
- Workflow definitions, durable runs and step lifecycle.
- Scheduled job registry and durable dispatch.
- Approval records and decision lifecycle.
- Tenant/user notification preferences and in-app notification inbox.
- Retry/backoff, timeout, cancellation and dead-letter handling.
- Worker health/observability and private, tenant-scoped Realtime delivery.
- Supabase migrations, RLS/grants/indexes, FastAPI APIs, shared contracts, existing Web and Expo notification consumers.

No new database, staging environment, fake business data, AI orchestration or Telegram integration is introduced. Existing FastAPI + the bound Supabase project remain the only business backend/data platform; existing UI and canonical design tokens are preserved.


### Phase 09 implementation progress — 2026-11-30

Implemented and committed to `main`:
- Eleven tenant-scoped workflow/event/scheduler/approval/notification tables with RLS and dispatch indexes, plus transactional outbox producer triggers for Orders, SmartTeam Visits, SmartReward approvals/redemptions and Commerce order approvals.
- API-only data access hardening; no direct client DML for workflow or notification domain records.
- Permission catalog and role grants for workflow, schedule, approval and notification actions.
- Private Realtime notification topic with authenticated-user and active-tenant membership policy; internal outbox/inbox/delivery tables have explicit deny-all authenticated policies.
- FastAPI notification inbox/read/preferences endpoints; workflow definition registry, run create/list/cancel, approval list/decision, scheduled job create/list/enable-disable endpoints.
- Shared TypeScript contracts, typed API client methods and permission action matrix parity.
- Notification inbox integration wired to FastAPI across Sales, Company, Customer, Distributor, Principal, Supervisor and Expo Mobile Sales portals; seeded notification arrays were removed from these customer-facing portal views.
- Durable worker loop for outbox dispatch, event-triggered workflow runs, scheduled workflow/notification jobs, step progression, approval pause/resume, bounded retry and dead-letter state.

Current Phase 09 status remains **IN_PROGRESS**. The API route action-matrix CI initially exposed three mismatched dependency IDs; those were corrected. The latest completed API validation run `46427525948` on code commit `fb41dd48b8bbdd320af6773e9fb37a54a1275ee5` passed API unit tests, compileall, Ruff, FastAPI container build, Web auth typecheck/lint, Expo Mobile Sales typecheck/build, full repository migration replay on ephemeral Supabase, and the isolated tenant/redemption integration test. Independent portal build run `46427525931` and the broader foundation/container verification runs were still pending/in progress at the time of this update. External email/push provider delivery, Web push subscriptions, operator-facing dead-letter replay controls and broader domain event coverage are not yet complete. GitHub pushes triggered the existing Railway deployment pipeline automatically. At the time of this status update, the four portal services reported SUCCESS and the latest `salesx-api` deployment was QUEUED; API runtime health must be checked after that deployment settles. No separate Railway service or staging environment was created.

- Supabase Security Advisor after Phase 09 migrations: **0 lints**; Health Advisor: **0 lints**. RLS enabled on **100/100** public base tables.

### Phase 09 validation snapshot — 2026-11-30 20:xx WIB

- API checks: **SUCCESS** — run `46427525948`.
- Web auth static/typecheck/lint: **SUCCESS** — run `46427525948`.
- Mobile Sales typecheck and Expo build: **SUCCESS** — run `46427525948`.
- Full repository Supabase migration replay in ephemeral CI database: **SUCCESS** — run `46427525948`.
- Isolated tenant isolation / parallel redemption CI test: **SUCCESS** — run `46427525948`.
- Independent portal build matrix: **PENDING** — run `46427525931`.
- Foundation all-workspace build and Railway container runtime matrix: **IN_PROGRESS** — runs `46427526131` and `46427526106`.
- Bound Railway `salesx-api`: existing service remains LIVE, but latest Phase 09 deployment `1a66854f-79ac-4ee5-ab1c-dbdae603eb1c` is **QUEUED**; do not claim Phase 09 API deployment is live until a successful deployment and readiness evidence are returned.

The user waived real-world/field testing. CI ephemeral migration replay and automated engineering checks are retained as engineering validation, not represented as real-world acceptance. No production tenant data or persistent mock data was inserted.
