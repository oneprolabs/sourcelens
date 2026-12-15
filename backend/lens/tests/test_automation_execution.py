"""Exercise real scheduled queue intent, report policy, and isolated deliveries in PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch

from accounts.models import Tenant, TenantApiKey
from agentcore_metering.adapters.django.models import LLMConfig
from django.db import IntegrityError, close_old_connections, connection, transaction
from django.test import TransactionTestCase
from django.utils import timezone
from lens.automation import dispatch_task, start_trial, validate_automation_run
from lens.automation_notifications import deliver_once
from lens.automation_reports import finalize_execution
from lens.datasource.snapshots import capture_session_datasources
from lens.lensnode_auth import hash_lensnode_token
from lens.models import (
    Assistant,
    AssistantDataSourceBinding,
    AutomationDelivery,
    AutomationExecution,
    AutomationReport,
    AutomationTask,
    DataSource,
    LensNode,
    LLMConfigScope,
    ProtectedRunEnqueue,
    Run,
)
from lens.services import LensNodeDispatchError
from lens.tasks import automation_tick
from rest_framework.test import APIClient

from .test_automation_tasks import ROOT, AutomationTaskTests


class AutomationExecutionTests(TransactionTestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="Scheduled QA", slug="scheduled")
        self.other = Tenant.objects.create(name="Another tenant", slug="another")
        self.admin = AutomationTaskTests.user(self.tenant, "admin", "tenant_admin")
        self.member = AutomationTaskTests.user(self.tenant, "member", "member")
        self.outsider = AutomationTaskTests.user(self.other, "outsider", "tenant_admin")
        model = LLMConfig.objects.create(scope=LLMConfig.Scope.GLOBAL, provider="openai", config={"model": "fixture"})
        LLMConfigScope.objects.create(config=model, tenant=self.tenant)
        node = LensNode.objects.create(
            owner_tenant=self.tenant,
            name="Protected QA",
            status=LensNode.Status.ONLINE,
            enrollment_status=LensNode.EnrollmentStatus.PRIVATE_APPROVED,
            tasks=[{"name": "general_chat"}],
            auth_token_hash=hash_lensnode_token("slv2.test-only"),
            labels={"chatgpt_read_only_v1": True, "tenant_storage_v1": True},
        )
        self.assistant = Assistant.objects.create(
            tenant=self.tenant,
            name="Scheduled assistant",
            slug="qa",
            lensnode=node,
            agent_model_ref=model.uuid,
            visibility=Assistant.Visibility.TENANT,
        )
        self.now = timezone.now().replace(second=0, microsecond=0)
        self.task = AutomationTask.objects.create(
            tenant=self.tenant,
            assistant=self.assistant,
            name="Delivery checks",
            instruction="Write a brief report.",
            schedule={"frequency": "daily", "mode": "fixed", "time_zone": "UTC", "time": self.now.strftime("%H:%M")},
            enabled=True,
            next_run_at=self.now,
            audience=AutomationTask.Audience.ASSISTANT,
        )
        self.client = APIClient()
        self.client.force_authenticate(self.admin)

    def fire(self):
        with patch("lens.protected_run_delivery.publish_protected_run_enqueue"):
            return dispatch_task(self.task.pk, self.now)

    def finish(self, occurrence, status=Run.Status.DONE, content="No exceptions found."):
        run = occurrence.run
        run.output_message.content = content
        run.output_message.save(update_fields=["content"])
        run.status = status
        run.outcome = Run.Outcome.COMPLETED if status == Run.Status.DONE else Run.Outcome.BLOCKED
        run.finished_at = timezone.now()
        run.save(update_fields=["status", "outcome", "finished_at"])
        finalize_execution(occurrence.pk)
        occurrence.refresh_from_db()

    def test_scheduler_retries_and_concurrent_ticks_create_one_protected_run(self):
        if connection.vendor != "postgresql":
            self.skipTest("Requires PostgreSQL row locking")
        barrier = Barrier(2, timeout=5)

        def dispatch():
            close_old_connections()
            try:
                barrier.wait()
                dispatch_task(self.task.pk, self.now)
            finally:
                close_old_connections()

        with (
            patch("lens.protected_run_delivery.publish_protected_run_enqueue") as publish,
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            jobs = [pool.submit(dispatch) for _ in range(2)]
            for job in jobs:
                job.result(timeout=10)
            publish.assert_called_once()
        self.assertIsNone(self.fire())
        record = self.task.executions.get()
        self.assertEqual(record.run.session.source, "automation")
        self.assertIsNone(record.run.session.user_id)
        self.assertEqual(record.run.session.api_key.assistant_uuids, [str(self.assistant.uuid)])
        self.assertEqual(record.run.session.api_key.purpose, "automation")
        self.assertTrue(ProtectedRunEnqueue.objects.filter(run=record.run).exists())
        self.assertEqual(Run.objects.count(), 1)
        self.assertEqual(record.run.execution.loaded_plugins, [])

    def test_internal_identity_cannot_receive_a_bearer_hash(self):
        key = self.fire().run.session.api_key
        with self.assertRaises(IntegrityError), transaction.atomic():
            TenantApiKey.objects.filter(pk=key.pk).update(key_hash=TenantApiKey.digest("synthetic-test-key"))
        key.refresh_from_db()
        self.assertTrue(key.key_hash.startswith("automation:"))

    def test_rollout_gate_stops_new_dispatch_without_stopping_reconciliation(self):
        with (
            self.settings(AUTOMATION_EXECUTION_ENABLED=False),
            patch("lens.automation_reports.reconcile_reports") as reconcile_reports,
            patch("lens.automation_notifications.dispatch_deliveries") as dispatch_deliveries,
        ):
            automation_tick()
            reconcile_reports.assert_called_once()
            dispatch_deliveries.assert_called_once()
        self.assertFalse(self.task.executions.exists())
        with (
            self.settings(AUTOMATION_EXECUTION_ENABLED=True),
            patch("lens.automation.timezone.now", return_value=self.now),
            patch("lens.protected_run_delivery.publish_protected_run_enqueue"),
            patch("lens.automation_notifications.dispatch_deliveries"),
        ):
            automation_tick()
        self.assertIsNotNone(self.task.executions.get().run_id)

    def test_pause_batch_preserves_history_and_stops_unstarted_work(self):
        occurrence = self.fire()
        response = self.client.post(
            f"{ROOT}bulk-enabled/",
            {
                "task_uuids": [self.task.uuid],
                "enabled": False,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIsNone(self.client.get(f"{ROOT}{self.task.uuid}/").data["next_run_at"])
        self.assertIsNone(self.fire())
        with self.assertRaisesMessage(LensNodeDispatchError, "AUTOMATION_PAUSED"):
            validate_automation_run(occurrence.run)
        self.assertEqual(self.client.get(f"{ROOT}{self.task.uuid}/runs/").data["count"], 1)
        enabled = self.client.post(
            f"{ROOT}bulk-enabled/",
            {
                "task_uuids": [self.task.uuid],
                "enabled": True,
            },
            format="json",
        )
        self.assertEqual(enabled.status_code, 200)
        with self.assertRaisesMessage(LensNodeDispatchError, "AUTOMATION_SCHEDULE_CHANGED"):
            validate_automation_run(occurrence.run)

    def test_overlap_and_missed_runs_are_skipped(self):
        self.task.next_run_at = self.now - timedelta(days=10)
        self.task.save(update_fields=["next_run_at"])
        missed = self.fire()
        self.assertEqual(missed.reason, "AUTOMATION_MISSED")
        self.assertIsNotNone(self.fire().run_id)
        future = self.now + timedelta(days=1)
        overlap = dispatch_task(self.task.pk, future)
        self.assertEqual(overlap.reason, "AUTOMATION_OVERLAP")
        self.assertEqual(Run.objects.count(), 1)

    def test_current_datasource_binding_and_scope_rechecked(self):
        source = DataSource.objects.create(tenant=self.tenant, name="Fixture", source_type=DataSource.SourceType.UPLOAD)
        binding = AssistantDataSourceBinding.objects.create(
            assistant=self.assistant,
            datasource=source,
            mount_name="fixture",
            required=False,
        )
        occurrence = self.fire()
        self.assertIsNotNone(occurrence.run_id)
        if not occurrence.run.session.datasource_snapshots.exists():
            capture_session_datasources(occurrence.run.session, self.assistant)
        validate_automation_run(occurrence.run)
        binding.delete()
        with self.assertRaisesMessage(LensNodeDispatchError, "AUTOMATION_DATA_SOURCE_REVOKED"):
            validate_automation_run(occurrence.run)

    def test_reports_share_one_live_and_publication_time_authorization(self):
        group = AutomationTaskTests.group_for(self.tenant, "Operations")
        self.member.groups.add(group.auth_group)
        self.task.groups.add(group)
        self.task.audience = AutomationTask.Audience.GROUP
        self.task.save(update_fields=["audience"])
        scheduled = self.fire()
        self.finish(scheduled, content="# Report\n\nEverything is normal. <img src=x> [label](javascript:example)")
        report = AutomationReport.objects.get()
        root = "/api/lens/reports/"
        endpoints = [f"{root}{report.uuid}/", f"{root}{report.uuid}/artifact/"]
        self.client.force_authenticate(self.member)
        self.assertEqual(len(self.client.get(root).data["reports"]), 1)
        self.assertEqual(self.client.get(endpoints[0]).status_code, 200)
        artifact = self.client.get(endpoints[1])
        self.assertEqual(artifact.status_code, 200)
        self.assertIn("sandbox", artifact["Content-Security-Policy"])
        self.assertNotContains(artifact, "<img")
        self.assertNotContains(artifact, "href=")
        self.assertEqual(self.client.get(endpoints[1], {"download": 1, "file_format": "md"}).status_code, 200)
        self.task.audience = AutomationTask.Audience.ASSISTANT
        self.task.save(update_fields=["audience"])
        self.member.groups.remove(group.auth_group)
        self.assertEqual(self.client.get(root).data["reports"], [])
        for endpoint in endpoints:
            self.assertEqual(self.client.get(endpoint).status_code, 404)
        self.client.force_authenticate(self.outsider)
        self.assertEqual(self.client.get(root).data["reports"], [])
        self.assertEqual(self.client.get(endpoints[1]).status_code, 404)

    def test_old_report_loses_assistant_access_even_if_current_range_is_group(self):
        scheduled = self.fire()
        self.finish(scheduled)
        report = AutomationReport.objects.get()
        group = AutomationTaskTests.group_for(self.tenant, "All staff")
        self.member.groups.add(group.auth_group)
        self.task.groups.add(group)
        self.task.audience = AutomationTask.Audience.GROUP
        self.task.save(update_fields=["audience"])
        self.assistant.visibility = Assistant.Visibility.PRIVATE
        self.assistant.save(update_fields=["visibility"])
        self.client.force_authenticate(self.member)
        self.assertEqual(self.client.get(f"/api/lens/reports/{report.uuid}/").status_code, 404)

    def test_trial_isolated_and_only_failed_channel_retried(self):
        email = AutomationTaskTests.channel_for(self.tenant, "Email", kind="email")
        webhook = AutomationTaskTests.channel_for(self.tenant, "Webhook")
        self.task.channels.add(email, webhook)
        scheduled = self.fire()
        self.finish(scheduled)
        with patch("lens.protected_run_delivery.publish_protected_run_enqueue"):
            trial = start_trial(self.task)
        self.finish(trial)
        self.assertNotEqual(trial.run.session_id, scheduled.run.session_id)
        self.assertEqual(
            self.client.get(f"{ROOT}{self.task.uuid}/").data["latest_scheduled"]["uuid"], str(scheduled.uuid)
        )
        self.assertFalse(AutomationReport.objects.filter(execution=trial).exists())
        self.assertFalse(trial.deliveries.exists())
        sent, failed = [scheduled.deliveries.get(channel_uuid=row.uuid) for row in (email, webhook)]
        with patch("lens.automation_notifications._send", side_effect=[{"success": True}, {"success": False}]) as send:
            deliver_once(sent.pk)
            deliver_once(sent.pk)
            deliver_once(failed.pk)
            self.assertEqual(send.call_count, 2)
        retry = f"{ROOT}{self.task.uuid}/deliveries/"
        self.assertEqual(self.client.post(f"{retry}{sent.uuid}/retry/").status_code, 409)
        self.assertEqual(self.client.post(f"{retry}{failed.uuid}/retry/").status_code, 202)
        with patch("lens.automation_notifications._send", return_value={"success": True}) as send:
            deliver_once(failed.pk)
            deliver_once(sent.pk)
            send.assert_called_once()
        failed.refresh_from_db()
        self.assertEqual(failed.attempts, 2)
        self.assertEqual(failed.status, AutomationDelivery.Status.SENT)
        self.assertEqual(Run.objects.count(), 2)

    def test_failed_scheduled_notification_never_publishes_report(self):
        self.task.channels.add(AutomationTaskTests.channel_for(self.tenant, "Webhook"))
        self.task.notify_rule = AutomationTask.NotificationRule.FAILURE
        self.task.save(update_fields=["notify_rule"])
        execution = self.fire()
        self.finish(execution, status=Run.Status.FAILED, content="Partial result")
        self.assertFalse(AutomationReport.objects.exists())
        self.assertEqual(execution.deliveries.count(), 1)
        self.assertFalse(finalize_execution(execution.pk))
