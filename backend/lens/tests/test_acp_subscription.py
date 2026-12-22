"""Exercise personal ACP source switching and its authorization fences."""

from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient, APIRequestFactory

from accounts.models import Tenant, TenantMembership
from lens.models import Assistant, EvaluationDataset, LensNode, Run, RunDispatchAttempt, Session
from lens.runtime_capabilities import CAPABILITY_LABEL, SNAPSHOT_KEY
from lens.runtime_connections import CONNECTION_SNAPSHOT_KEY, LOCAL_CODEX, PERSONAL_CODEX, SUBSCRIPTION_LABEL
from lens.services import (
    LensNodeDispatchError,
    build_run_history,
    claim_run_dispatch_delivery,
    create_execution_run,
    dispatch_run_to_lensnode,
)
from lens.tests.test_runtime_capabilities import runtime_labels
from lens.views.gateway import LensNodeAIGatewayView


class ACPSubscriptionTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="Personal Runtime", slug="personal-runtime")
        self.owner, self.other = [
            get_user_model().objects.create_user(username=name) for name in ("personal-owner", "other-admin")
        ]
        for user in (self.owner, self.other):
            TenantMembership.objects.create(tenant=self.tenant, user=user, role=TenantMembership.Role.TENANT_ADMIN)
        self.assistant = Assistant.objects.create(
            tenant=self.tenant, owner_user=self.owner, name="Personal", slug="personal",
            visibility=Assistant.Visibility.PRIVATE, use_acp=True, agent_model_ref=uuid4(),
        )
        self.session = Session.objects.create(tenant=self.tenant, assistant=self.assistant, user=self.owner)
        self.platform = LensNode.objects.create(
            name="Platform", status=LensNode.Status.ONLINE, enrollment_status=LensNode.EnrollmentStatus.APPROVED,
            tasks=[{"name": "general_chat"}], labels={"acp_general_chat_v1": True, **runtime_labels("release-r1")},
        )
        personal_reports = runtime_labels("release-r1")
        personal_reports["agent_runtimes_v1"][0]["supports"][0].update(
            features=[], model_modes=["instance_managed"],
        )
        self.personal = LensNode.objects.create(
            name="Personal", status=LensNode.Status.ONLINE, owner_tenant=self.tenant,
            enrollment_status=LensNode.EnrollmentStatus.PRIVATE_APPROVED, auth_token_hash="v2$test",
            tasks=[{"name": "general_chat"}],
        )
        call_command("configure_acp_subscription", str(self.personal.uuid), user=self.owner.pk, verbosity=0)
        self.personal.refresh_from_db()
        self.authorization = self.personal.acp_subscription_authorization
        self.personal.labels = {
            **personal_reports, "tenant_storage_v1": True,
            SUBSCRIPTION_LABEL: {"authorization_id": str(self.authorization), "status": "authorized"},
        }
        self.personal.save(update_fields=["labels"])
        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def switch(self, mode):
        self.assistant.refresh_from_db()
        return self.client.patch(
            f"/api/lens/assistants/{self.assistant.uuid}/runtime/",
            {"updated_at": self.assistant.updated_at.isoformat(), "runtime_model_mode": mode}, format="json",
        )

    def run_question(self, **kwargs):
        return create_execution_run(self.session, "Hello", enqueue=False, **kwargs)

    def test_switching_preserves_platform_model_and_retries_keep_original_source(self):
        workspace = "/api/lens/assistants/?view=workspace"
        self.assertTrue(self.client.get(workspace).data["results"][0]["supports_deep_thinking"])
        platform = self.run_question()
        self.assertEqual(platform.lensnode, self.platform)
        self.assertEqual(platform.execution.runtime_snapshot[CONNECTION_SNAPSHOT_KEY], LOCAL_CODEX)
        self.assertNotIn(SNAPSHOT_KEY, platform.execution.runtime_snapshot)
        response = self.switch("instance_managed")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(self.client.get(workspace).data["results"][0]["supports_deep_thinking"])
        personal = self.run_question()
        self.assertEqual(personal.lensnode, self.personal)
        snapshot = personal.execution.runtime_snapshot
        self.assertEqual(snapshot[CONNECTION_SNAPSHOT_KEY], PERSONAL_CODEX)
        self.assertEqual(snapshot[SNAPSHOT_KEY]["revision"], "release-r1")
        self.assertEqual(snapshot["model_refs"], {})
        self.assertEqual(snapshot[SUBSCRIPTION_LABEL], {
            "node_uuid": str(self.personal.uuid), "authorization_id": str(self.authorization),
        })
        self.assertEqual(self.run_question(retry_of_run=platform).lensnode, self.platform)
        response = self.switch("platform_managed")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(self.client.get(workspace).data["results"][0]["supports_deep_thinking"])
        self.assertEqual(self.run_question(retry_of_run=personal).lensnode, self.personal)
        after_switch = self.run_question()
        self.assertEqual(after_switch.lensnode, self.platform)
        self.assertEqual(
            after_switch.execution.runtime_snapshot["model_refs"]["agent"], str(self.assistant.agent_model_ref),
        )

    def test_subscription_requires_a_matching_node_and_respects_acp_pause(self):
        catalog = "/api/lens/assistants/runtime-connections/"
        labels = self.personal.labels
        LensNode.objects.filter(pk=self.personal.pk).update(labels={
            key: value for key, value in labels.items() if key != CAPABILITY_LABEL
        })
        self.assertEqual(self.client.get(catalog).data[0]["subscription_status"], "not_ready")
        self.assertEqual(self.switch("instance_managed").status_code, 400)
        LensNode.objects.filter(pk=self.personal.pk).update(labels=labels)
        self.assertEqual(self.switch("instance_managed").status_code, 200)

        call_command("configure_acp", "pause", verbosity=0)
        self.assertEqual([item["ref"] for item in self.client.get(catalog).data], ["deep-agents-local"])
        with self.assertRaisesMessage(LensNodeDispatchError, "ACP_SUBSCRIPTION_UNAVAILABLE"):
            self.run_question()
        self.assertEqual(self.switch("platform_managed").status_code, 200)
        self.assertEqual(self.run_question().lensnode, self.platform)

    def test_managed_subscription_policy_does_not_grant_access_to_the_platform_target(self):
        connection = self.tenant.runtime_connections.create(
            name="Tenant Codex", runtime_id="codex", lensnode=self.platform,
        )
        self.assistant.runtime_connection = connection
        self.assistant.save(update_fields=["runtime_connection"])
        self.assertEqual(self.switch("instance_managed").status_code, 400)
        connection.allow_subscription = True
        connection.save(update_fields=["allow_subscription"])
        self.assertEqual(self.switch("instance_managed").status_code, 200)
        run = self.run_question()
        self.assertEqual(run.lensnode, self.personal)
        snapshot = run.execution.runtime_snapshot[CONNECTION_SNAPSHOT_KEY]
        self.assertEqual(snapshot["ref"], str(connection.uuid))
        self.assertIsNone(snapshot["lensnode_uuid"])
        connection.allow_subscription = False
        connection.save(update_fields=["allow_subscription"])
        with self.assertRaisesMessage(LensNodeDispatchError, "RUNTIME_CONNECTION_UNAVAILABLE"):
            self.run_question(retry_of_run=run)
        self.assertEqual(self.switch("platform_managed").status_code, 200)
        self.assertEqual(self.run_question().lensnode, self.platform)

    def test_authorization_is_owner_scoped_and_shared_work_is_rejected(self):
        catalog = "/api/lens/assistants/runtime-connections/"
        self.assertEqual(self.client.get(catalog).data[0]["subscription_status"], "authorized")
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(catalog).data[0]["subscription_status"], "not_configured")
        self.assertEqual(self.switch("instance_managed").status_code, 400)
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.switch("instance_managed").status_code, 200)
        from lens.evaluation.engine.batch import create_evaluation_run

        dataset = EvaluationDataset.objects.create(assistant=self.assistant, name="Private subscription")
        with self.assertRaisesMessage(ValueError, "ACP_SUBSCRIPTION_SCOPE"):
            create_evaluation_run(dataset=dataset, requested_by=self.owner)
        with self.assertRaisesMessage(LensNodeDispatchError, "ACP_SUBSCRIPTION_SCOPE"):
            self.run_question(run_source=Run.Source.AUTOMATION)
        self.assertFalse(Run.objects.exists())

    def test_creates_private_subscription_assistant_without_platform_models_or_tools(self):
        response = self.client.post(
            "/api/lens/assistants/",
            {
                "name": "Text only", "slug": "text-only", "visibility": "private",
                "runtime_connection_ref": "codex-local", "runtime_model_mode": "instance_managed",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertIsNone(response.data["agent_model_ref"])
        self.assertFalse(response.data["supports_document_attachments"])
        self.assertFalse(response.data["can_process_images"])

    def test_follow_up_context_does_not_cross_model_sources(self):
        platform = self.run_question()
        platform.output_message.content = "Platform answer"
        platform.output_message.save(update_fields=["content"])
        Run.objects.filter(pk=platform.pk).update(status=Run.Status.DONE)
        self.assertEqual(self.switch("instance_managed").status_code, 200)
        personal = self.run_question()
        self.assertEqual(build_run_history(personal), [])
        personal.output_message.content = "Personal answer"
        personal.output_message.save(update_fields=["content"])
        Run.objects.filter(pk=personal.pk).update(status=Run.Status.DONE)
        self.assertEqual(self.switch("platform_managed").status_code, 200)
        history = build_run_history(self.run_question())
        self.assertIn({"role": "assistant", "content": "Platform answer"}, history)
        self.assertNotIn({"role": "assistant", "content": "Personal answer"}, history)

    def test_socket_redelivery_rechecks_authorization_after_first_claim(self):
        self.assertEqual(self.switch("instance_managed").status_code, 200)
        run = self.run_question()
        run.admission_id = uuid4()
        run.status = Run.Status.RUNNING
        run.save(update_fields=["admission_id", "status"])
        dispatch_id = uuid4()
        run.execution.dispatch_id = dispatch_id
        run.execution.save(update_fields=["dispatch_id"])
        RunDispatchAttempt.objects.create(
            run=run, lensnode=self.personal, dispatch_id=dispatch_id, protected_admission_id=run.admission_id,
        )
        self.personal.connection_id = "personal-socket"
        self.personal.save(update_fields=["connection_id"])
        args = (run.uuid, dispatch_id, self.personal.uuid, self.personal.connection_id, self.personal.auth_token_hash)
        self.assertTrue(claim_run_dispatch_delivery(*args, expected_admission_id=run.admission_id))
        call_command("configure_acp_subscription", str(self.personal.uuid), revoke=True, verbosity=0)
        self.assertFalse(claim_run_dispatch_delivery(*args, expected_admission_id=run.admission_id))

    @patch("lens.services._publish_lensnode_message")
    def test_protected_dispatch_carries_no_platform_model_and_revocation_blocks_retry(self, publish):
        self.assistant.settings = {"execution_budget": {"max_tokens": 512, "max_agent_turns": 3}}
        self.assistant.save(update_fields=["settings"])
        self.assertEqual(self.switch("instance_managed").status_code, 200)
        run = self.run_question(deep_thinking=True)
        self.assertNotIn("reasoning_effort_requested", run.execution.runtime_snapshot)
        run.admission_id = uuid4()
        run.execution.dispatch_id = uuid4()
        run.execution.save(update_fields=["dispatch_id"])
        start = dict(dispatch_id=run.execution.dispatch_id, _replay_protected_start=True)
        dispatch_run_to_lensnode(run, "Hello", **start)
        frame = publish.call_args.args[2]["payload"]
        self.assertEqual(frame["type"], "run_start_v2")
        self.assertEqual(frame["agent_model_ref"], "")
        self.assertNotIn("deep_thinking", frame)
        self.assertEqual(frame["max_agent_turns"], 0)
        self.assertEqual(frame["token_budget"]["max_tokens"], 0)
        self.assertEqual(frame["decision_model"], {})
        self.assertEqual(frame["loaded_mcps"], [])
        self.assertEqual(frame["datasource_snapshots"], [])
        self.assertEqual(frame[SUBSCRIPTION_LABEL]["authorization_id"], str(self.authorization))
        self.assertEqual(frame["agent_runtime"]["model_mode"], "instance_managed")
        request = APIRequestFactory().post(
            "/lensnode/ai-gateway/",
            {"run_uuid": str(run.uuid), "model_ref": str(self.assistant.agent_model_ref), "messages": []},
            format="json",
        )
        with patch.object(LensNodeAIGatewayView, "_authenticate_lensnode", return_value=self.personal):
            self.assertEqual(LensNodeAIGatewayView.as_view()(request).status_code, 403)
        call_command("configure_acp_subscription", str(self.personal.uuid), revoke=True, verbosity=0)
        publish.reset_mock()
        with self.assertRaisesMessage(LensNodeDispatchError, "ACP_SUBSCRIPTION_UNAVAILABLE"):
            dispatch_run_to_lensnode(run, "Hello", **start)
        with self.assertRaisesMessage(LensNodeDispatchError, "ACP_SUBSCRIPTION_UNAVAILABLE"):
            self.run_question(retry_of_run=run)
        publish.assert_not_called()
        call_command("configure_acp_subscription", str(self.personal.uuid), user=self.owner.pk, verbosity=0)
        self.personal.refresh_from_db()
        new_authorization = self.personal.acp_subscription_authorization
        self.personal.labels[SUBSCRIPTION_LABEL]["authorization_id"] = str(new_authorization)
        self.personal.save(update_fields=["labels"])
        self.assertEqual(self.run_question().lensnode, self.personal)
        with self.assertRaisesMessage(LensNodeDispatchError, "ACP_SUBSCRIPTION_UNAVAILABLE"):
            self.run_question(retry_of_run=run)
