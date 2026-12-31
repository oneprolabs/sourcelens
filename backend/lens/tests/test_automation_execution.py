"""Exercise real scheduled queue intent, report policy, and isolated deliveries in PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch
from zoneinfo import ZoneInfo

from accounts.models import AgentToken, AuditLog, Tenant, TenantApiKey
from accounts.principals import ApiKeyPrincipal
from agentcore_metering.adapters.django.models import LLMConfig
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, close_old_connections, connection, transaction
from django.test import SimpleTestCase, TransactionTestCase
from django.utils import timezone
from lens.automation import dispatch_task, start_trial, validate_automation_run
from lens.assistant_lifecycle import create_assistant_session
from lens.automation_notifications import deliver_once
from lens.automation_reports import finalize_execution, report_html
from lens.datasource.snapshots import capture_session_datasources
from lens.execution import execute_answer_run
from lens.execution_profiles import (
    ACP_REPORT,
    TESTPLANIT_PACKAGE,
    TESTPLANIT_PACKAGE_HASH,
    TESTPLANIT_REPORT,
    testplanit_github_environment,
)
from lens.lensnode_auth import hash_lensnode_token
from lens.models import (
    Assistant,
    AssistantDataSourceBinding,
    AssistantMCP,
    AssistantPluginBinding,
    AssistantSkill,
    AutomationDelivery,
    AutomationExecution,
    AutomationReport,
    AutomationTask,
    Connection,
    DataSource,
    EnvironmentVariableSet,
    LensNode,
    LLMConfigScope,
    MCPServer,
    Message,
    ProtectedRunEnqueue,
    Run,
    RunOutputFile,
    SecretMaterial,
    SecretVersion,
    Session,
    SessionCleanupOperation,
    Skill,
)
from lens.runtime_capabilities import CAPABILITY_LABEL, SNAPSHOT_KEY
from lens.runtime_catalog import CODEX_CONNECTION, TESTPLANIT
from lens.services import (
    LensNodeDispatchError,
    create_execution_run,
    finish_lensnode_run,
    run_execution_question,
    validate_execution_authority,
    validate_run_dispatch,
)
from lens.tests.test_runtime_capabilities import runtime_labels
from lens.tasks import automation_tick
from rest_framework.test import APIClient

from . import test_automation_tasks as task_tests
from .test_automation_tasks import ROOT


COVERAGE_ONLY = {
    "reason": "source_coverage_incomplete",
    "error_type": "verification",
    "assessment": {"execution": "completed", "coverage": "incomplete", "review": "not_requested"},
    "warnings": ["evidence_incomplete"],
}


class ReportPreviewTests(SimpleTestCase):
    """Check the rendered report body before it reaches the preview iframe."""

    def test_markdown_keeps_web_links_without_enabling_embedded_html_or_images(self):
        """Only explicit HTTP(S) links should reach the preview."""

        content = (
            "[Ticket](https://example.org/42?a=1&b=2#notes) [Build](http://example.org/build) "
            "[Bad](javascript:alert) [Local](/admin) ![Image](https://example.org/img) "
            '<a href="https://example.org/raw">Raw</a>'
        )
        body = report_html("Report", content, "notes.md")
        self.assertIn('<a href="https://example.org/42?a=1&amp;b=2#notes">Ticket</a>', body)
        self.assertIn('<a href="http://example.org/build">Build</a>', body)
        self.assertEqual(body.count('<a href="'), 2)
        self.assertNotIn("<img", body)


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
        self.admin = task_tests.AutomationTaskTests.user(self.tenant, "admin", "tenant_admin")
        self.member = task_tests.AutomationTaskTests.user(self.tenant, "member", "member")
        self.outsider = task_tests.AutomationTaskTests.user(self.other, "outsider", "tenant_admin")
        model = LLMConfig.objects.create(scope=LLMConfig.Scope.GLOBAL, provider="openai", config={"model": "fixture"})
        LLMConfigScope.objects.create(config=model, tenant=self.tenant)
        node = LensNode.objects.create(
            owner_tenant=self.tenant,
            name="Protected QA",
            status=LensNode.Status.ONLINE,
            enrollment_status=LensNode.EnrollmentStatus.PRIVATE_APPROVED,
            tasks=[{"name": "general_chat"}],
            auth_token_hash=hash_lensnode_token("slv2.test-only"),
            labels={
                "chatgpt_read_only_v1": True, "tenant_storage_v1": True,
                **runtime_labels("test-r1", runtime_id="deep-agents", profile="interactive"),
            },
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

    def test_revoking_the_submitting_agent_token_blocks_only_its_queued_run(self):
        """The worker rechecks the request credential independently of the owner."""
        token, raw = AgentToken.issue(self.member, None)
        _, other_raw = AgentToken.issue(self.member, None)
        api = APIClient()
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {raw}")
        session = api.post("/api/lens/sessions/", {"assistant_uuid": str(self.assistant.uuid)}, format="json")
        self.assertEqual(session.status_code, 201, session.data)
        url = f"/api/lens/sessions/{session.data['uuid']}/runs/"
        with patch("lens.protected_run_delivery.publish_protected_run_enqueue"):
            first = api.post(url, {"question": "First"}, format="json")
            api.credentials(HTTP_AUTHORIZATION=f"Bearer {other_raw}")
            second = api.post(url, {"question": "Second"}, format="json")
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(second.status_code, 201, second.data)
        run = Run.objects.get(uuid=first.data["uuid"])
        other_run = Run.objects.get(uuid=second.data["uuid"])
        self.assertEqual(run.execution.runtime_snapshot["agent_token_ref"], str(token.pk))
        token.revoked_at = timezone.now()
        token.save(update_fields=["revoked_at"])
        with patch("lens.execution._build_execution_graph") as graph:
            with self.assertRaisesMessage(LensNodeDispatchError, "EXECUTION_IDENTITY_UNAVAILABLE"):
                execute_answer_run(run)
            graph.assert_not_called()
        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.FAILED)
        validate_execution_authority(other_run)

    def test_retry_keeps_the_missed_record_and_publishes_once(self):
        """Retry updates the existing record and publishes under its original time."""
        past = self.now - timedelta(days=1)
        self.task.next_run_at = past
        self.task.save(update_fields=["next_run_at"])
        channel = task_tests.AutomationTaskTests.channel_for(self.tenant, "Reports")
        self.task.channels.add(channel)
        missed = self.fire()
        self.assertEqual(missed.reason, "AUTOMATION_MISSED")
        self.task.refresh_from_db()
        cursor = self.task.next_run_at
        endpoint = f"{self.run_url(missed)}retry/"
        with patch("lens.protected_run_delivery.publish_protected_run_enqueue"):
            response = self.client.post(endpoint)
            self.assertEqual(response.status_code, 202, response.data)
            self.assertFalse(response.data["can_retry"])
            self.assertEqual(self.client.post(endpoint).status_code, 409)
        self.assertEqual(str(response.data["uuid"]), str(missed.uuid))
        occurrence = self.task.executions.get()
        self.assertEqual(occurrence.kind, AutomationExecution.Kind.SCHEDULED)
        self.assertEqual(occurrence.scheduled_at, past)
        self.assertIn(past.isoformat(), run_execution_question(occurrence.run))
        validate_automation_run(occurrence.run)
        file = self.upload(occurrence, "report.md", b"Completed report")
        self.finish(occurrence, files=[file])
        self.assertTrue(occurrence.deliveries.filter(channel_uuid=channel.uuid).exists())
        self.assertTrue(occurrence.report.files.filter(pk=file.pk).exists())
        self.assertFalse(finalize_execution(occurrence.pk))
        self.assertEqual(self.client.post(endpoint).status_code, 409)
        self.task.refresh_from_db()
        self.assertEqual(self.task.next_run_at, cursor)
        self.assertEqual(occurrence.reason, "")
        self.assertTrue(AuditLog.objects.filter(action="automation_task.retry_run", actor_user=self.admin).exists())

        self.client.force_authenticate(self.member)
        calendar = self.client.get("/api/lens/reports/", {"month": past.strftime("%Y-%m")})
        self.assertEqual(calendar.status_code, 200, calendar.data)
        self.assertEqual(str(calendar.data["reports"][0]["uuid"]), str(occurrence.report.uuid))
        self.assertEqual(calendar.data["reports"][0]["scheduled_at"], past)

    def test_retry_failed_record_preserves_run_and_replaces_delivery_intent(self):
        """An authorized retry can run while paused, once the old notification stops sending."""
        self.task.channels.add(task_tests.AutomationTaskTests.channel_for(self.tenant, "Reports"))
        self.task.notify_rule = AutomationTask.NotificationRule.FAILURE
        self.task.save(update_fields=["notify_rule"])
        occurrence = self.fire()
        self.finish(occurrence, status=Run.Status.FAILED)
        previous_run_uuid = occurrence.run.uuid
        delivery = occurrence.deliveries.get()
        endpoint = f"{self.run_url(occurrence)}retry/"
        self.client.force_authenticate(self.outsider)
        self.assertEqual(self.client.post(endpoint).status_code, 404)
        self.client.force_authenticate(self.admin)
        occurrence.deliveries.update(status=AutomationDelivery.Status.SENDING)
        blocked = self.client.post(endpoint)
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(blocked.data["code"], "AUTOMATION_RETRY_DELIVERY_ACTIVE")
        occurrence.deliveries.update(status=AutomationDelivery.Status.SENT)
        self.task.enabled = False
        self.task.save(update_fields=["enabled"])
        with patch("lens.protected_run_delivery.publish_protected_run_enqueue"):
            response = self.client.post(endpoint)
        self.assertEqual(response.status_code, 202, response.data)
        occurrence.refresh_from_db()
        self.assertNotEqual(occurrence.run.uuid, previous_run_uuid)
        self.assertEqual(Run.objects.get(uuid=previous_run_uuid).status, Run.Status.FAILED)
        audit = AuditLog.objects.get(action="automation_task.retry_run", actor_user=self.admin)
        self.assertEqual(audit.metadata["previous_run_uuid"], str(previous_run_uuid))
        self.assertFalse(occurrence.deliveries.exists())
        validate_automation_run(occurrence.run)
        self.finish(occurrence, status=Run.Status.FAILED)
        self.assertNotEqual(occurrence.deliveries.get().uuid, delivery.uuid)
        self.task.refresh_from_db()
        self.assertFalse(self.task.enabled)
        self.assertEqual(self.task.next_run_at, self.now + timedelta(days=1))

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

    def finish(
        self, occurrence, status=Run.Status.DONE, content="No exceptions found.", files=(), *,
        outcome="", termination_detail=None,
    ):
        finish_lensnode_run(
            occurrence.run.uuid,
            status,
            outcome=outcome,
            termination_detail=termination_detail,
            final_content=content,
            deliverable_uuids=[str(file.uuid) for file in files],
        )
        finalize_execution(occurrence.pk)
        occurrence.refresh_from_db()

    def run_url(self, execution):
        """Address an individual execution under its task's history."""

        return f"{ROOT}{self.task.uuid}/runs/{execution.uuid}/"

    def test_delete_execution_removes_report_calendar_entry_and_all_output_bytes(self):
        self.task.channels.add(task_tests.AutomationTaskTests.channel_for(self.tenant, "Reports"))
        older = self.fire()
        older_file = self.upload(older, "previous.md", b"Previous report")
        self.finish(older, files=[older_file])
        with patch("lens.protected_run_delivery.publish_protected_run_enqueue"):
            occurrence = dispatch_task(self.task.pk, self.now + timedelta(days=1))
        artifact = self.upload(occurrence, "report.md", b"Published report")
        draft = self.upload(occurrence, "draft.md", b"Unpublished draft")
        self.finish(occurrence, files=[artifact])
        report = occurrence.report
        run = occurrence.run
        session = run.session
        self.task.refresh_from_db()
        next_run = self.task.next_run_at
        delivery = occurrence.deliveries.get()
        report_root = "/api/lens/reports/"
        detail = f"{report_root}{report.uuid}/"
        download = f"{detail}artifact/?file_uuid={artifact.uuid}&file_format=original"
        month = occurrence.scheduled_at.astimezone(ZoneInfo(self.tenant.timezone)).strftime("%Y-%m")
        member = APIClient()
        member.force_authenticate(self.member)
        self.assertEqual(member.get(detail).status_code, 200)
        response = member.get(download)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), b"Published report")
        response.close()
        self.assertIn(report.uuid, [row["uuid"] for row in member.get(report_root, {"month": month}).data["reports"]])

        with patch("lens.tasks.session_workspace_cleanup_task.delay"):
            response = self.client.delete(self.run_url(occurrence))
        self.assertEqual(response.status_code, 204, response.data)
        self.assertFalse(Run.objects.filter(pk=run.pk).exists())
        self.assertFalse(Session.objects.filter(pk=session.pk).exists())
        self.assertFalse(Message.objects.filter(session=session).exists())
        self.assertTrue(SessionCleanupOperation.objects.filter(session_uuid=session.uuid).exists())
        self.assertFalse(AutomationDelivery.objects.filter(pk=delivery.pk).exists())
        self.assertFalse(AutomationReport.objects.filter(pk=report.pk).exists())
        for file in (artifact, draft):
            self.assertFalse(RunOutputFile.objects.filter(pk=file.pk).exists())
            self.assertFalse(file.file.storage.exists(file.file.name))
        self.assertTrue(older_file.file.storage.exists(older_file.file.name))
        self.assertEqual(member.get(detail).status_code, 404)
        self.assertEqual(member.get(download).status_code, 404)
        self.assertNotIn(
            report.uuid, [row["uuid"] for row in member.get(report_root, {"month": month}).data["reports"]]
        )
        self.assertEqual(member.get(f"{report_root}{older.report.uuid}/").status_code, 200)
        self.assertFalse(finalize_execution(occurrence.pk))
        self.assertEqual(self.client.delete(self.run_url(occurrence)).status_code, 404)
        self.assertTrue(
            AuditLog.objects.filter(action="automation_execution.delete", resource_id=occurrence.uuid).exists()
        )
        task = self.client.get(f"{ROOT}{self.task.uuid}/").data
        self.assertEqual(task["latest_scheduled"]["uuid"], str(older.uuid))
        self.task.refresh_from_db()
        self.assertEqual(self.task.next_run_at, next_run)

    def test_delete_execution_is_scoped_and_refuses_active_work(self):
        self.task.channels.add(task_tests.AutomationTaskTests.channel_for(self.tenant, "Reports"))
        occurrence = self.fire()
        response = self.client.delete(self.run_url(occurrence))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "AUTOMATION_DELETE_ACTIVE")
        self.finish(occurrence)
        delivery = occurrence.deliveries.get()
        occurrence.deliveries.update(status=AutomationDelivery.Status.SENDING)
        history = self.client.get(f"{ROOT}{self.task.uuid}/runs/").data["results"]
        self.assertFalse(history[0]["can_delete"])
        self.assertEqual(self.client.delete(self.run_url(occurrence)).status_code, 409)
        occurrence.deliveries.update(status=AutomationDelivery.Status.SENT)
        for user, code in ((self.member, 403), (self.outsider, 404)):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.delete(self.run_url(occurrence)).status_code, code)
        self.assertTrue(AutomationDelivery.objects.filter(pk=delivery.pk).exists())
        self.assertTrue(AutomationExecution.objects.filter(pk=occurrence.pk).exists())

    def test_delete_trial_clears_unpublished_output(self):
        with patch("lens.protected_run_delivery.publish_protected_run_enqueue"):
            response = self.client.post(f"{ROOT}{self.task.uuid}/trial/")
        self.assertEqual(response.status_code, 201)
        occurrence = self.task.executions.get(kind=AutomationExecution.Kind.TRIAL)
        output = self.upload(occurrence, "trial.md", b"Trial report")
        self.finish(occurrence, files=[output])
        self.assertFalse(AutomationReport.objects.exists())
        with patch("lens.tasks.session_workspace_cleanup_task.delay"):
            self.assertEqual(self.client.delete(self.run_url(occurrence)).status_code, 204)
        self.assertFalse(output.file.storage.exists(output.file.name))
        self.assertFalse(self.task.executions.exists())

    def test_text_reply_does_not_publish_a_report(self):
        occurrence = self.fire()
        self.finish(occurrence, content="Done. See report.md.")
        self.assertEqual(occurrence.status, AutomationExecution.Status.COMPLETED)
        self.assertFalse(AutomationReport.objects.exists())

    def test_coverage_only_partial_report_appears_in_calendar_with_original_file(self):
        occurrence = self.fire()
        original = b"<html><body><h1>Engineering report</h1></body></html>"
        file = self.upload(occurrence, "engineering-report.html", original)
        self.finish(occurrence, files=[file], outcome=Run.Outcome.PARTIAL, termination_detail=COVERAGE_ONLY)
        self.assertEqual(occurrence.status, AutomationExecution.Status.FAILED)
        self.assertFalse(finalize_execution(occurrence.pk))

        report = AutomationReport.objects.get(execution=occurrence)
        month = occurrence.scheduled_at.astimezone(ZoneInfo(self.tenant.timezone)).strftime("%Y-%m")
        root = "/api/lens/reports/"
        self.client.force_authenticate(self.member)
        self.assertEqual(self.client.get(root, {"month": month}).data["reports"], [{
            "uuid": report.uuid,
            "title": f"{self.task.name} · 部分覆盖",
            "task_uuid": self.task.uuid,
            "scheduled_at": occurrence.scheduled_at,
        }])
        url = f"{root}{report.uuid}/artifact/"
        query = {"file_format": "original", "file_uuid": file.uuid, "download": 1}
        download = self.client.get(url, query)
        self.assertEqual(download.status_code, 200)
        self.assertEqual(b"".join(download.streaming_content), original)
        self.client.force_authenticate(self.outsider)
        self.assertEqual(self.client.get(url, query).status_code, 404)

    def test_native_coverage_only_partial_report_preserves_label_for_long_names(self):
        self.tenant.default_language = "en-US"
        self.tenant.save(update_fields=["default_language"])
        self.task.name = "A" * 160
        self.task.save(update_fields=["name"])
        occurrence = self.fire()
        file = self.upload(occurrence, "report.md", b"Report with some missing sources")
        detail = {
            **COVERAGE_ONLY,
            "assessment": {**COVERAGE_ONLY["assessment"], "execution": "partial", "review": "supported"},
            "blocking_reasons": ["source_coverage_incomplete"],
        }
        self.finish(occurrence, files=[file], outcome=Run.Outcome.PARTIAL, termination_detail=detail)
        title = AutomationReport.objects.get(execution=occurrence).title
        self.assertTrue(title.endswith(" · Partial coverage"))
        self.assertEqual(len(title), 160)

    def test_partial_reports_with_missing_files_or_other_blockers_do_not_publish(self):
        scenarios = (
            (COVERAGE_ONLY, False),
            ({**COVERAGE_ONLY, "reason": "evidence_insufficient"}, True),
            ({**COVERAGE_ONLY, "trigger": "turn_limit"}, True),
            ({**COVERAGE_ONLY, "blocking_reasons": ["source_coverage_incomplete", "evidence_insufficient"]}, True),
        )
        for index, (detail, attach) in enumerate(scenarios):
            with self.subTest(detail=detail, attach=attach):
                with patch("lens.protected_run_delivery.publish_protected_run_enqueue"):
                    occurrence = dispatch_task(self.task.pk, self.now + timedelta(days=index))
                file = self.upload(occurrence, "report.md", b"The report")
                self.finish(
                    occurrence, files=[file] if attach else [], outcome=Run.Outcome.PARTIAL, termination_detail=detail,
                )
                self.assertFalse(AutomationReport.objects.filter(execution=occurrence).exists())

    def test_run_observation_records_the_task_name_without_a_user_or_api_key(self):
        occurrence = self.fire()
        original_name = self.task.name
        self.task.name = "Renamed task"
        self.task.save(update_fields=["name"])
        root = "/api/lens/admin/runs/"
        detail = self.client.get(f"{root}{occurrence.run.uuid}/")
        listing = self.client.get(root, {"source": "automation"})
        self.assertEqual(detail.status_code, 200, detail.data)
        self.assertEqual(listing.status_code, 200, listing.data)
        for record in (detail.data, listing.data["results"][0]):
            self.assertEqual(record["automation_task_name"], original_name)
            self.assertEqual(record["principal_type"], "automation")
            self.assertIsNone(record["username"])
            self.assertIsNone(record["api_key"])

    def enable_acp(self, *, report_node=True, profile=ACP_REPORT):
        node = self.assistant.lensnode
        runtime_profile = "automation" if profile == ACP_REPORT else "interactive"
        node.labels[CAPABILITY_LABEL].extend(runtime_labels(
            "test-r1", profile=runtime_profile,
        )[CAPABILITY_LABEL])
        if profile == ACP_REPORT and not report_node:
            node.labels["chatgpt_read_only_v1"] = False
        node.save(update_fields=["labels"])
        self.assistant.visibility = Assistant.Visibility.PRIVATE
        self.assistant.runtime_connection_id = CODEX_CONNECTION
        self.assistant.settings = {"execution_profile": profile}
        self.assistant.save(update_fields=["visibility", "runtime_connection", "settings"])

    def issue_api_key(self, assistants):
        """Issue a real bearer credential scoped to the listed Assistants."""

        return TenantApiKey.issue(
            tenant=self.tenant, name="External Agent", scope=TenantApiKey.Scope.SELECTED,
            assistant_uuids=[str(assistant.uuid) for assistant in assistants], created_by=self.admin, expires_at=None,
        )

    def post_run(self, client, principal):
        """Run the same Assistant and question through the session endpoint."""

        session = create_assistant_session(self.assistant.uuid, principal)
        response = client.post(
            f"/api/lens/sessions/{session.uuid}/runs/", {"question": self.task.instruction}, format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        return session.run_set.get()

    def test_standard_run_uses_same_runtime_and_tools_for_every_trigger(self):
        """Check the start payload for chat, API, scheduled, trial and delegated runs."""

        node = self.assistant.lensnode
        node.labels = {
            "tenant_storage_v1": True,
            **runtime_labels("test-r1", runtime_id="deep-agents", profile="interactive"),
        }
        node.save(update_fields=["labels"])
        self.task.name = "测试质量日报"
        self.task.save(update_fields=["name"])
        self.assistant.settings = {"execution_budget": {"max_tokens": 30000, "max_agent_turns": 22}}
        self.assistant.save(update_fields=["settings"])
        env = EnvironmentVariableSet(tenant=self.tenant, name="Shared fixture")
        env.set_values({"SKILL_TOKEN": "fixture-skill-token"})
        env.save()
        skill = Skill.objects.create(
            tenant=self.tenant, name="Quality instructions",
            definition={"environment": [{"name": "SKILL_TOKEN", "required": True}]},
        )
        AssistantSkill.objects.create(assistant=self.assistant, skill=skill, environment_variable_set=env)
        mcp = MCPServer.objects.create(
            tenant=self.tenant, name="Quality data", transport=MCPServer.Transport.URL,
            endpoint="https://example.com/mcp",
        )
        AssistantMCP.objects.create(assistant=self.assistant, mcp=mcp)
        connection = Connection.objects.create(
            tenant=self.tenant, name="Quality repository", plugin_key="github", endpoint="https://github.com",
            allowed_scope={"repositories": ["owner/project"]},
        )
        AssistantPluginBinding.objects.create(assistant=self.assistant, connection=connection)
        parent_assistant = Assistant.objects.create(
            tenant=self.tenant, lensnode=node, name="Coordinator", slug="coordinator",
            agent_model_ref=self.assistant.agent_model_ref, visibility=Assistant.Visibility.TENANT,
            routing_mode=Assistant.Mode.SMART,
        )
        parent_assistant.collaboration_members.add(self.assistant)
        key, token = self.issue_api_key([self.assistant, parent_assistant])
        api = APIClient()
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        with patch("lens.protected_run_delivery.publish_protected_run_enqueue"):
            chat_run = self.post_run(self.client, self.admin)
            api_run = self.post_run(api, ApiKeyPrincipal(key))
            scheduled = self.fire()
            parent = create_execution_run(
                create_assistant_session(parent_assistant.uuid, ApiKeyPrincipal(key)),
                "Delegate quality checks", enqueue=False,
            )
            with patch("lens.services._publish_lensnode_message"):
                execute_answer_run(parent)
            node_client = APIClient()
            node_client.credentials(HTTP_AUTHORIZATION="Bearer slv2.test-only")
            delegated = node_client.post(f"/api/lens/lensnode/runs/{parent.uuid}/delegations/", {
                "assistant_uuid": str(self.assistant.uuid), "question": self.task.instruction,
                "delegation_key": "quality-within-scope",
            }, format="json")
            self.assertEqual(delegated.status_code, 202, delegated.data)
        self.assertIsNotNone(scheduled.run_id, scheduled.reason)
        child = parent.delegated_runs.get()
        self.assertEqual(child.session.api_key_id, key.pk)
        self.assertIsNone(child.session.user_id)
        self.assertEqual(scheduled.run.session.api_key.purpose, TenantApiKey.Purpose.AUTOMATION)

        fields = (
            "task", "loaded_skills", "loaded_mcps", "loaded_plugins", "agent_rounds", "tool_budget",
            "token_budget", "max_agent_turns", "agent_model_ref", SNAPSHOT_KEY, "chatgpt_read_only_v1",
            "automation_deliverables_v1",
        )
        commands = []
        for run in (chat_run, api_run, child, scheduled.run):
            with patch("lens.services._publish_lensnode_message") as publish:
                execute_answer_run(run)
            run.refresh_from_db()
            self.assertTrue(publish.called, run.error)
            commands.append(publish.call_args.args[2]["payload"])
            self.assertNotIn("fixture-skill-token", str(run.execution.loaded_skills))
            finish_lensnode_run(run.uuid, Run.Status.DONE, final_content="Fixture report")
        with patch("lens.protected_run_delivery.publish_protected_run_enqueue"):
            trial = start_trial(self.task)
        self.assertIsNotNone(trial.run_id, trial.reason)
        with patch("lens.services._publish_lensnode_message") as publish:
            execute_answer_run(trial.run)
        commands.append(publish.call_args.args[2]["payload"])
        expected = {key: commands[0].get(key) for key in fields}
        for command in commands:
            self.assertNotIn("use_acp", command)
            self.assertEqual({key: command.get(key) for key in fields}, expected)
        self.assertEqual(commands[0]["loaded_skills"][0]["environment"], {"SKILL_TOKEN": "fixture-skill-token"})
        self.assertEqual(len(commands[0]["loaded_mcps"]), 1)
        self.assertEqual(len(commands[0]["loaded_plugins"]), 1)
        self.assertEqual(commands[0]["max_agent_turns"], 22)
        self.assertIsNone(commands[0].get("automation_deliverables_v1"))

        key.assistant_uuids = [str(parent_assistant.uuid)]
        key.save(update_fields=["assistant_uuids"])
        denied = node_client.post(f"/api/lens/lensnode/runs/{parent.uuid}/delegations/", {
            "assistant_uuid": str(self.assistant.uuid), "question": self.task.instruction,
            "delegation_key": "quality-scope-revoked",
        }, format="json")
        self.assertEqual(denied.status_code, 400, denied.data)
        self.assertEqual(denied.data["detail"], "SUBAGENT_UNAVAILABLE")

    def test_scheduled_smart_run_is_scoped_to_its_configured_members(self):
        """Keep configured collaborators available without granting unrelated assistants."""

        coordinator = Assistant.objects.create(
            tenant=self.tenant, lensnode=self.assistant.lensnode, name="Scheduled coordinator",
            slug="scheduled-coordinator", agent_model_ref=self.assistant.agent_model_ref,
            visibility=Assistant.Visibility.TENANT, routing_mode=Assistant.Mode.SMART,
        )
        coordinator.collaboration_members.add(self.assistant)
        self.task.assistant = coordinator
        self.task.save(update_fields=["assistant"])
        occurrence = self.fire()
        self.assertIsNotNone(occurrence.run_id, occurrence.reason)
        self.assertEqual(occurrence.run.session.source, Session.Source.AUTOMATION)
        self.assertEqual(occurrence.run.session.routing_mode, Session.RoutingMode.SMART)
        self.assertEqual(
            occurrence.run.session.api_key.assistant_uuids, [str(coordinator.uuid), str(self.assistant.uuid)],
        )
        self.assertEqual(
            [entry["uuid"] for entry in occurrence.run.execution.runtime_snapshot["subagents"]],
            [str(self.assistant.uuid)],
        )
        coordinator.collaboration_members.remove(self.assistant)
        with self.assertRaisesMessage(LensNodeDispatchError, "AUTOMATION_IDENTITY_UNAVAILABLE"):
            validate_automation_run(occurrence.run)

    def test_revoked_skill_blocks_chat_api_and_scheduled_runs_before_dispatch(self):
        """Do not send removed capabilities from a queued snapshot to a node."""

        skill = Skill.objects.create(tenant=self.tenant, name="Shared instructions")
        binding = AssistantSkill.objects.create(assistant=self.assistant, skill=skill)
        key, _ = self.issue_api_key([self.assistant])
        with patch("lens.protected_run_delivery.publish_protected_run_enqueue"):
            chat = create_execution_run(create_assistant_session(self.assistant.uuid, self.admin), "Check")
            api = create_execution_run(create_assistant_session(self.assistant.uuid, ApiKeyPrincipal(key)), "Check")
            scheduled = self.fire()
        self.assertIsNotNone(scheduled.run_id, scheduled.reason)
        binding.delete()
        for run in (chat, api, scheduled.run):
            with (
                patch("lens.services._publish_lensnode_message") as publish,
                self.assertRaisesMessage(LensNodeDispatchError, "EXECUTION_RESOURCE_REVOKED"),
            ):
                execute_answer_run(run)
            run.refresh_from_db()
            publish.assert_not_called()
            self.assertEqual(run.status, Run.Status.FAILED)
            self.assertEqual(run.error, "EXECUTION_RESOURCE_REVOKED")

    def test_standard_acp_does_not_require_a_report_node(self):
        """A standard ACP Assistant uses its ordinary runtime from the scheduler."""

        self.enable_acp(report_node=False, profile="standard")
        occurrence = self.fire()
        self.assertIsNotNone(occurrence.run_id, occurrence.reason)
        with patch("lens.services._publish_lensnode_message") as publish:
            execute_answer_run(occurrence.run)
        command = publish.call_args.args[2]["payload"]
        self.assertEqual(command[SNAPSHOT_KEY]["runtime_id"], "codex")
        self.assertNotIn("use_acp", command)
        self.assertNotIn("chatgpt_read_only_v1", command)
        self.assertNotIn("automation_deliverables_v1", command)

    def configure_testplanit(self, *, digest=TESTPLANIT_PACKAGE_HASH, tenant=None):
        """Bind the reviewed package to an encrypted environment for the scheduled task."""

        node = self.assistant.lensnode
        node.labels[CAPABILITY_LABEL].extend(runtime_labels(
            "test-r1", runtime_id=TESTPLANIT, profile="automation",
        )[CAPABILITY_LABEL])
        node.save(update_fields=["labels"])
        self.assistant.settings = {"execution_profile": TESTPLANIT_REPORT}
        self.assistant.save(update_fields=["settings"])
        self.task.name = "Quality checks renamed"
        self.task.save(update_fields=["name"])
        env = EnvironmentVariableSet(tenant=tenant or self.tenant, name="QA")
        env.set_values({"TESTPLANIT_TOKEN": "test-token", "UNAPPROVED": "private"})
        env.save()
        skill = Skill.objects.create(
            tenant=self.tenant, name=TESTPLANIT_PACKAGE, package_name=TESTPLANIT_PACKAGE, package_hash=digest,
            definition={"environment": [{"name": "UNAPPROVED"}], "api": {"method": "POST"}},
        )
        AssistantSkill.objects.create(assistant=self.assistant, skill=skill, environment_variable_set=env)
        return env

    def test_testplanit_dispatches_only_the_approved_skill_on_the_protected_node(self):
        env = self.configure_testplanit()
        other = Skill.objects.create(tenant=self.tenant, name="Unrelated skill")
        AssistantSkill.objects.create(assistant=self.assistant, skill=other)
        occurrence = self.fire()
        self.assertIsNotNone(occurrence.run_id, occurrence.reason)
        execution = occurrence.run.execution
        self.assertNotIn("test-token", str(execution.loaded_skills))
        with patch("lens.services._publish_lensnode_message") as publish:
            execute_answer_run(occurrence.run)
        event = publish.call_args.args[2]
        self.assertEqual(event["type"], "lensnode.run_start_v2")
        command = event["payload"]
        self.assertEqual(command[SNAPSHOT_KEY]["runtime_id"], TESTPLANIT)
        self.assertTrue(command["chatgpt_read_only_v1"])
        self.assertEqual(command["loaded_plugins"], [])
        self.assertEqual(command["loaded_mcps"], [])
        self.assertEqual(len(command["loaded_skills"]), 1)
        self.assertEqual(command["loaded_skills"][0]["environment"], {"TESTPLANIT_TOKEN": "test-token"})
        with patch("lens.protected_run_delivery.publish_protected_run_enqueue"):
            chat = self.post_run(self.client, self.admin)
        with patch("lens.services._publish_lensnode_message") as publish:
            execute_answer_run(chat)
        chat_command = publish.call_args.args[2]["payload"]
        for attribute in ("testplanit_automation_v1", "chatgpt_read_only_v1", "loaded_skills", "loaded_mcps",
                          "loaded_plugins", "automation_deliverables_v1"):
            self.assertEqual(chat_command[attribute], command[attribute])

        response = APIClient().post(
            "/api/lens/lensnode/deliverables/",
            {"run_uuid": str(chat.uuid), "file": SimpleUploadedFile("draft.html", b"<p>Draft</p>")},
            format="multipart", HTTP_AUTHORIZATION="Bearer slv2.test-only",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertIsNone(chat.output_files.get().message_id)

        env.enabled = False
        env.save(update_fields=["enabled"])
        with self.assertRaisesRegex(LensNodeDispatchError, "TESTPLANIT_REPORT_PACKAGE_UNAUTHORIZED"):
            validate_execution_authority(occurrence.run)

    def bind_github_connection(self, repositories, *, token="connection-token", status=Connection.Status.ACTIVE):
        """Bind one encrypted GitHub Connection to the TestPlanIt report assistant."""

        material = SecretMaterial.objects.create(name="GitHub PAT")
        version = SecretVersion(material=material, status="active")
        version.set_value(token)
        version.save()
        connection = Connection.objects.create(
            tenant=self.tenant, name="OnePro", plugin_key="github", endpoint="https://github.com",
            allowed_scope={"repositories": repositories}, secret_version=version, status=status,
        )
        AssistantPluginBinding.objects.create(assistant=self.assistant, connection=connection)
        return connection

    def test_testplanit_uses_bound_github_connection_secret_within_scope(self):
        env = self.configure_testplanit()
        env.set_values({
            "TESTPLANIT_TOKEN": "test-token", "GITHUB_TOKEN": "environment-token",
            "QUALITY_PROJECT_MAP": '{"1": {"repo": "owner/project"}}',
        })
        env.save(update_fields=["encrypted_values"])
        self.bind_github_connection(["owner/project"])
        occurrence = self.fire()
        self.assertIsNotNone(occurrence.run_id, occurrence.reason)
        execution = occurrence.run.execution
        self.assertNotIn("connection-token", str(execution.loaded_skills))
        with patch("lens.services._publish_lensnode_message") as publish:
            execute_answer_run(occurrence.run)
        command = publish.call_args.args[2]["payload"]
        self.assertEqual(command["loaded_plugins"], [])
        environment = command["loaded_skills"][0]["environment"]
        self.assertEqual(environment["GITHUB_TOKEN"], "connection-token")
        self.assertEqual(environment["TESTPLANIT_TOKEN"], "test-token")

    def test_testplanit_rejects_github_repository_outside_connection_scope(self):
        env = self.configure_testplanit()
        env.set_values({
            "TESTPLANIT_TOKEN": "test-token",
            "QUALITY_PROJECT_MAP": '{"1": {"repo": "owner/other"}}',
        })
        env.save(update_fields=["encrypted_values"])
        self.bind_github_connection(["owner/project"])
        occurrence = self.fire()
        self.assertIsNotNone(occurrence.run_id, occurrence.reason)
        with self.assertRaisesMessage(
            LensNodeDispatchError, "TESTPLANIT_REPORT_GITHUB_REPOSITORY_OUTSIDE_SCOPE"
        ):
            validate_run_dispatch(occurrence.run)

    def test_testplanit_rejects_organization_selector_with_scoped_github_connection(self):
        env = self.configure_testplanit()
        env.set_values({"TESTPLANIT_TOKEN": "test-token", "GITHUB_PROJECT": "owner"})
        env.save(update_fields=["encrypted_values"])
        self.bind_github_connection(["owner/project"])
        occurrence = self.fire()
        self.assertIsNotNone(occurrence.run_id, occurrence.reason)
        with self.assertRaisesMessage(LensNodeDispatchError, "TESTPLANIT_REPORT_GITHUB_SCOPE_INVALID"):
            validate_run_dispatch(occurrence.run)

    def test_testplanit_rejects_unavailable_github_connection(self):
        env = self.configure_testplanit()
        env.set_values({
            "TESTPLANIT_TOKEN": "test-token",
            "QUALITY_PROJECT_MAP": '{"1": {"repo": "owner/project"}}',
        })
        env.save(update_fields=["encrypted_values"])
        connection = self.bind_github_connection(["owner/project"])
        connection.status = Connection.Status.DISABLED
        connection.save(update_fields=["status"])
        occurrence = self.fire()
        self.assertIsNotNone(occurrence.run_id, occurrence.reason)
        with self.assertRaisesMessage(
            LensNodeDispatchError, "TESTPLANIT_REPORT_GITHUB_CONNECTION_UNAVAILABLE"
        ):
            validate_run_dispatch(occurrence.run)

    def test_testplanit_without_github_connection_keeps_environment_token(self):
        env = self.configure_testplanit()
        env.set_values({
            "TESTPLANIT_TOKEN": "test-token", "GITHUB_TOKEN": "environment-token",
            "QUALITY_PROJECT_MAP": '{"1": {"repo": "owner/project"}}',
        })
        env.save(update_fields=["encrypted_values"])
        occurrence = self.fire()
        self.assertIsNotNone(occurrence.run_id, occurrence.reason)
        with patch("lens.services._publish_lensnode_message") as publish:
            execute_answer_run(occurrence.run)
        command = publish.call_args.args[2]["payload"]
        self.assertEqual(command["loaded_plugins"], [])
        self.assertEqual(
            command["loaded_skills"][0]["environment"]["GITHUB_TOKEN"], "environment-token",
        )

    def test_testplanit_github_environment_falls_back_without_enabled_binding(self):
        values = {"GITHUB_TOKEN": "environment-token"}
        self.assertEqual(testplanit_github_environment(self.assistant, values), values)
        connection = self.bind_github_connection(["owner/project"])
        AssistantPluginBinding.objects.filter(assistant=self.assistant, connection=connection).update(enabled=False)
        self.assertEqual(testplanit_github_environment(self.assistant, values), values)

    def test_testplanit_github_environment_accepts_unrestricted_and_repository_scopes(self):
        connection = self.bind_github_connection(["*"])
        environment = testplanit_github_environment(self.assistant, {"GITHUB_PROJECT": "owner"})
        self.assertEqual(environment["GITHUB_TOKEN"], "connection-token")
        connection.allowed_scope = {"repositories": [" owner/project "]}
        connection.save(update_fields=["allowed_scope"])
        for selector in ("owner/project", "Owner/Project", "https://github.com/owner/project/"):
            with self.subTest(selector=selector):
                environment = testplanit_github_environment(
                    self.assistant, {"GITHUB_PROJECT": selector},
                )
                self.assertEqual(environment["GITHUB_TOKEN"], "connection-token")

    def test_testplanit_github_environment_rejects_invalid_scope_configuration(self):
        connection = self.bind_github_connection(["owner/project"])
        cases = (
            ({"QUALITY_PROJECT_MAP": "not-json"}, "TESTPLANIT_REPORT_GITHUB_SCOPE_INVALID"),
            ({"QUALITY_PROJECT_MAP": "[]"}, "TESTPLANIT_REPORT_GITHUB_SCOPE_INVALID"),
            ({"QUALITY_PROJECT_MAP": '{"1": "owner/project"}'}, "TESTPLANIT_REPORT_GITHUB_SCOPE_INVALID"),
            (
                {"QUALITY_PROJECT_MAP": '{"1": {"repo": "owner/other"}}'},
                "TESTPLANIT_REPORT_GITHUB_REPOSITORY_OUTSIDE_SCOPE",
            ),
            ({"GITHUB_PROJECT": "owner"}, "TESTPLANIT_REPORT_GITHUB_SCOPE_INVALID"),
            (
                {"GITHUB_PROJECT": "https://github.com/owner/other"},
                "TESTPLANIT_REPORT_GITHUB_REPOSITORY_OUTSIDE_SCOPE",
            ),
            ({"GITHUB_PROJECT": "https://gitlab.com/owner/project"}, "TESTPLANIT_REPORT_GITHUB_SCOPE_INVALID"),
        )
        for values, code in cases:
            with self.subTest(values=values), self.assertRaisesMessage(LensNodeDispatchError, code):
                testplanit_github_environment(self.assistant, values)
        for scope in ({}, {"repositories": []}, {"repositories": ["not a repo"]}):
            connection.allowed_scope = scope
            connection.save(update_fields=["allowed_scope"])
            with self.subTest(scope=scope), self.assertRaisesMessage(
                LensNodeDispatchError, "TESTPLANIT_REPORT_GITHUB_SCOPE_INVALID"
            ):
                testplanit_github_environment(self.assistant, {})

    def test_testplanit_github_environment_rejects_ambiguous_or_unavailable_connection(self):
        connection = self.bind_github_connection(["owner/project"])
        second = self.bind_github_connection(["owner/project"])
        with self.assertRaisesMessage(LensNodeDispatchError, "TESTPLANIT_REPORT_GITHUB_CONNECTION_AMBIGUOUS"):
            testplanit_github_environment(self.assistant, {})
        AssistantPluginBinding.objects.filter(assistant=self.assistant, connection=second).update(enabled=False)
        self.assertEqual(
            testplanit_github_environment(self.assistant, {})["GITHUB_TOKEN"], "connection-token",
        )
        secret = connection.secret_version
        secret.status = "disabled"
        secret.save(update_fields=["status"])
        with self.assertRaisesMessage(LensNodeDispatchError, "TESTPLANIT_REPORT_GITHUB_CONNECTION_UNAVAILABLE"):
            testplanit_github_environment(self.assistant, {})
        secret.status = "active"
        secret.save(update_fields=["status"])
        secret.material.status = "disabled"
        secret.material.save(update_fields=["status"])
        with self.assertRaisesMessage(LensNodeDispatchError, "TESTPLANIT_REPORT_GITHUB_CONNECTION_UNAVAILABLE"):
            testplanit_github_environment(self.assistant, {})
        secret.material.status = "active"
        secret.material.save(update_fields=["status"])
        SecretVersion.objects.filter(pk=secret.pk).update(encrypted_value="")
        with self.assertRaisesMessage(LensNodeDispatchError, "TESTPLANIT_REPORT_GITHUB_CONNECTION_UNAVAILABLE"):
            testplanit_github_environment(self.assistant, {})
        SecretVersion.objects.filter(pk=secret.pk).update(encrypted_value=secret.encrypted_value)
        connection.endpoint = "https://api.github.com"
        connection.save(update_fields=["endpoint"])
        with self.assertRaisesMessage(LensNodeDispatchError, "TESTPLANIT_REPORT_GITHUB_CONNECTION_UNAVAILABLE"):
            testplanit_github_environment(self.assistant, {})
        connection.endpoint = "https://github.com"
        connection.tenant = self.other
        connection.save(update_fields=["endpoint", "tenant"])
        with self.assertRaisesMessage(LensNodeDispatchError, "TESTPLANIT_REPORT_GITHUB_CONNECTION_UNAVAILABLE"):
            testplanit_github_environment(self.assistant, {})
        connection.secret_version = None
        connection.save(update_fields=["secret_version"])
        with self.assertRaisesMessage(LensNodeDispatchError, "TESTPLANIT_REPORT_GITHUB_CONNECTION_UNAVAILABLE"):
            testplanit_github_environment(self.assistant, {})

    def test_testplanit_cannot_use_a_nonapproved_package_or_foreign_environment(self):
        for overrides in ({"digest": "unreviewed"}, {"tenant": self.other}):
            with self.subTest(overrides=overrides), transaction.atomic():
                self.configure_testplanit(**overrides)
                result = self.fire()
                self.assertIsNone(result.run_id)
                self.assertEqual(result.reason, "TESTPLANIT_REPORT_PACKAGE_UNAUTHORIZED")
                transaction.set_rollback(True)

    def test_testplanit_does_not_publish_an_incomplete_report_set(self):
        self.configure_testplanit()
        occurrence = self.fire()
        self.assertIsNotNone(occurrence.run_id, occurrence.reason)
        wrong = self.upload(occurrence, "unrelated.html", b"<html><p>Not the dashboard</p></html>")
        self.finish(occurrence, files=[wrong])
        self.assertEqual(occurrence.reason, "AUTOMATION_NO_OUTPUT")
        self.assertFalse(AutomationReport.objects.filter(execution=occurrence).exists())

    def test_acp_report_requires_an_upgraded_node(self):
        self.enable_acp(report_node=False)
        occurrence = self.fire()
        self.assertIsNone(occurrence.run_id)
        self.assertEqual(occurrence.reason, "REPORT_NODE_UNAVAILABLE")

    def test_automation_dispatch_retains_bound_mcp(self):
        mcp = MCPServer.objects.create(
            tenant=self.tenant,
            name="QA MCP",
            transport=MCPServer.Transport.URL,
            endpoint="https://mcp.example.test/rpc",
        )
        AssistantMCP.objects.create(assistant=self.assistant, mcp=mcp)
        occurrence = self.fire()
        self.assertIsNotNone(occurrence.run_id, occurrence.reason)
        validate_automation_run(occurrence.run)
        with patch("lens.services._publish_lensnode_message") as publish:
            execute_answer_run(occurrence.run)
        payload = publish.call_args.args[2]["payload"]
        self.assertEqual(payload["loaded_mcps"][0]["mcp_name"], "QA MCP")
        self.assertNotIn("chatgpt_read_only_v1", payload)
        self.finish(occurrence)

        self.enable_acp(profile="standard")
        self.task.refresh_from_db()
        with patch("lens.protected_run_delivery.publish_protected_run_enqueue"):
            acp_occurrence = dispatch_task(self.task.pk, self.now + timedelta(days=1))
        self.assertIsNotNone(acp_occurrence.run_id, acp_occurrence.reason)
        validate_automation_run(acp_occurrence.run)
        with patch("lens.services._publish_lensnode_message") as publish:
            execute_answer_run(acp_occurrence.run)
        payload = publish.call_args.args[2]["payload"]
        self.assertEqual(payload[SNAPSHOT_KEY]["runtime_id"], "codex")
        self.assertEqual(payload["loaded_mcps"][0]["mcp_name"], "QA MCP")
        self.assertNotIn("chatgpt_read_only_v1", payload)

    def test_acp_automation_dispatches_tenant_tools_and_publishes_html(self):
        self.enable_acp()
        connection = Connection.objects.create(
            tenant=self.tenant, name="Engineering repository", plugin_key="github",
            endpoint="https://github.com", allowed_scope={"repositories": ["owner/project"]},
        )
        binding = AssistantPluginBinding.objects.create(assistant=self.assistant, connection=connection)
        foreign = Connection.objects.create(
            tenant=self.other, name="Unrelated repository", plugin_key="github",
            endpoint="https://github.com", allowed_scope={"repositories": ["foreign/project"]},
        )
        AssistantPluginBinding.objects.create(assistant=self.assistant, connection=foreign)
        skill = Skill.objects.create(
            tenant=self.tenant, name="Reporting style",
            definition={"environment": [{"name": "UNUSED", "required": True}], "instructions": "Summarize findings."},
        )
        AssistantSkill.objects.create(assistant=self.assistant, skill=skill)
        occurrence = self.fire()
        self.assertIsNotNone(occurrence.run_id, occurrence.reason)
        self.assertIsNone(occurrence.run.session.user_id)
        with patch("lens.services._publish_lensnode_message") as publish:
            execute_answer_run(occurrence.run)
        event = publish.call_args.args[2]
        self.assertEqual(event["type"], "lensnode.run_start_v2")
        command = event["payload"]
        self.assertEqual(command[SNAPSHOT_KEY]["runtime_id"], "codex")
        self.assertTrue(command["chatgpt_read_only_v1"])
        self.assertTrue(command["automation_deliverables_v1"])
        self.assertNotIn("automation_task_name", command)
        self.assertFalse(command["engineering_report_required"])
        self.assertEqual(command["automation_reference_time"], self.now.isoformat())
        self.assertEqual(command["tenant_uuid"], str(self.tenant.pk))
        self.assertEqual(command["loaded_mcps"], [])
        self.assertEqual([plugin["connection_uuid"] for plugin in command["loaded_plugins"]], [str(connection.uuid)])
        self.assertTrue(all(tool["side_effect"] == "none" for tool in command["loaded_plugins"][0]["tools"]))
        report_skill = next(item for item in command["loaded_skills"] if item.get("skill_uuid") == str(skill.uuid))
        self.assertEqual(report_skill["environment"], {})
        self.assertNotIn("environment", report_skill["definition"])

        node_client = APIClient()
        node_client.credentials(HTTP_AUTHORIZATION="Bearer slv2.test-only")
        url = "/api/lens/plugin-runtime/"
        payload = {
            "run_uuid": str(occurrence.run.uuid), "connection_uuid": str(connection.uuid),
            "tool_key": "github_read_file", "call_id": "acp-read", "arguments": {
                "repository": "owner/project", "path": "README.md",
            },
        }
        for denied in ({"connection_uuid": str(foreign.uuid)}, {"tool_key": "github_write_file"}):
            result = node_client.post(f"{url}tool-snapshots/", {**payload, **denied}, format="json")
            self.assertEqual(result.status_code, 403, result.data)
        result = node_client.post(f"{url}tool-snapshots/", payload, format="json")
        self.assertEqual(result.status_code, 201, result.data)
        snapshot = {"snapshot_uuid": result.data["snapshot_uuid"]}
        lease = node_client.post(f"{url}leases/", snapshot, format="json")
        self.assertEqual(lease.status_code, 201, lease.data)
        material_url = f"{url}leases/{lease.data['lease_uuid']}/material/"
        Connection.objects.filter(pk=connection.pk).update(allowed_scope={"repositories": ["other/project"]})
        self.assertEqual(node_client.post(f"{url}tool-snapshots/", payload, format="json").status_code, 403)
        self.assertEqual(node_client.post(material_url, {}, format="json").status_code, 403)
        Connection.objects.filter(pk=connection.pk).update(allowed_scope=connection.allowed_scope)
        binding.delete()
        self.assertEqual(node_client.post(f"{url}tool-snapshots/", payload, format="json").status_code, 403)
        self.assertEqual(node_client.post(f"{url}leases/", snapshot, format="json").status_code, 403)
        material = node_client.post(material_url, {}, format="json")
        self.assertEqual(material.status_code, 403, material.data)

        artifact = self.upload(occurrence, "engineering.html", b"<html><body>Engineering report</body></html>")
        self.finish(occurrence, files=[artifact])
        self.assertEqual(occurrence.status, AutomationExecution.Status.COMPLETED)
        self.assertEqual(AutomationReport.objects.get(execution=occurrence).files.get(), artifact)

    def test_non_acp_automation_uses_the_same_filtered_resources_and_tool_snapshots(self):
        connection = Connection.objects.create(
            tenant=self.tenant, name="Engineering repository", plugin_key="github",
            endpoint="https://github.com", allowed_scope={"repositories": ["owner/project"]},
        )
        AssistantPluginBinding.objects.create(assistant=self.assistant, connection=connection)
        foreign = Connection.objects.create(
            tenant=self.other, name="Unrelated repository", plugin_key="github",
            endpoint="https://github.com", allowed_scope={"repositories": ["foreign/project"]},
        )
        AssistantPluginBinding.objects.create(assistant=self.assistant, connection=foreign)
        env = EnvironmentVariableSet(tenant=self.tenant, name="Reporting secret")
        env.set_values({"REPORT_SECRET": "secret-value"})
        env.save()
        skill = Skill.objects.create(
            tenant=self.tenant, name="Reporting style",
            definition={
                "environment": [{"name": "REPORT_SECRET"}],
                "api": {"method": "POST"},
                "transforms": {"transform": "value"},
                "instructions": "Summarize findings.",
            },
        )
        AssistantSkill.objects.create(assistant=self.assistant, skill=skill, environment_variable_set=env)
        occurrence = self.fire()
        self.assertIsNotNone(occurrence.run_id, occurrence.reason)
        with patch("lens.services._publish_lensnode_message") as publish:
            execute_answer_run(occurrence.run)
        event = publish.call_args.args[2]
        self.assertEqual(event["type"], "lensnode.run_start_v2")
        command = event["payload"]
        self.assertEqual(command[SNAPSHOT_KEY]["runtime_id"], "deep-agents")
        self.assertNotIn("chatgpt_read_only_v1", command)
        self.assertNotIn("automation_deliverables_v1", command)
        self.assertEqual(command["loaded_mcps"], [])
        self.assertEqual([plugin["connection_uuid"] for plugin in command["loaded_plugins"]], [str(connection.uuid)])
        self.assertTrue(all(tool["side_effect"] == "none" for tool in command["loaded_plugins"][0]["tools"]))
        report_skill = next(item for item in command["loaded_skills"] if item.get("skill_uuid") == str(skill.uuid))
        self.assertEqual(report_skill["environment"], {"REPORT_SECRET": "secret-value"})
        self.assertEqual(report_skill["environment_variable_set_uuid"], str(env.uuid))
        self.assertIn("environment", report_skill["definition"])
        self.assertEqual(report_skill["definition"]["instructions"], "Summarize findings.")
        self.assertNotIn("secret-value", str(occurrence.run.execution.loaded_skills))

        node_client = APIClient()
        node_client.credentials(HTTP_AUTHORIZATION="Bearer slv2.test-only")
        url = "/api/lens/plugin-runtime/"
        payload = {
            "run_uuid": str(occurrence.run.uuid), "connection_uuid": str(connection.uuid),
            "tool_key": "github_read_file", "call_id": "automation-read", "arguments": {
                "repository": "owner/project", "path": "README.md",
            },
        }
        for denied in ({"connection_uuid": str(foreign.uuid)}, {"tool_key": "github_write_file"}):
            result = node_client.post(f"{url}tool-snapshots/", {**payload, **denied}, format="json")
            self.assertEqual(result.status_code, 403, result.data)
        result = node_client.post(f"{url}tool-snapshots/", payload, format="json")
        self.assertEqual(result.status_code, 201, result.data)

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

    def test_tick_dispatches_enabled_due_tasks(self):
        paused = AutomationTask.objects.create(
            tenant=self.tenant,
            assistant=self.assistant,
            name="Paused check",
            instruction=self.task.instruction,
            schedule=self.task.schedule,
            next_run_at=self.now,
        )
        with (
            patch("lens.automation.timezone.now", return_value=self.now),
            patch("lens.protected_run_delivery.publish_protected_run_enqueue"),
            patch("lens.automation_notifications.dispatch_deliveries"),
        ):
            automation_tick()
        self.assertIsNotNone(self.task.executions.get().run_id)
        self.assertFalse(paused.executions.exists())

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
        source = DataSource.objects.create(
            tenant=self.tenant, name="Fixture", source_type=DataSource.SourceType.UPLOAD,
            lensnode=self.assistant.lensnode,
        )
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
        validate_execution_authority(occurrence.run)
        binding.delete()
        with self.assertRaisesMessage(LensNodeDispatchError, "EXECUTION_DATASOURCE_REVOKED"):
            validate_execution_authority(occurrence.run)

    def test_reports_share_one_live_and_publication_time_authorization(self):
        group = task_tests.AutomationTaskTests.group_for(self.tenant, "Operations")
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
        channel = task_tests.AutomationTaskTests.channel_for(self.tenant, "Webhook")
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

    def test_testplanit_calendar_only_serves_html_with_or_without_legacy_manifest(self):
        cases = [(False, False), (False, True), (True, True)]
        for day, (legacy_snapshot, include_manifest) in enumerate(cases):
            with self.subTest(legacy_snapshot=legacy_snapshot, include_manifest=include_manifest):
                when = self.now + timedelta(days=day)
                with patch("lens.protected_run_delivery.publish_protected_run_enqueue"):
                    occurrence = dispatch_task(self.task.pk, when)
                execution = occurrence.run.execution
                if legacy_snapshot:
                    execution.runtime_snapshot.pop(SNAPSHOT_KEY)
                    execution.runtime_snapshot["testplanit_automation_v1"] = True
                else:
                    execution.runtime_snapshot[SNAPSHOT_KEY]["runtime_id"] = TESTPLANIT
                execution.save(update_fields=["runtime_snapshot"])
                dashboard = self.upload(occurrence, "00-testplanit-dashboard.html", b"<p>Dashboard</p>")
                project = self.upload(occurrence, "project.html", b"<p>Project</p>")
                files = [dashboard, project]
                if include_manifest:
                    manifest = self.upload(occurrence, "daily-report-manifest.json", b"{}")
                    files.append(manifest)
                self.finish(occurrence, files=files)
                self.assertEqual(occurrence.status, AutomationExecution.Status.COMPLETED)
                report = occurrence.report
                self.assertEqual(set(report.files.all()), {dashboard, project})
                if include_manifest:
                    report.files.add(manifest)
                url = f"/api/lens/reports/{report.uuid}/"
                detail = self.client.get(url)
                self.assertEqual(detail.status_code, 200)
                self.assertEqual(
                    {file["filename"] for file in detail.data["files"]}, {dashboard.filename, project.filename}
                )
                if include_manifest:
                    response = self.client.get(
                        url + "artifact/", {"file_uuid": manifest.uuid, "file_format": "original"}
                    )
                    self.assertEqual(response.status_code, 404)

    def test_old_report_loses_assistant_access_even_if_current_range_is_group(self):
        scheduled = self.fire()
        file = self.upload(scheduled, "report.md", b"Completed report")
        self.finish(scheduled, files=[file])
        report = AutomationReport.objects.get()
        group = task_tests.AutomationTaskTests.group_for(self.tenant, "All staff")
        self.member.groups.add(group.auth_group)
        self.task.groups.add(group)
        self.task.audience = AutomationTask.Audience.GROUP
        self.task.save(update_fields=["audience"])
        self.assistant.visibility = Assistant.Visibility.PRIVATE
        self.assistant.save(update_fields=["visibility"])
        self.client.force_authenticate(self.member)
        self.assertEqual(self.client.get(f"/api/lens/reports/{report.uuid}/").status_code, 404)

    def test_trial_isolated_and_only_failed_channel_retried(self):
        email = task_tests.AutomationTaskTests.channel_for(self.tenant, "Email", kind="email")
        webhook = task_tests.AutomationTaskTests.channel_for(self.tenant, "Webhook")
        self.task.channels.add(email, webhook)
        scheduled = self.fire()
        file = self.upload(scheduled, "report.md", b"Completed report")
        self.finish(scheduled, files=[file])
        with patch("lens.protected_run_delivery.publish_protected_run_enqueue"):
            response = self.client.post(f"{ROOT}{self.task.uuid}/trial/", {}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        trial = self.task.executions.get(uuid=response.data["uuid"], kind=AutomationExecution.Kind.TRIAL)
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
        self.task.channels.add(task_tests.AutomationTaskTests.channel_for(self.tenant, "Webhook"))
        self.task.notify_rule = AutomationTask.NotificationRule.FAILURE
        self.task.save(update_fields=["notify_rule"])
        execution = self.fire()
        partial = self.upload(execution, "partial.md", b"Partial report")
        self.finish(execution, status=Run.Status.FAILED, content="Partial result", files=[partial])
        self.assertFalse(AutomationReport.objects.exists())
        self.assertEqual(execution.deliveries.count(), 1)
        self.assertFalse(finalize_execution(execution.pk))
