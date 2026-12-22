"""Exercise versioned runtime admission, dispatch, and evaluation freezing."""

from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from rest_framework.test import APIRequestFactory

from accounts.models import Tenant, TenantMembership
from lens.evaluation.engine.batch import _select_node, create_evaluation_run, ensure_case_run
from lens.models import Assistant, EvaluationCase, EvaluationDataset, LensNode, Run, Session
from lens.runtime_capabilities import CAPABILITY_LABEL, SNAPSHOT_KEY, match_runtime, runtime_requirement
from lens.services import LensNodeDispatchError, create_execution_run, dispatch_run_to_lensnode
from lens.views.gateway import LensNodeAIGatewayView


def runtime_labels(revision, *, runtime_id="codex", profile="interactive"):
    """Build the runtime portion of a realistic LensNode hello."""

    return {
        CAPABILITY_LABEL: [{
            "id": runtime_id,
            "api_version": 1,
            "revision": revision,
            "supports": [{
                "task": "general_chat",
                "profile": profile,
                "features": ["subject_documents", "input_images"],
                "model_modes": ["platform_managed"],
            }],
        }],
    }


class RuntimeCapabilityTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="Runtime tenant", slug="runtime-tenant")
        self.user = get_user_model().objects.create_user(username="runtime-user")
        TenantMembership.objects.create(tenant=self.tenant, user=self.user, role="tenant_admin")
        self.assistant = Assistant.objects.create(
            tenant=self.tenant, name="Runtime", slug="runtime", capability=Assistant.Capability.GENERAL_CHAT,
            use_acp=True, agent_model_ref=uuid4(),
        )
        self.session = Session.objects.create(tenant=self.tenant, assistant=self.assistant, user=self.user)

    def node(self, name, labels):
        """Create a shared online node with the required task."""

        return LensNode.objects.create(
            name=name, status=LensNode.Status.ONLINE, enrollment_status="approved",
            tasks=[{"name": "general_chat"}], labels=labels,
        )

    def create_run(self, **kwargs):
        """Submit an ordinary Run without kicking Celery."""

        return create_execution_run(self.session, "Summarize the source.", enqueue=False, **kwargs)

    @patch("lens.services.async_to_sync")
    @patch("lens.services.get_channel_layer")
    def test_legacy_runs_still_dispatch_after_enabling_matching(self, channel, async_to_sync):
        legacy = self.node("Legacy", {"acp_general_chat_v1": True})
        run = self.create_run()
        self.assertEqual(run.lensnode, legacy)
        self.assertNotIn(SNAPSHOT_KEY, run.execution.runtime_snapshot)
        call_command("configure_agent_runtimes", "enable")
        with self.assertRaisesMessage(LensNodeDispatchError, "RUNTIME_UNAVAILABLE"):
            self.create_run()
        dispatch_run_to_lensnode(run, "Summarize")
        frame = async_to_sync.return_value.call_args.args[1]["payload"]
        self.assertEqual(frame["use_acp"], True)
        self.assertNotIn("runtime_id", frame)

    @patch("lens.services.async_to_sync")
    @patch("lens.services.get_channel_layer")
    def test_dispatch_uses_frozen_runtime_and_model_and_rejects_an_upgraded_node(self, channel, async_to_sync):
        self.node("Legacy", {"acp_general_chat_v1": True})
        self.node("Wrong profile", runtime_labels("release-r1", profile="evaluation"))
        node = self.node("Matching", runtime_labels("release-r1"))
        call_command("configure_agent_runtimes", "enable")
        run = self.create_run()
        self.assertEqual(run.lensnode, node)
        expected = runtime_requirement("general_chat", use_acp=True, profile="interactive")
        expected["revision"] = "release-r1"
        self.assertEqual(run.execution.runtime_snapshot[SNAPSHOT_KEY], expected)
        old_model = str(self.assistant.agent_model_ref)
        Assistant.objects.filter(pk=self.assistant.pk).update(agent_model_ref=uuid4(), use_acp=False)

        dispatch_run_to_lensnode(run, "Summarize")
        frame = async_to_sync.return_value.call_args.args[1]["payload"]
        self.assertEqual(frame["runtime_id"], "codex")
        self.assertEqual(frame[SNAPSHOT_KEY], expected)
        self.assertEqual(frame["agent_model_ref"], old_model)

        retry = self.create_run(retry_of_run=run)
        self.assertEqual(retry.execution.runtime_snapshot[SNAPSHOT_KEY], expected)
        self.assertEqual(retry.execution.runtime_snapshot["model_refs"]["agent"], old_model)
        LensNode.objects.filter(pk=node.pk).update(labels=runtime_labels("release-r2"))
        async_to_sync.reset_mock()
        with self.assertRaisesMessage(LensNodeDispatchError, "RUNTIME_UNAVAILABLE"):
            dispatch_run_to_lensnode(run, "Summarize")
        async_to_sync.assert_not_called()
        with self.assertRaisesMessage(LensNodeDispatchError, "RUNTIME_UNAVAILABLE"):
            self.create_run(retry_of_run=run)

    def test_node_features_cannot_be_combined_across_profiles(self):
        labels = runtime_labels("release-r1")
        support = labels[CAPABILITY_LABEL][0]["supports"]
        support[0]["features"] = ["subject_documents"]
        support.append({**support[0], "profile": "evaluation", "features": ["input_images"]})
        requirement = runtime_requirement(
            "general_chat", use_acp=True, profile="interactive", features=["input_images"],
        )
        self.assertIsNone(match_runtime(self.node("Split capabilities", labels), requirement))

    def test_gateway_refuses_a_new_tenant_default_outside_the_frozen_snapshot(self):
        node = self.node("Versioned node", runtime_labels("release-r1"))
        call_command("configure_agent_runtimes", "enable")
        run = self.create_run()
        new_default = uuid4()
        request = APIRequestFactory().post(
            "/lensnode/ai-gateway/",
            {"run_uuid": str(run.uuid), "model_ref": str(new_default), "messages": []},
            format="json",
        )
        with (
            patch.object(LensNodeAIGatewayView, "_authenticate_lensnode", return_value=node),
            patch("lens.model_scope.default_model_ref", return_value=new_default) as resolve_default,
        ):
            response = LensNodeAIGatewayView.as_view()(request)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data["detail"], "Model is not bound to this Run.")
        resolve_default.assert_not_called()

    def test_bound_node_cannot_be_replaced_by_another_compatible_node(self):
        bound = self.node("Wrong bound node", runtime_labels("release-r1", profile="evaluation"))
        self.node("Compatible unbound node", runtime_labels("release-r1"))
        Assistant.objects.filter(pk=self.assistant.pk).update(lensnode=bound)
        call_command("configure_agent_runtimes", "enable")
        with self.assertRaisesMessage(LensNodeDispatchError, "RUNTIME_UNAVAILABLE"):
            self.create_run()

    def test_evaluation_waits_for_the_original_revision_after_first_case(self):
        dataset = EvaluationDataset.objects.create(assistant=self.assistant, name="Runtime evaluation")
        first = EvaluationCase.objects.create(dataset=dataset, input="First")
        second = EvaluationCase.objects.create(dataset=dataset, input="Second")
        node = self.node("Eval first revision", runtime_labels("release-r1", profile="evaluation"))
        call_command("configure_agent_runtimes", "enable")
        batch = create_evaluation_run(dataset=dataset, requested_by=self.user)
        self.assertNotIn("revision", batch.config_snapshot[SNAPSHOT_KEY])
        initial = ensure_case_run(batch, first, node)
        self.assertEqual(initial.execution.runtime_snapshot[SNAPSHOT_KEY]["revision"], "release-r1")

        Assistant.objects.filter(pk=self.assistant.pk).update(use_acp=False)
        LensNode.objects.filter(pk=node.pk).update(labels=runtime_labels("release-r2", profile="evaluation"))
        self.assertIsNone(_select_node(batch)[0])
        same_revision = self.node("Replica", runtime_labels("release-r1", profile="evaluation"))
        selected, _ = _select_node(batch)
        self.assertEqual(selected, same_revision)
        repeated = ensure_case_run(batch, second, selected)
        self.assertEqual(
            repeated.execution.runtime_snapshot[SNAPSHOT_KEY], initial.execution.runtime_snapshot[SNAPSHOT_KEY]
        )

    def test_rollback_requires_draining_frozen_runs_after_pause(self):
        Assistant.objects.filter(pk=self.assistant.pk).update(use_acp=False)
        self.node("Versioned Deep Agents", runtime_labels("release-r1", runtime_id="deep-agents"))
        call_command("configure_agent_runtimes", "enable")
        run = self.create_run()
        with self.assertRaisesMessage(CommandError, "Pause versioned agent runtime matching"):
            call_command("configure_acp", "prepare-rollback")
        call_command("configure_agent_runtimes", "pause")
        with self.assertRaisesMessage(CommandError, "Wait for versioned agent Runs"):
            call_command("configure_acp", "prepare-rollback")
        Run.objects.filter(pk=run.pk).update(status=Run.Status.DONE)
        call_command("configure_acp", "prepare-rollback")
