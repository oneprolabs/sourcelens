"""Evaluation cases keep the runtime selected when their batch was created."""

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from accounts.models import Tenant, TenantMembership
from lens.evaluation.engine.batch import _select_node, create_evaluation_run, ensure_case_run, retry_failed_cases
from lens.models import Assistant, EvaluationCase, EvaluationDataset, EvaluationRun, GlobalSetting, LensNode, Run
from lens.runtime_connections import CONNECTION_SNAPSHOT_KEY
from lens.services import LensNodeDispatchError


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class EvaluationACPTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="ACP Evaluation", slug="eval-acp")
        self.user = get_user_model().objects.create_user(username="eval-acp")
        TenantMembership.objects.create(tenant=self.tenant, user=self.user, role="tenant_admin")
        self.node = LensNode.objects.create(
            name="ACP node", status="online", enrollment_status="approved", labels={"acp_code_qa_v1": True}
        )
        self.assistant = Assistant.objects.create(
            tenant=self.tenant, name="ACP", slug="eval-acp", lensnode=self.node,
            capability=Assistant.Capability.CODE_ANALYSIS, use_acp=True,
        )
        self.dataset = EvaluationDataset.objects.create(assistant=self.assistant, name="ACP")
        self.case = EvaluationCase.objects.create(dataset=self.dataset, input="Read the fixture and answer.")

    def test_case_run_uses_acp_on_the_compatible_node(self):
        batch = create_evaluation_run(dataset=self.dataset, requested_by=self.user)
        node, _ = _select_node(batch)
        run = ensure_case_run(batch, self.case, node)
        self.assertEqual(run.source, Run.Source.EVALUATION)
        self.assertEqual(run.lensnode, self.node)
        self.assertTrue(run.execution.runtime_snapshot.get("use_acp"))

    def test_dedicated_pool_excludes_nodes_without_acp(self):
        GlobalSetting.objects.create(key="evaluation.execution_pool", value="evaluation")
        legacy = LensNode.objects.create(
            name="Legacy", pool="evaluation", status="online", enrollment_status="approved"
        )
        batch = create_evaluation_run(dataset=self.dataset, requested_by=self.user)
        self.assertIsNone(_select_node(batch)[0])
        with self.assertRaisesMessage(LensNodeDispatchError, "ACP_RUNTIME_UNAVAILABLE"):
            ensure_case_run(batch, self.case, legacy)
        self.node.pool = "evaluation"
        self.node.save(update_fields=["pool"])
        self.assertEqual(_select_node(batch)[0], self.node)

    def test_general_chat_evaluation_uses_any_acp_node(self):
        GlobalSetting.objects.create(key="evaluation.execution_pool", value="evaluation")
        self.assistant.capability = Assistant.Capability.GENERAL_CHAT
        self.assistant.save(update_fields=["capability"])
        self.node.pool = "evaluation"
        self.node.save(update_fields=["pool"])

        batch = create_evaluation_run(dataset=self.dataset, requested_by=self.user)
        self.assertEqual(_select_node(batch)[0], self.node)

    def test_batch_keeps_frozen_runtime_when_assistant_is_edited(self):
        acp_batch = create_evaluation_run(dataset=self.dataset, requested_by=self.user)
        Assistant.objects.filter(pk=self.assistant.pk).update(use_acp=False)
        acp_batch.refresh_from_db()
        self.assertEqual(_select_node(acp_batch)[0], self.node)
        acp_run = ensure_case_run(acp_batch, self.case, self.node)
        self.assertTrue(acp_run.execution.runtime_snapshot.get("use_acp"))
        standard_batch = create_evaluation_run(dataset=self.dataset, requested_by=self.user)
        Assistant.objects.filter(pk=self.assistant.pk).update(use_acp=True)
        run = ensure_case_run(standard_batch, self.case, self.node)
        self.assertFalse(run.execution.runtime_snapshot.get("use_acp", False))

    def test_managed_connection_freezes_batch_target_and_disable_blocks_new_admission(self):
        self.node.tasks = [{"name": "code_analysis"}]
        self.node.save(update_fields=["tasks"])
        connection = self.tenant.runtime_connections.create(name="ACP cases", runtime_id="codex", lensnode=self.node)
        self.assistant.runtime_connection = connection
        self.assistant.lensnode = None
        self.assistant.save(update_fields=["runtime_connection", "lensnode"])
        other = LensNode.objects.create(
            name="Other", status="online", enrollment_status="approved", labels=self.node.labels,
            tasks=self.node.tasks,
        )
        batch = create_evaluation_run(dataset=self.dataset, requested_by=self.user)
        connection.lensnode = other
        connection.enabled = False
        connection.version += 1
        connection.save(update_fields=["lensnode", "enabled", "version"])
        self.assertEqual(_select_node(batch)[0], self.node)
        with self.assertRaisesMessage(LensNodeDispatchError, "RUNTIME_CONNECTION_UNAVAILABLE"):
            ensure_case_run(batch, self.case, other)
        run = ensure_case_run(batch, self.case, self.node)
        snapshot = run.execution.runtime_snapshot[CONNECTION_SNAPSHOT_KEY]
        self.assertEqual(snapshot["config_version"], 1)
        self.assertEqual(snapshot["lensnode_uuid"], str(self.node.uuid))
        with self.assertRaisesMessage(ValueError, "RUNTIME_CONNECTION_UNAVAILABLE"):
            create_evaluation_run(dataset=self.dataset, requested_by=self.user)
        EvaluationRun.objects.filter(pk=batch.pk).update(status=EvaluationRun.Status.COMPLETED)
        with self.assertRaisesMessage(ValueError, "RUNTIME_CONNECTION_UNAVAILABLE"):
            retry_failed_cases(batch.uuid)

    def test_rollback_refuses_a_paused_acp_batch_without_live_case_runs(self):
        batch = create_evaluation_run(dataset=self.dataset, requested_by=self.user)
        EvaluationRun.objects.filter(pk=batch.pk).update(status=EvaluationRun.Status.PAUSED)
        Assistant.objects.filter(pk=self.assistant.pk).update(use_acp=False)
        with self.assertRaisesMessage(CommandError, "Cancel unfinished ACP evaluation batches"):
            call_command("configure_acp", "prepare-rollback")
        EvaluationRun.objects.filter(pk=batch.pk).update(status=EvaluationRun.Status.CANCELLED)
        call_command("configure_acp", "prepare-rollback")
