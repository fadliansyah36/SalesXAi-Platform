from pathlib import Path
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo
import asyncio
import os
import unittest
from unittest.mock import patch

from app.main import app
from app.errors import APIError
from app.security.action_matrix import validate_api_action_matrix
from app.services.workflow_actions import ACTION_REGISTRY, describe_actions
from app.services.notification_providers import PROVIDERS, ProviderNotConfigured, validate_public_https_endpoint
from app.services.workflow_notifications import calculate_scheduled_next_run, _localize_schedule_time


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
            "20261201024922_p09_full_workflow_delivery_registry_and_domain_events.sql",
            "20261201024947_p09_deadletter_resolution_and_replay_lineage.sql",
            "20261201025248_p09_notification_event_mapping_and_approval_history.sql",
            "20261201025308_p09_event_mapping_canonical_types.sql",
            "20261201030013_p09_private_workflow_realtime_broadcast.sql",
            "20261201030957_p09_domain_event_lifecycle_and_notification_providers.sql",
            "20261201031208_p09_action_version_execution_snapshots.sql",
            "20261201031432_p09_smartteam_business_action_registry.sql",
            "20261201032646_p09_extended_business_event_producers.sql",
            "20261201033312_p09_fk_indexes_and_rls_initplan.sql",
            "20261201033528_p09_canonical_event_trigger_dedup.sql",
            "20261201033854_p09_gmail_oauth_provider_registry.sql",
            "20261201034638_p09_event_correlation_context.sql",
            "20261201090232_p09_extended_business_action_registry.sql",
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

    def test_phase09_event_producers_stamp_transaction_correlation(self):
        sql=(MIGRATIONS/"20261201034638_p09_event_correlation_context.sql").read_text().lower()
        self.assertIn("correlation_id",sql)
        self.assertIn("txid_current()",sql)

    def test_phase09_event_producer_deduplication_is_versioned(self):
        sql=(MIGRATIONS/"20261201033528_p09_canonical_event_trigger_dedup.sql").read_text().lower()
        self.assertIn("drop trigger if exists p09_domain_event_outbox on public.smartteam_attendance_events",sql)
        self.assertIn("smartteam.attendance.events",sql)
        self.assertIn("commerce.order.status.history",sql)

    def test_provider_registry_includes_smtp_gmail_and_web_push(self):
        self.assertEqual(set(PROVIDERS),{"smtp","gmail_oauth","web_push"})

    def test_scheduled_job_calculates_calendar_next_run_in_iana_timezone(self):
        next_run=calculate_scheduled_next_run({
            "schedule_kind":"daily","timezone":"Asia/Jakarta","local_time":time(9,0),
        })
        self.assertGreater(next_run,datetime.now(UTC))
        self.assertEqual(next_run.astimezone(ZoneInfo("Asia/Jakarta")).hour,9)

    def test_scheduled_job_rejects_invalid_iana_timezone(self):
        with self.assertRaises(APIError) as caught:
            calculate_scheduled_next_run({
                "schedule_kind":"daily","timezone":"Mars/Phobos","local_time":time(9,0),
            })
        self.assertEqual(getattr(caught.exception,"code",None),"schedule_timezone_invalid")

    def test_scheduled_job_resolves_dst_gap_to_first_valid_wall_time(self):
        value=_localize_schedule_time(date(2027,3,14),time(2,30),ZoneInfo("America/New_York"))
        self.assertEqual((value.hour,value.minute),(3,0))

    def test_web_push_endpoint_rejects_private_and_non_https_targets(self):
        for endpoint in ("http://push.example.com/send","https://127.0.0.1/send","https://localhost/send","https://192.168.1.10/send"):
            with self.subTest(endpoint=endpoint), self.assertRaises(ValueError):
                validate_public_https_endpoint(endpoint)

    def test_gmail_oauth_adapter_requires_deployment_credentials(self):
        with patch.dict(os.environ,{},clear=True):
            with self.assertRaises(ProviderNotConfigured):
                asyncio.run(PROVIDERS["gmail_oauth"].send("user@example.com",{}))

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
            "smartteam.visit.check_in",
            "smartteam.visit.check_out",
            "smartorder.order.submit",
            "smartorder.order.cancel",
            "smartorder.order.decision",
            "smartorder.stock.move",
            "smartorder.promotion.create",
            "smartorder.promotion.update",
            "smartreward.redemption.cancel",
            "smartreward.redemption.decide",
            "smartreward.redemption.fulfill",
            "smartreward.approval.decide",
            "smartreward.points.issue",
        }
        self.assertEqual(set(ACTION_REGISTRY),expected)
        descriptors=describe_actions()
        self.assertEqual({item["action_key"] for item in descriptors},expected)
        self.assertTrue(all(item["input_schema"]["type"]=="object" for item in descriptors))

    def test_dead_letter_history_is_tenant_scoped_and_redacted(self):
        router=(ROOT/"services"/"api"/"app"/"routers"/"workflow.py").read_text()
        service=(ROOT/"services"/"api"/"app"/"services"/"workflow_notifications.py").read_text()
        self.assertIn('dead-letters/{resource_type}/{resource_id}/history',router)
        self.assertIn('_assert_tenant(tenant,organization_id)',router)
        self.assertIn('get_dead_letter_history',router)
        self.assertIn('dead_letter_action_history',service)
        self.assertIn('_safe_dead_letter_value',service)

    def test_dead_letter_replay_preserves_original_failure_evidence(self):
        source=(ROOT/"services"/"api"/"app"/"services"/"workflow_notifications.py").read_text()
        self.assertIn('"failure_snapshot"',source)
        self.assertIn('"failed_steps"',source)
        self.assertIn('json.dumps({"result_id":str(result_id),**action_metadata}',source)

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
