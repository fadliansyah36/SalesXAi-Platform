# Supabase Migration Ledger — Phase 08/09

**Project:** `eyofuiyxalbehbqoaeny`  
**Canonical repository:** `fadliansyah36/SalesXAi-Platform`  
**Branch:** `main`  
**Snapshot:** 2026-11-30  
**Live project state:** `ACTIVE_HEALTHY`, PostgreSQL 17.12.0.000, region `ap-northeast-1`.

## Live ledger reconciliation

- Total applied migrations: **127**
- Latest applied version: **20261130131017**
- Phase 06 applied migrations: **19**
- Phase 07 applied migrations: **7**
- Phase 08 applied migrations: **28**
- Phase 09 applied migrations: **6**
- Public base tables: **100**
- Public tables with RLS enabled: **100**
- Security Advisor: **0 lints**
- Performance Advisor: **261 informational unused-index findings**; no index was dropped without representative workload evidence because this project currently has no Auth users or organizations.
- Owner-pending SQL is intentionally outside `supabase/migrations/` and is **not** part of the applied migration ledger.

## Phase 06 — applied versions (19)

| Version | Migration |
|---|---|
| 20261121012020 | p06_reward_core |
| 20261121012025 | p06_reward_ledger_compensation_signs |
| 20261121012115 | p06_reward_fk_indexes |
| 20261121013104 | p06_reward_expiration_approval_lots |
| 20261121013452 | p06_reward_approval_self_read |
| 20261121013538 | p06_reward_private_outbox_stream |
| 20261121013653 | p06_reward_approval_history_and_participant_rules |
| 20261121013846 | p06_reward_participant_rule_read |
| 20261121014304 | p06_reward_lifecycle_fk_indexes |
| 20261121014859 | p06_reward_realtime_ownership_scope |
| 20261121020010 | p06_reward_platform_overview_permission |
| 20261121024447 | p06_reward_private_realtime_all_lifecycle_events |
| 20261121025010 | p06_reward_expiration_reconcile_ledger_first |
| 20261121025805 | p06_reward_outbox_owner_scope |
| 20261121030129 | p06_reward_reporting_expiry_indexes |
| 20261121030235 | p06_reward_outbox_retention |
| 20261121054216 | p06_reward_customer_segments |
| 20261121093654 | p06_reward_realtime_payload_scope |
| 20261121101601 | p06_reward_broadcast_disable_unsafe_tenant_topic |

## Phase 07 — applied versions (7)

| Version | Migration |
|---|---|
| 20261121082433 | p07_location_intelligence_foundation |
| 20261121083536 | p07_location_live_projection_geofence_realtime |
| 20261121084148 | p07_location_role_permission_bindings |
| 20261121084817 | p07_location_and_segment_fk_indexes |
| 20261121085755 | p07_location_assignment_and_device_integrity |
| 20261121100848 | p07_location_geofence_ordering_route_replay |
| 20261121110006 | p07_location_tracking_sessions_require_shift |

## Owner-pending SQL — not applied

| File | Purpose | Status |
|---|---|---|
| `supabase/owner-pending/20261121101500_smartreward_realtime_role_scope_policy.sql` | Resource-specific participant/branch/tenant SmartReward private topic authorization | Requires authorized owner execution |
| `supabase/owner-pending/20261121100000_location_realtime_messages_owner_policy.sql` | Location live topic authorization by tenant, membership, permission and branch/team/territory | Requires authorized owner execution |
| `supabase/owner-pending/20261121104500_smartreward_enable_tenant_broadcast_after_policy.sql` | Re-enable tenant-wide SmartReward Broadcast only after policy application and subscription allow/deny validation | Requires policy gate first |

The connected SQL principal cannot assume the owner of `realtime.messages` (`supabase_realtime_admin`). No ownership change, privilege escalation or RLS bypass was attempted. Until owner authorization is available, permission-checked FastAPI SSE remains the supported event delivery path.

## Ledger integrity rule

The latest applied migration filename `20261121110006_p07_location_tracking_sessions_require_shift.sql` is aligned to the exact version returned by `supabase_migrations.schema_migrations`. The rollback-only Phase 07 database lifecycle fixture is documented at `supabase/tests/phase07_location_lifecycle.sql` and is not a migration. Do not add owner-pending SQL to the applied migration ledger or mark it applied before the project owner confirms execution.


## Latest live reconciliation — 2026-11-21

The connected Supabase project was re-queried after the final applied migration. Counts Historical Phase 06/07-only snapshot (superseded): 93 migrations before Phase 08. See the latest live ledger reconciliation below for current totals. The owner-pending Realtime policy files remain intentionally outside the applied ledger.


## Phase 08 live ledger reconciliation — 2026-11-30 (latest)

- Live project: **121 applied migrations**, latest **20261130123408**, PostgreSQL 17.12, `ACTIVE_HEALTHY`.
- Phase 08 migrations: **28 applied**, all versioned files are present under `supabase/migrations/` with filenames matching the live migration versions.
- Public base tables: **89/89 have RLS enabled**. Security Advisor: **0 lints**. Performance Advisor: **0 unindexed-FK lints**; 261 informational unused-index notices are informational and expected while there are no organizations/users.
- Analytics private Storage bucket `analytics-private` is confirmed `public=false`, 50 MiB maximum, CSV MIME types only.
- Live data state: **0 organizations, 0 Auth users, 0 scheduled jobs, 0 job executions, 0 report runs, 0 report exports**. No fixture or mock business data was inserted.
- Portal handoff table is RLS-enabled with explicit deny policies for `anon` and `authenticated`; only service role can operate it. Actor and organization are non-null and actor is FK-bound to `auth.users`.

| Version | Migration |
|---|---|
| 20261121130029 | p08_analytics_reporting_foundation |
| 20261121130209 | p08_analytics_daily_refresh_function |
| 20261121130429 | p08_analytics_export_jobs_and_metric_catalog_policy |
| 20261121131321 | p08_analytics_weekly_monthly_rollups |
| 20261121132348 | p08_scoped_kpi_exports_scheduler |
| 20261121132754 | p08_salesperson_dashboard_permission |
| 20261121133238 | p08_salesperson_scope_rls_and_worker_grants |
| 20261121133352 | p08_scoped_inventory_and_reward_metrics |
| 20261121133658 | p08_supervisor_scoped_report_permission |
| 20261121134150 | p08_period_distinct_outlet_coverage |
| 20261121134219 | p08_report_access_audit_events |
| 20261121134252 | p08_scheduler_retry_controls |
| 20261121135044 | p08_cross_portal_one_time_handoff |
| 20261121135742 | p08_scoped_coverage_cte_fix |
| 20261121135823 | p08_tenant_admin_all_scope_snapshots |
| 20261121140047 | p08_scheduler_durable_leases |
| 20261121140239 | p08_report_export_retention_lifecycle |
| 20261121141029 | p08_portal_handoff_authorization_binding |
| 20261121142145 | p08_reward_metric_definition_alignment |
| 20261121142225 | p08_portal_handoff_explicit_client_deny |
| 20261121142813 | p08_portal_handoff_required_identity_constraints |
| 20261121143047 | p08_analytics_portal_fk_indexes |
| 20261121143716 | p08_event_date_sales_profile_attribution |
| 20261121143819 | p08_scheduler_attempt_bounds_validate |
| 20261121144306 | p08_organization_timezone_kpi_boundaries |
| 20261130121650 | p08_exact_period_metric_semantics |
| 20261130122304 | p08_salesperson_scoped_report_export |
| 20261130123408 | p08_analytics_hierarchy_scope_access |

- KPI refresh functions, RLS policies, indexes, private Storage, export lifecycle, audit trail, scheduler retry/lease controls and portal handoff constraints are applied to project `eyofuiyxalbehbqoaeny`.
- Phase 08 remains **IN_PROGRESS** until runtime data is provisioned by normal product onboarding and the full KPI/export/download/scheduler flow can be verified without synthetic persistent data; Web/Expo and routing CI checks are tracked separately.
- No Railway production deployment is claimed by this migration ledger.


## Phase 08 continuation — 2026-11-30

- Applied migration `20261130121650_p08_exact_period_metric_semantics.sql` on Supabase project `eyofuiyxalbehbqoaeny`; live migration history confirms version `20261130121650`.
- The migration adds `public.analytics_period_metrics(organization_id,user_id,period_start,period_end,period_grain,scope_type,scope_id)`, a single selected-period KPI query path shared by dashboard reads and both CSV export implementations. It sums additive daily metrics only inside the selected date window, keeps `latest` metrics non-additive, and recomputes `outlets.covered` as a distinct outlet count over the selected period using the organization's timezone.
- Function execute privileges: `anon=false`, `authenticated=false`, `service_role=true`. The function also checks active membership, permission and the caller's assigned tenant/branch/team/territory/user scope before returning snapshots.
- SQL validation: called the function within a transaction against a temporary Asia/Jakarta organization with no business rows; returned 0 rows and the transaction was rolled back. This validates function installation and empty-period behavior only, not populated-data KPI correctness or live role combinations.
- Live business data remains empty: 0 organizations and 0 Auth users. No persistent fixture data was created. Therefore tenant-specific report creation, private Storage upload, signed-download access, retry behavior under actual failures, and scheduler execution against an active tenant remain unverified.


- Added `20261130122304_p08_salesperson_scoped_report_export.sql` and applied it to grant `analytics:reports:read` and `analytics:reports:manage` to the `sales_rep` role. Report list/download queries and create-report scope checks continue to limit a salesperson to their own user scope; this makes the existing Expo export/history controls available without granting broader tenant visibility.
- Live permission query confirms `sales_rep` has exactly the dashboard-read, reports-read and reports-manage Analytics permissions.


- Applied `20261130123408_p08_analytics_hierarchy_scope_access.sql`: canonical period metrics now authorize tenant-wide access, branch-supervisor descendants (teams, territories and assigned salespeople), team-to-salesperson and territory-to-salesperson scopes. Branch supervisors cannot access a team outside their branch. Outlet coverage resolves branch/team hierarchy through visit, membership, team and territory assignments.
- Rollback-only hierarchy validation created a temporary organization, supervisor and sales rep, branch, team, territory and snapshots; the function returned the expected KPI values for branch/team/territory/user (10/4/3/2). A separate cross-branch supervisor attempt was denied with SQLSTATE 42501. All fixtures were rolled back; live counts remain zero.
- Selected-period calculation validation returned orders.count=5 (2+3 daily values), inventory.available=15 (latest of 20 and 15), and outlets.covered=2 distinct outlets across 3 completed visits. All test data was transaction-only and rolled back.


## Post-migration advisor snapshot — 2026-11-30

- Supabase Security Advisor: **0 lints**.
- Supabase Health Advisor: **0 lints**.
- Supabase Performance Advisor: **261 informational unused-index notices**. These are not treated as permission to drop indexes while the project has no tenant workload; review after representative production usage.


## Phase 09 — applied versions (3)

| Version | Migration |
|---|---|
| 20261130125537 | p09_workflow_scheduling_notification_foundation |
| 20261130125607 | p09_api_only_notification_access |
| 20261130130001 | p09_private_notification_realtime |
| 20261130130659 | p09_domain_event_outbox_producers |
| 20261130130823 | p09_domain_event_trigger_return_safety |
| 20261130131100 | p09_explicit_internal_table_deny_policies |

The six migrations create the versioned event outbox/inbox, workflow definitions/runs/steps, durable scheduled jobs/executions, approval records, notification preferences/inbox/delivery receipts and the corresponding dispatch indexes. A fourth migration attaches transactional outbox producers to Orders, SmartTeam Visits, SmartReward approvals/redemptions and Commerce order approvals, followed by explicit trigger-return handling hardening and deny-all authenticated policies on internal outbox, inbox and delivery tables. RLS is enabled on all eleven new public tables. Authenticated clients have no direct DML grant for workflow or notification business data; FastAPI and the trusted worker use the service role. Notification inbox visibility is recipient- and active-membership-scoped. Private Broadcast topic policy binds the notification topic to both the authenticated user ID and active tenant membership.

Live Supabase catalog reconciliation on 2026-11-30 confirms all eleven Phase 09 tables exist and RLS is enabled on **100/100 public base tables**. Phase 09 implementation remains in progress; schema application is not evidence that workflow run execution, scheduled dispatch, or external email/push delivery has completed.
