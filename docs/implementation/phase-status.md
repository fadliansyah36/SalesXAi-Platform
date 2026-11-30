# EXECUTION SNAPSHOT — 2026-11-30 (Phase 08 continuation)

## Latest verified continuation — Phase 08 Analytics & Reporting + portal routing

- Source branch: `main`; prior baseline commit: `85dcf0d597c0d6e20387b51ab71fc28a625bcd73`; continuation commit: `15c74172db496b9c3ce4fe4b59ab975acc580dd6`.
- Portal handoff failure no longer falls back to a cross-origin destination without a one-time session ticket; it emits a same-origin UI event and remains on the current origin. Users with no authorized portal likewise remain in place rather than being bounced across portal roots.
- Phase 08 remains **IN_PROGRESS**. Existing KPI aggregation, private CSV export lifecycle, signed download, scheduler, and Web/Expo consumers remain present. This continuation corrects non-additive KPI card rollups and removes Super Admin from public portal destination resolution.
- KPI card semantics: additive metrics sum across the selected period; `inventory.available` and `outlets.covered` use the latest period snapshot instead of summing daily snapshots.
- Public portal destinations are Sales, Customer, Company, Distributor, Principal and Supervisor. Super Admin is not exposed as a selectable destination or as an `/admin` alias; its dedicated `/super-admin` path remains directly addressable and still requires Super Admin route and backend authorization.
- Landing-page copy no longer advertises Platform Super Admin as a public destination. Public login has no Super Admin entry.
- Live Supabase project `eyofuiyxalbehbqoaeny`: **118 applied migrations**, latest `20261121144306`; 89/89 public tables have RLS. The `analytics-private` Storage bucket is private, CSV-only and limited to 50 MiB.
- Live project currently has zero organizations, Auth users, KPI snapshots, report runs, report exports, scheduled jobs, job executions and report access events. No synthetic persistent tenant or identity was created. This prevents authenticated tenant-level end-to-end runtime exercise against the connected production data plane.
- Existing phase code includes daily/scoped KPI refresh and weekly/monthly rollups; API scheduler uses advisory lock, leases, retries and organization timezone; export worker uses row-level claim, private Storage, retry and retention cleanup; download endpoint authorizes tenant/scope and issues 60-second signed URLs.
- Web Analytics consumers: Company, Supervisor, Sales, Distributor and Principal. Expo consumer: Mobile Sales. Customer remains not applicable to Analytics permissions in the current role model.
- SMTP and Google OAuth credentials remain deployment-pending. No placeholder secrets, new database or Railway service were added.
- No deployment claim is made. Phase 08 is not marked completed until targeted technical validation (KPI calculations, scope/tenant authorization, export/download, scheduler execution, Web/Expo typecheck and production builds) is evidenced on this continuation.
- Next phase after Phase 08 completion: **Phase 09 — Workflow Engine, Scheduling, Notifications & Durable Jobs**.

---

undefined