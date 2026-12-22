"""Evaluation cases keep the runtime selected when their batch was created."""

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from accounts.models import Tenant, TenantMembership
from lens.evaluation.engine.batch import _select_node, create_evaluation_run, ensure_case_run, retry_failed_cases
from lens.models import Assistant, EvaluationCase, EvaluationDataset, EvaluationRun, GlobalSetting, LensNode, Run
from lens.runtime_capabilities import CAPABILITY_LABEL, SNAPSHOT_KEY
from lens.runtime_catalog import CODEX_CONNECTION, DEFAULT_CONNECTION
from lens.tests.test_runtime_capabilities import runtime_labels
from lens.services import LensNodeDispatchError


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class EvaluationACPTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="ACP Evaluation", slug="eval-acp")
        self.user = get_user_model().objects.create_user(username="eval-acp")
        TenantMembership.objects.create(tenant=self.tenant, user=self.user, role="tenant_admin")
        self.node = LensNode.objects.create(
            name="ACP node", status="online", enrollment_status="approved", tasks=[{"name": "code_analysis"}], labels={
                CAPABILITY_LABEL: [
                    runtime_labels("release-r1", profile="evaluation", task="code_analysis")[CAPABILITY_LABEL][0],
                    runtime_labels("release-r1", profile="evaluation", task="code_analysis", runtime_id="deep-agents")[CAPABILITY_LABEL][0],
                ],
            },
        )
        self.assistant = Assistant.objects.create(
            tenant=self.tenant, name="ACP", slug="eval-acp", lensnode=self.node,
            capability=Assistant.Capability.CODE_ANALYSIS, runtime_connection_id=CODEX_CONNECTION,
        )
        self.dataset = EvaluationDataset.objects.create(assistant=self.assistant, name="ACP")
        self.case = EvaluationCase.objects.create(dataset=self.dataset, input="Read the fixture and answer.")

    def test_case_run_uses_acp_on_the_compatible_node(self):
        batch = create_evaluation_run(dataset=self.dataset, requested_by=self.user)
        node, _ = _select_node(batch)
        run = ensure_case_run(batch, self.case, node)
        self.assertEqual(run.source, Run.Source.EVALUATION)
        self.assertEqual(run.lensnode, self.node)
        self.assertEqual(run.execution.runtime_snapshot[SNAPSHOT_KEY]["runtime_id"], "codex")

    def test_dedicated_pool_excludes_nodes_without_acp(self):
        GlobalSetting.objects.create(key="evaluation.execution_pool", value="evaluation")
        legacy = LensNode.objects.create(
            name="Legacy", pool="evaluation", status="online", enrollment_status="approved"
        )
        batch = create_evaluation_run(dataset=self.dataset, requested_by=self.user)
        self.assertIsNone(_select_node(batch)[0])
        with self.assertRaisesMessage(LensNodeDispatchError, "RUNTIME_UNAVAILABLE"):
            ensure_case_run(batch, self.case, legacy)
        self.node.pool = "evaluation"
        self.node.save(update_fields=["pool"])
        self.assertEqual(_select_node(batch)[0], self.node)

    def test_batch_keeps_frozen_runtime_when_assistant_is_edited(self):
        acp_batch = create_evaluation_run(dataset=self.dataset, requested_by=self.user)
        Assistant.objects.filter(pk=self.assistant.pk).update(runtime_connection_id=DEFAULT_CONNECTION)
        acp_batch.refresh_from_db()
        self.assertEqual(_select_node(acp_batch)[0], self.node)
        acp_run = ensure_case_run(acp_batch, self.case, self.node)
        self.assertEqual(acp_run.execution.runtime_snapshot[SNAPSHOT_KEY]["runtime_id"], "codex")
        standard_batch = create_evaluation_run(dataset=self.dataset, requested_by=self.user)
        Assistant.objects.filter(pk=self.assistant.pk).update(runtime_connection_id=CODEX_CONNECTION)
        run = ensure_case_run(standard_batch, self.case, self.node)
        self.assertEqual(run.execution.runtime_snapshot[SNAPSHOT_KEY]["runtime_id"], "deep-agents")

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
        connection.version += 1
        connection.save(update_fields=["lensnode", "version"])
        self.assertEqual(_select_node(batch)[0], self.node)
        with self.assertRaisesMessage(LensNodeDispatchError, "RUNTIME_CONNECTION_UNAVAILABLE"):
            ensure_case_run(batch, self.case, other)
        run = ensure_case_run(batch, self.case, self.node)
        snapshot = run.execution.runtime_snapshot[SNAPSHOT_KEY]
        self.assertEqual(snapshot["connection_version"], 1)
        self.assertEqual(snapshot["target_node_uuid"], str(self.node.uuid))
        connection.enabled = False
        connection.save(update_fields=["enabled"])
        with self.assertRaisesMessage(ValueError, "RUNTIME_CONNECTION_UNAVAILABLE"):
            create_evaluation_run(dataset=self.dataset, requested_by=self.user)
        EvaluationRun.objects.filter(pk=batch.pk).update(status=EvaluationRun.Status.COMPLETED)
        with self.assertRaisesMessage(ValueError, "RUNTIME_CONNECTION_UNAVAILABLE"):
            retry_failed_cases(batch.uuid)
