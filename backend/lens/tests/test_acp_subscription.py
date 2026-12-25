"""Exercise tenant ACP subscription source switching and authorization fences."""

from unittest.mock import patch
from uuid import uuid4

from agentcore_metering.adapters.django.models import LLMConfig
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient, APIRequestFactory

from accounts.models import Tenant, TenantMembership
from lens.models import (
    Assistant,
    LensNode,
    LLMConfigScope,
    Run,
    RunDispatchAttempt,
    RuntimeConnection,
    Session,
)
from lens.runtime_capabilities import CAPABILITY_LABEL, SNAPSHOT_KEY
from lens.runtime_catalog import CODEX_CONNECTION
from lens.runtime_connections import SUBSCRIPTION_LABEL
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
            visibility=Assistant.Visibility.PRIVATE, runtime_connection_id=CODEX_CONNECTION, agent_model_ref=uuid4(),
        )
        self.session = Session.objects.create(tenant=self.tenant, assistant=self.assistant, user=self.owner)
        self.platform = LensNode.objects.create(
            name="Platform", status=LensNode.Status.ONLINE, enrollment_status=LensNode.EnrollmentStatus.APPROVED,
            tasks=[{"name": "general_chat"}], labels={"acp_general_chat_v1": True, **runtime_labels("release-r1")},
        )
        personal_reports = runtime_labels("release-r1")
        personal_reports[CAPABILITY_LABEL][0]["supports"][0].update(
            features=[], model_modes=["instance_managed"],
        )
        self.personal = LensNode.objects.create(
            name="Personal", status=LensNode.Status.ONLINE, owner_tenant=self.tenant,
            enrollment_status=LensNode.EnrollmentStatus.PRIVATE_APPROVED, auth_token_hash="v2$test",
            tasks=[{"name": "general_chat"}],
        )
        call_command("configure_acp_subscription", str(self.personal.uuid), verbosity=0)
        self.personal.refresh_from_db()
        self.authorization = self.personal.tenant_acp_subscription_authorization
        self.personal.labels = {
            **personal_reports, "tenant_storage_v1": True,
            SUBSCRIPTION_LABEL: {"authorization_id": str(self.authorization), "status": "authorized"},
        }
        self.personal.save(update_fields=["labels"])
        self.subscription_connection = RuntimeConnection.objects.create(
            tenant=self.tenant, name="Tenant Codex subscription", runtime_id="codex",
            model_source="instance_managed", lensnode=self.personal,
        )
        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def switch(self, mode, **changes):
        self.assistant.refresh_from_db()
        changes.setdefault(
            "runtime_connection_ref",
            str(self.subscription_connection.uuid) if mode == "instance_managed" else str(CODEX_CONNECTION),
        )
        return self.client.patch(
            f"/api/lens/assistants/{self.assistant.uuid}/runtime/",
            {"updated_at": self.assistant.updated_at.isoformat(), **changes}, format="json",
        )

    def run_question(self, **kwargs):
        return create_execution_run(self.session, "Hello", enqueue=False, **kwargs)

    def test_gateway_default_is_tenant_scoped_and_frozen_on_retry(self):
        models = {}
        for name in ("tenant-default", "connection-default", "assistant-override", "foreign"):
            model = LLMConfig.objects.create(
                scope=LLMConfig.Scope.GLOBAL, provider="openai", is_default=name == "tenant-default",
                config={"model": name, "api_key": "fixture-secret"},
            )
            LLMConfigScope.objects.create(config=model, tenant=self.tenant if name != "foreign" else None)
            models[name] = str(model.uuid)
        url = "/api/lens/admin/runtime-connections/"
        catalog = self.client.get(f"{url}models/")
        self.assertEqual({row["model"] for row in catalog.data}, set(models) - {"foreign"})
        self.assertEqual(
            [row["model"] for row in catalog.data],
            ["tenant-default", "connection-default", "assistant-override"],
        )
        self.assertEqual([row["is_default"] for row in catalog.data], [True, False, False])
        self.assertNotIn("fixture-secret", str(catalog.data))
        connection = self.client.post(url, {
            "name": "Gateway", "runtime_id": "codex", "default_model_ref": models["connection-default"],
        }, format="json")
        self.assertEqual(connection.status_code, 201, connection.data)
        ref = connection.data["uuid"]
        detail = f"{url}{ref}/"
        invalid = self.client.patch(detail, {"default_model_ref": models["foreign"]}, format="json")
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(self.switch("platform_managed", runtime_connection_ref=ref, agent_model_ref=None).status_code, 200)
        original = self.run_question()
        self.assertEqual(original.execution.runtime_snapshot["model_refs"]["agent"], models["connection-default"])
        self.assertEqual(self.switch("platform_managed", agent_model_ref=models["assistant-override"]).status_code, 200)
        self.assertEqual(self.run_question().execution.runtime_snapshot["model_refs"]["agent"], models["assistant-override"])
        self.assertEqual(self.client.patch(detail, {"default_model_ref": None}, format="json").status_code, 200)
        self.assertEqual(self.switch("platform_managed", agent_model_ref=None).status_code, 200)
        self.assertEqual(self.run_question().execution.runtime_snapshot["model_refs"]["agent"], models["tenant-default"])
        retry = self.run_question(retry_of_run=original)
        self.assertEqual(retry.execution.runtime_snapshot["model_refs"]["agent"], models["connection-default"])

    def test_session_model_selection_overrides_connection_default_for_new_runs(self):
        models = {}
        for name in ("tenant-default", "connection-default", "conversation-choice"):
            model = LLMConfig.objects.create(
                scope=LLMConfig.Scope.GLOBAL,
                provider="openai",
                is_default=name == "tenant-default",
                config={"model": name, "api_key": "fixture-secret"},
            )
            LLMConfigScope.objects.create(config=model, tenant=self.tenant)
            models[name] = str(model.uuid)
        connection = RuntimeConnection.objects.create(
            tenant=self.tenant,
            name="Conversation model connection",
            runtime_id="codex",
            default_model_ref=models["connection-default"],
        )
        self.assistant.runtime_connection = connection
        self.assistant.agent_model_ref = None
        self.assistant.save(update_fields=["runtime_connection", "agent_model_ref"])
        selected = self.client.patch(
            f"/api/lens/sessions/{self.session.uuid}/",
            {"model_ref": models["conversation-choice"]},
            format="json",
        )
        self.assertEqual(selected.status_code, 200, selected.data)

        options = self.client.get(f"/api/lens/sessions/{self.session.uuid}/model-options/")
        self.assertEqual(options.status_code, 200, options.data)
        self.assertEqual(options.data["source"], "platform")
        self.assertEqual({item["id"] for item in options.data["options"]}, set(models.values()))
        self.assertEqual(options.data["selected"], models["conversation-choice"])

        run = self.run_question()
        snapshot = run.execution.runtime_snapshot
        self.assertEqual(snapshot["agent_runtime"]["platform_session_model_ref"], models["conversation-choice"])
        self.assertEqual(snapshot["model_refs"]["agent"], models["conversation-choice"])

    def test_tenant_subscription_catalog_is_shared_and_selection_survives_gateway_switch(self):
        self.personal.labels[SUBSCRIPTION_LABEL].update(
            models=[{"id": "default-model", "name": "Default"}, {"id": "other-model", "name": "Other"}],
            default_model_id="default-model",
        )
        self.personal.save(update_fields=["labels"])
        url = "/api/lens/assistants/runtime-connections/"
        choices = next(
            row["subscription_models"] for row in self.client.get(url).data
            if row["ref"] == str(self.subscription_connection.uuid)
        )
        self.assertEqual([model["id"] for model in choices], ["default-model", "other-model"])
        self.client.force_authenticate(self.other)
        choices = next(
            row["subscription_models"] for row in self.client.get(url).data
            if row["ref"] == str(self.subscription_connection.uuid)
        )
        self.assertEqual([model["id"] for model in choices], ["default-model", "other-model"])
        self.client.force_authenticate(self.owner)

        self.assertEqual(self.switch("instance_managed", subscription_model_id="not-listed").status_code, 400)
        self.assertEqual(self.switch("instance_managed").status_code, 200)
        initial = self.run_question()
        self.assertEqual(initial.execution.runtime_snapshot[SNAPSHOT_KEY]["subscription_model_id"], "default-model")
        self.assertEqual(self.switch("instance_managed", subscription_model_id="other-model").status_code, 200)
        personal = self.run_question()
        snap = personal.execution.runtime_snapshot
        self.assertEqual(snap[SNAPSHOT_KEY]["subscription_model_id"], "other-model")
        self.assertEqual(snap["model_refs"], {})
        self.assertEqual(self.switch("platform_managed").status_code, 200)
        gateway = self.run_question().execution.runtime_snapshot
        self.assertEqual(gateway["model_refs"]["agent"], str(self.assistant.agent_model_ref))
        self.assertNotIn("subscription_model_id", gateway[SNAPSHOT_KEY])
        self.assertEqual(self.switch("instance_managed").data["subscription_model_id"], "other-model")
        self.assertEqual(
            self.run_question(retry_of_run=initial).execution.runtime_snapshot[SNAPSHOT_KEY]["subscription_model_id"],
            "default-model",
        )
        self.personal.labels[SUBSCRIPTION_LABEL]["models"].pop()
        self.personal.save(update_fields=["labels"])
        with self.assertRaisesMessage(LensNodeDispatchError, "ACP_SUBSCRIPTION_MODEL_UNAVAILABLE"):
            self.run_question()

    def test_session_model_selection_uses_personal_catalog_for_subscription_runs(self):
        self.personal.labels[SUBSCRIPTION_LABEL].update(
            models=[{"id": "default-model", "name": "Default"}, {"id": "other-model", "name": "Other"}],
            default_model_id="default-model",
        )
        self.personal.save(update_fields=["labels"])
        self.assertEqual(self.switch("instance_managed").status_code, 200)

        options = self.client.get(f"/api/lens/sessions/{self.session.uuid}/model-options/")
        self.assertEqual(options.status_code, 200, options.data)
        self.assertEqual(options.data["source"], "subscription")
        self.assertIsNone(options.data["selected"])
        self.assertEqual({item["id"] for item in options.data["options"]}, {"default-model", "other-model"})

        selected = self.client.patch(
            f"/api/lens/sessions/{self.session.uuid}/",
            {"subscription_model_id": "other-model"},
            format="json",
        )
        self.assertEqual(selected.status_code, 200, selected.data)
        self.assertEqual(selected.data["subscription_model_id"], "other-model")
        run = self.run_question()
        self.assertEqual(run.execution.runtime_snapshot[SNAPSHOT_KEY]["subscription_model_id"], "other-model")

        invalid = self.client.patch(
            f"/api/lens/sessions/{self.session.uuid}/",
            {"model_ref": str(uuid4())},
            format="json",
        )
        self.assertEqual(invalid.status_code, 400)

        cleared = self.client.patch(
            f"/api/lens/sessions/{self.session.uuid}/",
            {"subscription_model_id": ""},
            format="json",
        )
        self.assertEqual(cleared.status_code, 200, cleared.data)
        fallback = self.run_question()
        self.assertEqual(fallback.execution.runtime_snapshot[SNAPSHOT_KEY]["subscription_model_id"], "default-model")

    def test_connection_source_switch_clears_incompatible_model_reference(self):
        self.personal.labels[SUBSCRIPTION_LABEL].update(
            models=[{"id": "default-model", "name": "Default"}],
            default_model_id="default-model",
        )
        self.personal.save(update_fields=["labels"])
        self.subscription_connection.subscription_model_id = "default-model"
        self.subscription_connection.save(update_fields=["subscription_model_id"])
        self.assertEqual(self.switch("instance_managed").status_code, 200)
        old_run = self.run_question()
        response = self.client.patch(
            f"/api/lens/admin/runtime-connections/{self.subscription_connection.uuid}/",
            {"model_source": "platform_managed", "lensnode_uuid": str(self.platform.uuid)},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.subscription_connection.refresh_from_db()
        self.assertEqual(self.subscription_connection.model_source, "platform_managed")
        self.assertEqual(self.subscription_connection.subscription_model_id, "")
        self.assertEqual(self.subscription_connection.lensnode_id, self.platform.pk)
        assistant = self.client.get(f"/api/lens/assistants/{self.assistant.uuid}/")
        self.assertEqual(assistant.data["runtime_model_mode"], "platform_managed")
        self.assertEqual(self.run_question().lensnode, self.platform)
        with self.assertRaisesMessage(LensNodeDispatchError, "RUNTIME_CONNECTION_UNAVAILABLE"):
            self.run_question(retry_of_run=old_run)

    def test_switching_preserves_platform_model_and_retries_keep_original_source(self):
        workspace = "/api/lens/assistants/?view=workspace"
        self.assertTrue(self.client.get(workspace).data["results"][0]["supports_deep_thinking"])
        platform = self.run_question()
        self.assertEqual(platform.lensnode, self.platform)
        self.assertEqual(platform.execution.runtime_snapshot[SNAPSHOT_KEY]["connection_ref"], str(CODEX_CONNECTION))
        response = self.switch("instance_managed")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(self.client.get(workspace).data["results"][0]["supports_deep_thinking"])
        personal = self.run_question()
        self.assertEqual(personal.lensnode, self.personal)
        snapshot = personal.execution.runtime_snapshot
        self.assertEqual(snapshot[SNAPSHOT_KEY]["connection_ref"], str(self.subscription_connection.uuid))
        self.assertEqual(snapshot[SNAPSHOT_KEY]["revision"], "release-r1")
        self.assertEqual(snapshot["model_refs"], {})
        self.assertEqual(snapshot[SNAPSHOT_KEY]["subscription_authorization"], {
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

    def test_subscription_requires_a_matching_node(self):
        catalog = "/api/lens/assistants/runtime-connections/"
        labels = self.personal.labels
        LensNode.objects.filter(pk=self.personal.pk).update(labels={
            key: value for key, value in labels.items() if key != CAPABILITY_LABEL
        })
        self.assertEqual(
            next(item for item in self.client.get(catalog).data if item["ref"] == str(self.subscription_connection.uuid))[
                "subscription_status"
            ],
            "not_ready",
        )
        self.assertEqual(self.switch("instance_managed").status_code, 400)
        LensNode.objects.filter(pk=self.personal.pk).update(labels=labels)
        self.assertEqual(self.switch("instance_managed").status_code, 200)

    def test_tenant_subscription_connection_uses_its_bound_node(self):
        connection = self.tenant.runtime_connections.create(
            name="Tenant Codex", runtime_id="codex", model_source="instance_managed", lensnode=self.personal,
        )
        self.assistant.runtime_connection = connection
        self.assistant.save(update_fields=["runtime_connection"])
        self.assertEqual(self.switch("instance_managed", runtime_connection_ref=str(connection.uuid)).status_code, 200)
        run = self.run_question()
        self.assertEqual(run.lensnode, self.personal)
        snapshot = run.execution.runtime_snapshot[SNAPSHOT_KEY]
        self.assertEqual(snapshot["connection_ref"], str(connection.uuid))
        self.assertEqual(snapshot["target_node_uuid"], str(self.personal.uuid))
        connection.enabled = False
        connection.save(update_fields=["enabled"])
        with self.assertRaisesMessage(LensNodeDispatchError, "RUNTIME_CONNECTION_UNAVAILABLE"):
            self.run_question(retry_of_run=run)
        self.assertEqual(self.switch("platform_managed").status_code, 200)
        self.assertEqual(self.run_question().lensnode, self.platform)

    def test_tenant_subscription_connection_can_be_configured_from_targets(self):
        self.personal.labels[SUBSCRIPTION_LABEL].update(
            models=[{"id": "default-model", "name": "Default"}],
            default_model_id="default-model",
        )
        self.personal.save(update_fields=["labels"])
        url = "/api/lens/admin/runtime-connections/"
        targets = self.client.get(f"{url}targets/", {"runtime_id": "codex", "model_source": "instance_managed"})
        self.assertEqual(targets.status_code, 200)
        self.assertEqual([row["uuid"] for row in targets.data], [self.personal.uuid])
        self.assertEqual(targets.data[0]["subscription_status"], "authorized")
        self.assertEqual(targets.data[0]["subscription_models"], [{"id": "default-model", "name": "Default"}])
        response = self.client.post(url, {
            "name": "Configured subscription", "runtime_id": "codex", "model_source": "instance_managed",
            "lensnode_uuid": str(self.personal.uuid), "subscription_model_id": "default-model",
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["lensnode_uuid"], str(self.personal.uuid))
        self.assertEqual(response.data["subscription_status"], "authorized")
        self.assertEqual(response.data["subscription_models"], [{"id": "default-model", "name": "Default"}])

    def test_authorization_is_tenant_scoped_and_shared_work_is_allowed(self):
        catalog = "/api/lens/assistants/runtime-connections/"
        self.assertEqual(
            next(item for item in self.client.get(catalog).data if item["ref"] == str(self.subscription_connection.uuid))[
                "subscription_status"
            ],
            "authorized",
        )
        self.assistant.visibility = Assistant.Visibility.TENANT
        self.assistant.runtime_connection = self.subscription_connection
        self.assistant.save(update_fields=["visibility", "runtime_connection"])
        other_session = Session.objects.create(tenant=self.tenant, assistant=self.assistant, user=self.other)
        self.client.force_authenticate(self.other)
        self.assertEqual(
            next(item for item in self.client.get(catalog).data if item["ref"] == str(self.subscription_connection.uuid))[
                "subscription_status"
            ],
            "authorized",
        )
        run = create_execution_run(other_session, "Hello", enqueue=False)
        self.assertEqual(run.lensnode, self.personal)

    def test_creates_shared_subscription_assistant_without_platform_models_or_tools(self):
        response = self.client.post(
            "/api/lens/assistants/",
            {
                "name": "Text only", "slug": "text-only", "visibility": "tenant",
                "runtime_connection_ref": str(self.subscription_connection.uuid),
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["runtime_model_mode"], "instance_managed")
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
        self.assertEqual(frame[SNAPSHOT_KEY]["subscription_authorization"]["authorization_id"], str(self.authorization))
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
        call_command("configure_acp_subscription", str(self.personal.uuid), verbosity=0)
        self.personal.refresh_from_db()
        new_authorization = self.personal.tenant_acp_subscription_authorization
        self.personal.labels[SUBSCRIPTION_LABEL]["authorization_id"] = str(new_authorization)
        self.personal.save(update_fields=["labels"])
        self.assertEqual(self.run_question().lensnode, self.personal)
        with self.assertRaisesMessage(LensNodeDispatchError, "ACP_SUBSCRIPTION_UNAVAILABLE"):
            self.run_question(retry_of_run=run)
