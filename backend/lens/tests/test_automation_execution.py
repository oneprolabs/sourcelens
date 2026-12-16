"""Exercise real scheduled queue intent, report policy, and isolated deliveries in PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch
from zoneinfo import ZoneInfo

from accounts.models import Tenant, TenantApiKey
from agentcore_metering.adapters.django.models import LLMConfig
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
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
    RunOutputFile,
)
from lens.services import LensNodeDispatchError, finish_lensnode_run
from lens.tasks import automation_tick
from rest_framework.test import APIClient

from .test_automation_tasks import ROOT, AutomationTaskTests


class AutomationExecutionTests(TransactionTestCase):
    def setUp(self):
        media = TemporaryDirectory()
        self.addCleanup(media.cleanup)
        self.enterContext(self.settings(
            STORAGES={
                **settings.STORAGES,
                "deliverables": {
                    "BACKEND": "django.core.files.storage.FileSystemStorage",
                    "OPTIONS": {"location": media.name},
                },
            },
            CHANNEL_LAYERS={"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}},
        ))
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

    def upload(self, occurrence, filename, body, *, staged=True):
        response = APIClient().post(
            "/api/lens/lensnode/deliverables/",
            {
                "run_uuid": str(occurrence.run.uuid),
                "file": SimpleUploadedFile(filename, body),
                "staged": str(staged).lower(),
            },
            format="multipart",
            HTTP_AUTHORIZATION="Bearer slv2.test-only",
        )
        self.assertEqual(response.status_code, 201, response.data)
        return RunOutputFile.objects.get(uuid=response.json()["data"]["uuid"])

    def finish(self, occurrence, status=Run.Status.DONE, content="No exceptions found.", files=()):
        finish_lensnode_run(
            occurrence.run.uuid,
            status,
            final_content=content,
            deliverable_uuids=[str(file.uuid) for file in files],
        )
        finalize_execution(occurrence.pk)
        occurrence.refresh_from_db()

    def test_text_reply_does_not_publish_a_report(self):
        occurrence = self.fire()
        self.finish(occurrence, content="Done. See report.md.")
        self.assertEqual(occurrence.status, AutomationExecution.Status.COMPLETED)
        self.assertFalse(AutomationReport.objects.exists())

    def test_staged_empty_and_unconfirmed_files_do_not_publish_a_report(self):
        occurrence = self.fire()
        self.upload(occurrence, "draft.md", b"Draft")
        self.upload(occurrence, "unconfirmed.md", b"Unconfirmed upload", staged=False)
        empty = self.upload(occurrence, "empty.md", b"")
        missing = self.upload(occurrence, "missing.md", b"File removed before publication")
        missing.file.storage.delete(missing.file.name)
        self.finish(occurrence, files=[empty, missing])
        self.assertEqual(occurrence.status, AutomationExecution.Status.COMPLETED)
        self.assertFalse(AutomationReport.objects.exists())

    def test_legacy_reply_based_report_is_not_visible(self):
        occurrence = self.fire()
        self.finish(occurrence)
        report, _ = AutomationReport.objects.get_or_create(
            execution=occurrence,
            defaults={
                "assistant": self.assistant,
                "title": self.task.name,
                "audience": self.task.audience,
                "summary": "Legacy reply",
                "markdown": "Legacy reply",
            },
        )
        root = "/api/lens/reports/"
        self.assertEqual(self.client.get(root).data["tasks"], [])
        self.assertEqual(self.client.get(root).data["reports"], [])
        self.assertEqual(self.client.get(f"{root}{report.uuid}/").status_code, 404)
        self.assertEqual(self.client.get(f"{root}{report.uuid}/artifact/").status_code, 404)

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
        body = b"# Actual report\n\nEverything is normal. <img src=x> [label](javascript:example)"
        main = self.upload(scheduled, "actual.md", body)
        binary = self.upload(scheduled, "appendix.pdf", b"%PDF-test content")
        self.finish(scheduled, content="A status reply", files=[main, binary])
        report = AutomationReport.objects.get()
        root = "/api/lens/reports/"
        endpoints = [f"{root}{report.uuid}/", f"{root}{report.uuid}/artifact/"]
        self.client.force_authenticate(self.member)
        self.assertEqual(len(self.client.get(root).data["reports"]), 1)
        detail = self.client.get(endpoints[0])
        self.assertEqual(detail.status_code, 200)
        self.assertNotIn("summary", detail.data)
        self.assertCountEqual([file["filename"] for file in detail.data["files"]], ["actual.md", "appendix.pdf"])
        artifact = self.client.get(endpoints[1])
        self.assertEqual(artifact.status_code, 200)
        self.assertIn("sandbox", artifact["Content-Security-Policy"])
        self.assertContains(artifact, "Actual report")
        self.assertNotContains(artifact, "A status reply")
        self.assertNotContains(artifact, "<img")
        self.assertNotContains(artifact, "href=")
        for file, original in [(main, body), (binary, b"%PDF-test content")]:
            response = self.client.get(
                endpoints[1], {"file_format": "original", "file_uuid": file.uuid, "download": 1}
            )
            self.assertEqual(response.status_code, 200)
            self.assertIn(f'filename="{file.filename}"', response["Content-Disposition"])
            self.assertEqual(b"".join(response.streaming_content), original)
        self.task.audience = AutomationTask.Audience.ASSISTANT
        self.task.save(update_fields=["audience"])
        self.member.groups.remove(group.auth_group)
        self.assertEqual(self.client.get(root).data["reports"], [])
        for endpoint in endpoints:
            self.assertEqual(self.client.get(endpoint).status_code, 404)
        self.client.force_authenticate(self.outsider)
        self.assertEqual(self.client.get(root).data["reports"], [])
        self.assertEqual(self.client.get(endpoints[1]).status_code, 404)

    def test_html_summary_handles_omitted_head_end_tag_and_preserves_original(self):
        scheduled = self.fire()
        body = (
            b"<!doctype html><head><title>File title</title><style>.report { color: green; }</style>"
            b"<body><h1 class='report'>Daily report</h1><p>API &amp; UI checks <strong>passed</strong>.</p>"
            b"<script>console.log('hidden');</script><pre>example code</pre></body>"
        )
        file = self.upload(scheduled, "daily.html", body)
        self.finish(scheduled, files=[file])
        report = AutomationReport.objects.get(execution=scheduled)
        expected = "Daily report\nAPI & UI checks passed."
        self.assertEqual(report.summary, expected)

        report.summary = ".report { color: green; }Daily report"
        report.save(update_fields=["summary"])

        root = f"/api/lens/reports/{report.uuid}/"
        detail = self.client.get(root)
        self.assertEqual(detail.status_code, 200)
        self.assertNotIn("summary", detail.data)
        self.assertTrue(detail.data["files"][0]["can_preview"])
        original = self.client.get(f"{root}artifact/", {"file_uuid": file.uuid, "file_format": "original"})
        self.assertEqual(original.status_code, 200)
        self.assertEqual(b"".join(original.streaming_content), body)

    def test_markdown_summary_uses_prose_instead_of_data_or_source(self):
        scheduled = self.fire()
        data = self.upload(scheduled, "metrics.json", b'{"passed": 12}')
        body = b"# Daily checks\n\n**All deliveries succeeded.**\n\n```html\n<h1>Example</h1>\n```"
        prose = self.upload(scheduled, "daily.md", body)
        self.finish(scheduled, files=[data, prose])
        report = AutomationReport.objects.get(execution=scheduled)
        self.assertEqual(report.summary, "Daily checks\nAll deliveries succeeded.")

    def test_summary_failure_still_publishes_report_and_queues_notification(self):
        channel = AutomationTaskTests.channel_for(self.tenant, "Webhook")
        self.task.channels.add(channel)
        self.task.notify_rule = AutomationTask.NotificationRule.SUCCESS
        self.task.save(update_fields=["notify_rule"])
        scheduled = self.fire()
        file = self.upload(scheduled, "daily.md", b"# Daily checks")

        with patch("lens.automation_reports.markdown.markdown", side_effect=ValueError("Cannot render summary")):
            self.finish(scheduled, files=[file])

        self.assertEqual(scheduled.status, AutomationExecution.Status.COMPLETED)
        self.assertIsNotNone(scheduled.finished_at)
        report = AutomationReport.objects.get(execution=scheduled)
        self.assertEqual(report.summary, "")
        self.assertEqual(list(report.files.all()), [file])
        self.assertTrue(scheduled.deliveries.filter(channel_uuid=channel.uuid).exists())

    def test_calendar_only_offers_tasks_with_a_published_report(self):
        root = "/api/lens/reports/"
        occurrence = self.fire()
        self.finish(occurrence, content=" \n ")
        self.assertEqual(occurrence.reason, "AUTOMATION_NO_OUTPUT")
        calendar = self.client.get(root)
        self.assertEqual(calendar.status_code, 200)
        self.assertEqual(calendar.data["tasks"], [])
        self.assertEqual(calendar.data["reports"], [])
        self.assertEqual(self.client.get(f"{ROOT}{self.task.uuid}/runs/").data["count"], 1)

        AutomationTask.objects.create(
            tenant=self.tenant,
            assistant=self.assistant,
            name="Not yet run",
            instruction=self.task.instruction,
            schedule=self.task.schedule,
        )
        with patch("lens.protected_run_delivery.publish_protected_run_enqueue"):
            scheduled = dispatch_task(self.task.pk, self.now + timedelta(days=1))
        file = self.upload(scheduled, "checks.md", b"# Delivery checks\n\nAll deliveries were verified.")
        self.finish(scheduled, content="", files=[file])
        report = AutomationReport.objects.get(execution=scheduled)
        date = scheduled.scheduled_at.astimezone(ZoneInfo(self.tenant.timezone)).date()
        calendar = self.client.get(root, {"month": date.strftime("%Y-%m")})
        self.assertEqual(calendar.data["tasks"], [{"uuid": self.task.uuid, "name": self.task.name}])
        self.assertEqual([row["uuid"] for row in calendar.data["reports"]], [report.uuid])

        next_month = date.replace(day=1) + timedelta(days=32)
        later_calendar = self.client.get(root, {"month": next_month.strftime("%Y-%m")})
        self.assertEqual(later_calendar.data["tasks"], calendar.data["tasks"])
        self.assertEqual(later_calendar.data["reports"], [])

    def test_old_report_loses_assistant_access_even_if_current_range_is_group(self):
        scheduled = self.fire()
        file = self.upload(scheduled, "report.md", b"Completed report")
        self.finish(scheduled, files=[file])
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
        file = self.upload(scheduled, "report.md", b"Completed report")
        self.finish(scheduled, files=[file])
        with patch("lens.protected_run_delivery.publish_protected_run_enqueue"):
            trial = start_trial(self.task)
        trial_file = self.upload(trial, "trial.md", b"Trial report")
        self.finish(trial, files=[trial_file])
        self.assertNotEqual(trial.run.session_id, scheduled.run.session_id)
        self.assertEqual(
            self.client.get(f"{ROOT}{self.task.uuid}/").data["latest_scheduled"]["uuid"], str(scheduled.uuid)
        )
        self.assertFalse(AutomationReport.objects.filter(execution=trial).exists())
        self.assertFalse(trial.deliveries.exists())
        response = self.client.get(
            f"/api/lens/reports/{scheduled.report.uuid}/artifact/",
            {"file_format": "original", "file_uuid": trial_file.uuid},
        )
        self.assertEqual(response.status_code, 404)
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
        partial = self.upload(execution, "partial.md", b"Partial report")
        self.finish(execution, status=Run.Status.FAILED, content="Partial result", files=[partial])
        self.assertFalse(AutomationReport.objects.exists())
        self.assertEqual(execution.deliveries.count(), 1)
        self.assertFalse(finalize_execution(execution.pk))
