from pathlib import Path
import unittest

from app.main import app
from app.security.action_matrix import validate_api_action_matrix
from app.services.workflow_actions import ACTION_REGISTRY, describe_actions


ROOT=Path(__file__).resolve().parents[3]
MIGRATIONS=ROOT/"supabase"/"migrations"


class Phase09WorkflowContractTests(unittest.TestCase):
    def test_phase09_migrations_are_present_in_applied_order(self):
        expected=[
            "20261130125537_p09_workflow_scheduling_notification_foundation.sql",
            "20261130125607_p09_api_only_notification_access.sql",
            "20261130130001_p09_private_notification_realtime.sql",
            "20261130130659_p09_domain_event_outbox_producers.sql",
            "20261130130823_p09_domain_event_trigger_return_safety.sql",
            "20261130131017_p09_explicit_internal_table_deny_policies.sql",
        ]
        for filename in expected:
            self.assertTrue((MIGRATIONS/filename).is_file(),filename)

    def test_phase09_schema_is_tenant_scoped_and_rls_enabled(self):
        sql=(MIGRATIONS/expected_file()).read_text()
        for table in (
            "event_outbox","event_inbox","workflow_definitions","workflow_runs","workflow_steps",
            "scheduled_jobs","scheduled_job_executions","approval_records","notification_preferences",
            "notifications","notification_deliveries",
        ):
            self.assertIn(f"public.{table}",sql)
        self.assertIn("enable row level security",sql.lower())

    def test_notification_client_access_is_fastapi_only(self):
        sql=(MIGRATIONS/"20261130125607_p09_api_only_notification_access.sql").read_text().lower()
        self.assertIn("revoke all on public.notifications",sql)
        self.assertIn("from anon,authenticated",sql)
        self.assertIn("grant all on public.notifications",sql)
        self.assertIn("to service_role",sql)

    def test_domain_event_producers_cover_core_business_lifecycles(self):
        sql=(MIGRATIONS/"20261130130659_p09_domain_event_outbox_producers.sql").read_text().lower()
        for table in ("orders","smartteam_visits","reward_approval_requests","reward_redemptions","order_approvals"):
            self.assertIn(f"on public.{table}",sql)
        self.assertIn("public.event_outbox",sql)

    def test_internal_outbox_and_delivery_tables_are_explicitly_denied(self):
        sql=(MIGRATIONS/"20261130131017_p09_explicit_internal_table_deny_policies.sql").read_text().lower()
        for table in ("event_outbox","event_inbox","notification_deliveries"):
            self.assertIn(f"on public.{table} for all to authenticated using (false)",sql)

    def test_private_notification_realtime_is_recipient_bound(self):
        sql=(MIGRATIONS/"20261130130001_p09_private_notification_realtime.sql").read_text().lower()
        self.assertIn("realtime.send",sql)
        self.assertIn("split_part(realtime.topic(),':',4)",sql)
        self.assertIn("m.user_id=(select auth.uid())",sql)
        self.assertIn("m.status='active'",sql)

    def test_every_registered_api_route_has_one_action_contract(self):
        validate_api_action_matrix(app.routes)

    def test_customer_portals_do_not_seed_fake_notifications(self):
        portal_paths = (
            "components/portal/SalesPortalApp.tsx",
            "components/company/CompanyPortalApp.tsx",
            "components/customer/CustomerPortalApp.tsx",
            "components/distributor/DistributorPortalApp.tsx",
            "components/principal/PrincipalPortalApp.tsx",
            "components/supervisor/SupervisorPortalApp.tsx",
        )
        for relative_path in portal_paths:
            source=(ROOT/relative_path).read_text()
            self.assertNotIn("INITIAL_NOTIFICATIONS",source,relative_path)
            self.assertNotIn("CUSTOMER_NOTIFICATIONS",source,relative_path)
            self.assertTrue("createWorkflowApi" in source or "useTenantNotifications" in source,relative_path)

    def test_workflow_action_registry_has_typed_handlers(self):
        expected={
            "notification.create",
            "smartteam.visit.assign",
            "smartteam.visit.cancel",
            "smartorder.order.submit",
            "smartorder.order.cancel",
            "smartorder.order.decision",
            "smartreward.redemption.cancel",
            "smartreward.redemption.decide",
            "smartreward.approval.decide",
        }
        self.assertEqual(set(ACTION_REGISTRY),expected)
        descriptors=describe_actions()
        self.assertEqual({item["action_key"] for item in descriptors},expected)
        self.assertTrue(all(item["input_schema"]["type"]=="object" for item in descriptors))

    def test_workflow_worker_uses_idempotent_registered_actions(self):
        source=(ROOT/"services"/"api"/"app"/"services"/"workflow_worker.py").read_text()
        self.assertIn("execute_registered_action",source)
        self.assertIn("workflow_action_execution_receipts",source)
        self.assertIn("for update skip locked",source.lower())
        self.assertIn("pg_try_advisory_lock",source)


def expected_file():
    return "20261130125537_p09_workflow_scheduling_notification_foundation.sql"


if __name__=="__main__":
    unittest.main()
