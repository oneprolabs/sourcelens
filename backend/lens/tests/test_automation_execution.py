"""Exercise real scheduled queue intent, report policy, and isolated deliveries in PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch
from zoneinfo import ZoneInfo

from accounts.models import AuditLog, Tenant, TenantApiKey
from agentcore_metering.adapters.django.models import LLMConfig
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, close_old_connections, connection, transaction
from django.test import TransactionTestCase
from django.utils import timezone
from lens.automation import TESTPLANIT_PACKAGE, TESTPLANIT_PACKAGE_HASH, dispatch_task, validate_automation_run
from lens.automation_notifications import deliver_once
from lens.automation_reports import finalize_execution
from lens.datasource.snapshots import capture_session_datasources
from lens.execution import execute_answer_run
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
    Session,
    SessionCleanupOperation,
    Skill,
)
from lens.runtime_capabilities import CAPABILITY_LABEL, SNAPSHOT_KEY
from lens.runtime_catalog import CODEX_CONNECTION, TESTPLANIT
from lens.tests.test_runtime_capabilities import runtime_labels
from lens.services import LensNodeDispatchError, finish_lensnode_run
from lens.tasks import automation_tick
from rest_framework.test import APIClient

from .test_automation_tasks import ROOT, AutomationTaskTests


COVERAGE_ONLY = {
    "reason": "source_coverage_incomplete",
    "error_type": "verification",
    "assessment": {"execution": "completed", "coverage": "incomplete", "review": "not_requested"},
    "warnings": ["evidence_incomplete"],
}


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
            labels={
                "chatgpt_read_only_v1": True, "tenant_storage_v1": True,
                **runtime_labels("test-r1", runtime_id="deep-agents", profile="automation"),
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
        self.task.channels.add(AutomationTaskTests.channel_for(self.tenant, "Reports"))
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
        self.task.channels.add(AutomationTaskTests.channel_for(self.tenant, "Reports"))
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

    def enable_acp(self, *, unattended=True):
        node = self.assistant.lensnode
        node.labels[CAPABILITY_LABEL].extend(runtime_labels(
            "test-r1", profile="automation" if unattended else "interactive",
        )[CAPABILITY_LABEL])
        node.save(update_fields=["labels"])
        self.assistant.visibility = Assistant.Visibility.PRIVATE
        self.assistant.runtime_connection_id = CODEX_CONNECTION
        self.assistant.save(update_fields=["visibility", "runtime_connection"])

    def configure_testplanit(self, *, digest=TESTPLANIT_PACKAGE_HASH, tenant=None):
        """Bind the reviewed package to an encrypted environment for the scheduled task."""

        node = self.assistant.lensnode
        node.labels[CAPABILITY_LABEL].extend(runtime_labels(
            "test-r1", runtime_id=TESTPLANIT, profile="automation",
        )[CAPABILITY_LABEL])
        node.save(update_fields=["labels"])
        self.task.name = "测试质量日报"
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

        env.enabled = False
        env.save(update_fields=["enabled"])
        with self.assertRaisesRegex(LensNodeDispatchError, "AUTOMATION_TOOL_GRANT_REQUIRED"):
            validate_automation_run(occurrence.run)

    def test_testplanit_cannot_use_a_nonapproved_package_or_foreign_environment(self):
        for overrides in ({"digest": "unreviewed"}, {"tenant": self.other}):
            with self.subTest(overrides=overrides), transaction.atomic():
                self.configure_testplanit(**overrides)
                result = self.fire()
                self.assertIsNone(result.run_id)
                self.assertEqual(result.reason, "AUTOMATION_TOOL_GRANT_REQUIRED")
                transaction.set_rollback(True)

    def test_testplanit_does_not_publish_an_incomplete_report_set(self):
        self.configure_testplanit()
        occurrence = self.fire()
        self.assertIsNotNone(occurrence.run_id, occurrence.reason)
        wrong = self.upload(occurrence, "unrelated.html", b"<html><p>Not the dashboard</p></html>")
        self.finish(occurrence, files=[wrong])
        self.assertEqual(occurrence.reason, "AUTOMATION_NO_OUTPUT")
        self.assertFalse(AutomationReport.objects.filter(execution=occurrence).exists())

    def test_automation_rejects_codex_without_automation_profile(self):
        self.enable_acp(unattended=False)
        occurrence = self.fire()
        self.assertIsNone(occurrence.run_id)
        self.assertEqual(occurrence.reason, "RUNTIME_UNAVAILABLE")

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
        self.assertTrue(payload["chatgpt_read_only_v1"])
        self.finish(occurrence)

        self.enable_acp()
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
        self.assertEqual(command["automation_task_name"], occurrence.task.name)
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
        self.assertTrue(command["chatgpt_read_only_v1"])
        self.assertTrue(command["automation_deliverables_v1"])
        self.assertEqual(command["loaded_mcps"], [])
        self.assertEqual([plugin["connection_uuid"] for plugin in command["loaded_plugins"]], [str(connection.uuid)])
        self.assertTrue(all(tool["side_effect"] == "none" for tool in command["loaded_plugins"][0]["tools"]))
        self.assertNotIn("secret-value", str(command))
        report_skill = next(item for item in command["loaded_skills"] if item.get("skill_uuid") == str(skill.uuid))
        self.assertEqual(report_skill["environment"], {})
        self.assertNotIn("environment_variable_set_uuid", report_skill)
        for key in ("environment", "api", "transforms"):
            self.assertNotIn(key, report_skill["definition"])
        self.assertEqual(report_skill["definition"]["instructions"], "Summarize findings.")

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
        self.task.channels.add(AutomationTaskTests.channel_for(self.tenant, "Webhook"))
        self.task.notify_rule = AutomationTask.NotificationRule.FAILURE
        self.task.save(update_fields=["notify_rule"])
        execution = self.fire()
        partial = self.upload(execution, "partial.md", b"Partial report")
        self.finish(execution, status=Run.Status.FAILED, content="Partial result", files=[partial])
        self.assertFalse(AutomationReport.objects.exists())
        self.assertEqual(execution.deliveries.count(), 1)
        self.assertFalse(finalize_execution(execution.pk))
