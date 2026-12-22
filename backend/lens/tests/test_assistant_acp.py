"""ACP runtime selection is available to every assistant and frozen at Run submission."""

from unittest.mock import patch
from uuid import uuid4

from agentcore_metering.adapters.django.models import LLMConfig
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import RequestFactory, TestCase, override_settings
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from accounts.models import Tenant, TenantMembership
from lens.assistant_runtime import AssistantRuntimeUpdateSerializer
from lens.models import (
    Assistant,
    DataSource,
    LensNode,
    LLMConfigScope,
    MCPServer,
    Message,
    Run,
    RunExecution,
    Session,
    Skill,
)
from lens.runtime_connections import CONNECTION_SNAPSHOT_KEY, LOCAL_CODEX, LOCAL_DEEP_AGENTS
from lens.serializers import AssistantListSerializer, AssistantSerializer
from lens.services import (
    DOCUMENT_ATTACHMENT_CAPABILITY,
    LensNodeDispatchError,
    assistant_supports_document_attachments,
    create_execution_run,
    dispatch_run_to_lensnode,
    select_execution_lensnode,
)


class AssistantACPTests(TestCase):
    def test_public_assistant_can_enable_acp_without_explicit_model(self):
        assistant = Assistant.objects.create(
            slug="public-acp",
            visibility=Assistant.Visibility.PUBLIC,
            capability=Assistant.Capability.CODE_ANALYSIS,
        )
        request = RequestFactory().patch("/")
        request.user = get_user_model().objects.create_user(username="acp-public", email="acp-public@example.com")
        serializer = AssistantRuntimeUpdateSerializer(
            assistant,
            data={"updated_at": assistant.updated_at.isoformat(), "use_acp": True},
            context={"request": request},
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        serializer.save()
        assistant.refresh_from_db()
        self.assertTrue(assistant.use_acp)

    def test_default_runtime_does_not_require_acp_node_capability(self):
        assistant = Assistant(capability=Assistant.Capability.CODE_ANALYSIS)
        self.assertFalse(assistant.use_acp)

    def test_any_acp_node_capability_supports_every_assistant(self):
        node = LensNode.objects.create(
            name="ACP node", labels={"acp_code_qa_v1": True},
        )
        assistant = Assistant(
            visibility=Assistant.Visibility.PRIVATE,
            capability=Assistant.Capability.GENERAL_CHAT, use_acp=True, lensnode=node,
        )
        self.assertTrue(assistant.can_use_acp)
        self.assertEqual(select_execution_lensnode(assistant), node)

        node.labels = {"acp_automation_v1": True}
        node.save(update_fields=["labels"])
        self.assertEqual(select_execution_lensnode(assistant), node)

    def test_acp_serializers_report_document_and_image_capabilities(self):
        node = LensNode.objects.create(
            name="ACP capability node",
            labels={
                "run_document_attachments": True,
                "acp_code_qa_v1": True,
            },
        )
        assistant = Assistant.objects.create(
            name="ACP capability assistant",
            slug="acp-capability-assistant",
            capability=Assistant.Capability.CODE_ANALYSIS,
            visibility=Assistant.Visibility.PRIVATE,
            use_acp=True,
            lensnode=node,
            agent_model_ref=uuid4(),
            multimodal_model_ref=uuid4(),
        )

        with patch(
            "lens.serializers.resolve_model_capability",
            return_value={"enabled": True, "supports_vision": True},
        ):
            for serializer_cls in (AssistantSerializer, AssistantListSerializer):
                with self.subTest(serializer=serializer_cls.__name__):
                    payload = serializer_cls(assistant).data
                    self.assertIs(payload["supports_document_attachments"], True)
                    self.assertIs(payload["can_process_images"], True)

    def test_bound_acp_assistant_cannot_fall_back_to_legacy_node(self):
        node = LensNode.objects.create(name="Legacy ACP test node")
        assistant = Assistant(capability=Assistant.Capability.CODE_ANALYSIS, use_acp=True, lensnode=node)
        with self.assertRaisesMessage(LensNodeDispatchError, "ACP_RUNTIME_UNAVAILABLE"):
            select_execution_lensnode(assistant)

    def test_rollback_refuses_enabled_assistants(self):
        Assistant.objects.create(slug="acp-enabled", capability=Assistant.Capability.CODE_ANALYSIS, use_acp=True)

        with self.assertRaisesMessage(CommandError, "Turn off ACP"):
            call_command("configure_acp", "prepare-rollback")

    def test_rollback_refuses_live_acp_runs_even_after_switch_is_off(self):
        assistant = Assistant.objects.create(slug="acp-off", capability=Assistant.Capability.CODE_ANALYSIS)
        user = get_user_model().objects.create_user(username="acp-drain", email="acp-drain@example.com")
        session = Session.objects.create(assistant=assistant, user=user)
        message = Message.objects.create(session=session, role=Message.Role.USER, sequence=1)
        node = LensNode.objects.create(name="ACP drain test node")
        run = Run.objects.create(session=session, input_message=message, status=Run.Status.RUNNING)
        RunExecution.objects.create(run=run, lensnode=node, task="code_analysis", runtime_snapshot={"use_acp": True})

        with self.assertRaisesMessage(CommandError, "Wait for ACP runs"):
            call_command("configure_acp", "prepare-rollback")
        run.status = Run.Status.DONE
        run.save(update_fields=["status"])
        call_command("configure_acp", "prepare-rollback")

    def test_prepared_rollback_blocks_new_opt_ins(self):
        assistant = Assistant.objects.create(
            slug="acp-disabled",
            capability=Assistant.Capability.CODE_ANALYSIS,
            agent_model_ref=uuid4(),
        )
        call_command("configure_acp", "prepare-rollback")
        serializer = AssistantRuntimeUpdateSerializer(
            assistant, data={"updated_at": assistant.updated_at.isoformat(), "use_acp": True}
        )
        serializer.is_valid(raise_exception=True)
        with self.assertRaisesMessage(ValidationError, "ACP opt-in is disabled"):
            serializer.save()
        assistant.refresh_from_db()
        self.assertFalse(assistant.use_acp)

    @override_settings(LENS_ACP_OPT_IN_DEFAULT=False)
    def test_blue_green_requires_explicit_opt_in_enablement(self):
        assistant = Assistant.objects.create(
            slug="acp-blue-green",
            capability=Assistant.Capability.CODE_ANALYSIS,
            agent_model_ref=uuid4(),
        )
        request = RequestFactory().patch("/")
        request.user = get_user_model().objects.create_user(username="acp-admin", email="acp-admin@example.com")
        data = {"updated_at": assistant.updated_at.isoformat(), "use_acp": True}
        serializer = AssistantRuntimeUpdateSerializer(assistant, data=data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        with self.assertRaisesMessage(ValidationError, "ACP opt-in is disabled"):
            serializer.save()

        call_command("configure_acp", "enable")
        serializer.save()
        assistant.refresh_from_db()
        self.assertTrue(assistant.use_acp)


@override_settings(LENS_ACP_OPT_IN_DEFAULT=True)
class AssistantACPDefaultTests(TestCase):
    """Select ACP only for newly created assistants that can actually use it."""

    def setUp(self):
        self.tenant = Tenant.objects.create(name="ACP tenant", slug="acp-default")
        self.node = LensNode.objects.create(
            name="ACP",
            owner_tenant=self.tenant,
            status=LensNode.Status.ONLINE,
            enrollment_status=LensNode.EnrollmentStatus.PRIVATE_APPROVED,
            labels={"acp_general_chat_v1": True, "acp_code_qa_v1": True},
            tasks=[{"name": "general_chat"}, {"name": "code_analysis"}, {"name": "knowledge_qa"}],
        )
        self.skill = Skill.objects.create(name="Report", tenant=self.tenant)
        self.model = uuid4()

    def create_assistant(self, **overrides):
        data = {
            "name": "New assistant",
            "slug": str(uuid4()),
            "tenant": self.tenant,
            "visibility": Assistant.Visibility.PRIVATE,
            "capability": Assistant.Capability.GENERAL_CHAT,
            "agent_model_ref": self.model,
            "skill_bindings": [{"skill_uuid": self.skill.uuid}],
        }
        data.update(overrides)
        return AssistantSerializer().create(data)

    def test_new_chat_defaults_to_acp_on_a_compatible_tenant_node(self):
        assistant = self.create_assistant()
        self.assertTrue(assistant.use_acp)
        self.assertIsNone(assistant.lensnode)
        self.assertEqual(select_execution_lensnode(assistant, tenant_id=self.tenant.pk), self.node)

    @override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
    def test_tenant_admin_creation_returns_enabled_acp_without_binding_a_node(self):
        user = get_user_model().objects.create_user(username="acp-creator")
        TenantMembership.objects.create(user=user, tenant=self.tenant, role=TenantMembership.Role.TENANT_ADMIN)
        model = LLMConfig.objects.create(scope=LLMConfig.Scope.GLOBAL, provider="openai", config={"model": "chat"})
        LLMConfigScope.objects.create(config=model, tenant=self.tenant)
        client = APIClient()
        client.force_authenticate(user)
        response = client.post(
            "/api/lens/assistants/",
            {
                "name": "API assistant",
                "slug": "default-acp-api",
                "capability": "general_chat",
                "visibility": "private",
                "agent_model_ref": str(model.uuid),
                "skill_bindings": [{"skill_uuid": str(self.skill.uuid)}],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(response.data["use_acp"])
        assistant = Assistant.objects.get(uuid=response.data["uuid"])
        self.assertIsNone(assistant.lensnode_id)
        session = Session.objects.create(user=user, tenant=self.tenant, assistant=assistant)
        run = create_execution_run(session, "Hello", user=user, enqueue=False)
        self.assertEqual(run.lensnode, self.node)
        self.assertTrue(run.execution.runtime_snapshot["use_acp"])

    def test_connection_only_creation_inherits_model_and_freezes_selection(self):
        user = get_user_model().objects.create_user(username="acp-connection-creator")
        TenantMembership.objects.create(user=user, tenant=self.tenant, role=TenantMembership.Role.TENANT_ADMIN)
        default = LLMConfig.objects.create(
            scope=LLMConfig.Scope.GLOBAL, provider="openai", config={"model": "tenant-default"}, is_default=True,
        )
        override = LLMConfig.objects.create(
            scope=LLMConfig.Scope.GLOBAL, provider="openai", config={"model": "override"},
        )
        for model in (default, override):
            LLMConfigScope.objects.create(config=model, tenant=self.tenant)
        client = APIClient()
        client.force_authenticate(user)
        choices = client.get("/api/lens/assistants/runtime-connections/")
        self.assertEqual(choices.data, [{
            **LOCAL_CODEX,
            "default_model_mode": "platform_managed",
            "allowed_model_modes": ["platform_managed", "instance_managed"],
            "subscription_status": "not_configured",
        }, {
            **LOCAL_DEEP_AGENTS,
            "default_model_mode": "platform_managed",
            "allowed_model_modes": ["platform_managed"],
            "subscription_status": "unavailable",
        }])
        response = client.post(
            "/api/lens/assistants/",
            {
                "name": "ACP assistant",
                "slug": "acp-connection-api",
                "capability": "general_chat",
                "runtime_connection_ref": choices.data[0]["ref"],
                "skill_bindings": [{"skill_uuid": str(self.skill.uuid)}],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["runtime_connection_ref"], LOCAL_CODEX["ref"])
        self.assertIsNone(response.data["agent_model_ref"])
        assistant = Assistant.objects.get(uuid=response.data["uuid"])
        session = Session.objects.create(user=user, tenant=self.tenant, assistant=assistant)
        run = create_execution_run(session, "Default", user=user, enqueue=False)
        self.assertEqual(run.execution.runtime_snapshot[CONNECTION_SNAPSHOT_KEY], LOCAL_CODEX)
        self.assertEqual(run.execution.runtime_snapshot["model_refs"]["agent"], str(default.uuid))
        url = f"/api/lens/assistants/{assistant.uuid}/runtime/"
        response = client.patch(
            url, {"updated_at": response.data["updated_at"], "agent_model_ref": str(override.uuid)}, format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["runtime_connection_ref"], LOCAL_CODEX["ref"])
        changed = create_execution_run(session, "Override", user=user, enqueue=False)
        self.assertEqual(changed.execution.runtime_snapshot["model_refs"]["agent"], str(override.uuid))
        response = client.patch(
            url, {"updated_at": response.data["updated_at"], "agent_model_ref": None}, format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["management_checks"]["issues"], [])
        inherited = create_execution_run(session, "Inherit again", user=user, enqueue=False)
        self.assertEqual(inherited.execution.runtime_snapshot["model_refs"]["agent"], str(default.uuid))
        self.assertEqual(changed.execution.runtime_snapshot["model_refs"]["agent"], str(override.uuid))
        response = client.patch(
            url, {"updated_at": response.data["updated_at"], "runtime_connection_ref": None}, format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        retried = create_execution_run(session, "Retry override", user=user, enqueue=False, retry_of_run=changed)
        self.assertEqual(retried.execution.runtime_snapshot[CONNECTION_SNAPSHOT_KEY], LOCAL_CODEX)
        self.assertEqual(retried.execution.runtime_snapshot["model_refs"]["agent"], str(override.uuid))

    def test_queued_acp_run_without_a_model_does_not_use_a_later_default(self):
        user = get_user_model().objects.create_user(username="acp-missing-default")
        TenantMembership.objects.create(user=user, tenant=self.tenant, role=TenantMembership.Role.TENANT_ADMIN)
        assistant = self.create_assistant(agent_model_ref=None, use_acp=True)
        session = Session.objects.create(user=user, tenant=self.tenant, assistant=assistant)
        run = create_execution_run(session, "Before configuration", user=user, enqueue=False)
        default = LLMConfig.objects.create(scope=LLMConfig.Scope.GLOBAL, provider="openai")
        LLMConfigScope.objects.create(config=default, tenant=self.tenant)
        with self.assertRaisesMessage(LensNodeDispatchError, "ACP_MODEL_REQUIRED"):
            dispatch_run_to_lensnode(run, "Before configuration")

    def test_managed_connections_bind_and_keep_the_run_target_across_edits(self):
        user = get_user_model().objects.create_user(username="runtime-connection-admin")
        TenantMembership.objects.create(user=user, tenant=self.tenant, role=TenantMembership.Role.TENANT_ADMIN)
        client = APIClient()
        client.force_authenticate(user)
        url = "/api/lens/admin/runtime-connections/"
        deep = client.post(url, {"name": "Workspace runtime", "runtime_id": "deep-agents"}, format="json")
        self.assertEqual(deep.status_code, 201, deep.data)
        codex = client.post(url, {
            "name": "Chat runtime", "runtime_id": "codex", "lensnode_uuid": str(self.node.uuid),
        }, format="json")
        self.assertEqual(codex.status_code, 201, codex.data)
        ref = codex.data["uuid"]
        connection_url = f"{url}{ref}/"
        catalog = {
            row["ref"]: row for row in client.get("/api/lens/assistants/runtime-connections/").data
        }
        self.assertEqual(catalog[ref]["allowed_model_modes"], ["platform_managed"])
        self.assertIn(deep.data["uuid"], catalog)
        created = client.post("/api/lens/assistants/", {
            "name": "Managed assistant", "slug": "managed-assistant", "runtime_connection_ref": deep.data["uuid"],
            "skill_bindings": [{"skill_uuid": str(self.skill.uuid)}],
        }, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        self.assertIsNone(created.data["agent_model_ref"])
        self.assertEqual(created.data["runtime_connection_name"], "Workspace runtime")
        assistant = Assistant.objects.get(uuid=created.data["uuid"])
        runtime_url = f"/api/lens/assistants/{assistant.uuid}/runtime/"
        selected = client.patch(runtime_url, {
            "runtime_connection_ref": ref, "updated_at": assistant.updated_at.isoformat(),
        }, format="json")
        self.assertEqual(selected.status_code, 200, selected.data)
        self.assertEqual(selected.data["runtime_connection_ref"], ref)
        self.assertTrue(selected.data["use_acp"])
        session = Session.objects.create(user=user, tenant=self.tenant, assistant=assistant)
        run = create_execution_run(session, "First", user=user, enqueue=False)
        frozen = run.execution.runtime_snapshot[CONNECTION_SNAPSHOT_KEY]
        self.assertEqual(frozen["lensnode_uuid"], str(self.node.uuid))
        self.assertEqual(frozen["config_version"], 1)
        alternative = LensNode.objects.create(
            name="Alternative", owner_tenant=self.tenant, status=LensNode.Status.ONLINE,
            enrollment_status=LensNode.EnrollmentStatus.PRIVATE_APPROVED,
            labels={**self.node.labels, DOCUMENT_ATTACHMENT_CAPABILITY: True},
            tasks=self.node.tasks,
        )
        assistant.refresh_from_db()
        self.assertFalse(assistant_supports_document_attachments(assistant, tenant_id=self.tenant.pk))
        changed = client.patch(connection_url, {"lensnode_uuid": str(alternative.uuid)}, format="json")
        self.assertEqual(changed.status_code, 200, changed.data)
        self.assertEqual(changed.data["version"], 2)
        assistant.refresh_from_db()
        self.assertTrue(assistant_supports_document_attachments(assistant, tenant_id=self.tenant.pk))
        rerun = create_execution_run(session, "Retry", user=user, enqueue=False, retry_of_run=run)
        self.assertEqual(rerun.lensnode, self.node)
        self.assertEqual(rerun.execution.runtime_snapshot[CONNECTION_SNAPSHOT_KEY], frozen)
        newer = create_execution_run(session, "New settings", user=user, enqueue=False)
        self.assertEqual(newer.lensnode, alternative)
        LensNode.objects.filter(pk=self.node.pk).update(status=LensNode.Status.OFFLINE)
        with self.assertRaisesMessage(LensNodeDispatchError, "RUNTIME_CONNECTION_UNAVAILABLE"):
            create_execution_run(session, "Unavailable target", user=user, enqueue=False, retry_of_run=run)
        cleared = client.patch(connection_url, {"lensnode_uuid": None, "enabled": False}, format="json")
        self.assertEqual(cleared.status_code, 200, cleared.data)
        self.assertIsNone(cleared.data["lensnode_uuid"])
        with self.assertRaisesMessage(LensNodeDispatchError, "RUNTIME_CONNECTION_UNAVAILABLE"):
            create_execution_run(session, "Disabled", user=user, enqueue=False)
        selected = client.patch(runtime_url, {
            "runtime_connection_ref": deep.data["uuid"], "updated_at": selected.data["updated_at"],
        }, format="json")
        self.assertEqual(selected.status_code, 200, selected.data)
        self.assertFalse(selected.data["use_acp"])
        current = create_execution_run(session, "Deep Agents", user=user, enqueue=False)
        self.assertEqual(current.execution.runtime_snapshot[CONNECTION_SNAPSHOT_KEY]["ref"], deep.data["uuid"])

    def test_managed_connections_and_targets_are_tenant_scoped(self):
        user = get_user_model().objects.create_user(username="other-runtime-admin")
        tenant = Tenant.objects.create(name="Other tenant", slug="other-runtime")
        TenantMembership.objects.create(user=user, tenant=tenant, role=TenantMembership.Role.TENANT_ADMIN)
        client = APIClient()
        client.force_authenticate(user)
        url = "/api/lens/admin/runtime-connections/"
        denied = client.post(url, {
            "name": "Foreign node", "runtime_id": "codex", "lensnode_uuid": str(self.node.uuid),
        }, format="json")
        self.assertEqual(denied.status_code, 400, denied.data)
        foreign = self.tenant.runtime_connections.create(name="Foreign runtime", runtime_id="deep-agents")
        self.assertEqual(client.get(f"{url}{foreign.uuid}/").status_code, 404)
        response = client.post("/api/lens/assistants/", {
            "name": "Invalid selection", "slug": "other-runtime-invalid",
            "runtime_connection_ref": str(foreign.uuid),
        }, format="json")
        self.assertIn("runtime_connection_ref", response.data)

    def test_connection_catalog_and_binds_follow_rollout_policy(self):
        user = get_user_model().objects.create_user(username="acp-connection-policy")
        TenantMembership.objects.create(user=user, tenant=self.tenant, role=TenantMembership.Role.TENANT_ADMIN)
        client = APIClient()
        client.force_authenticate(user)
        assistant = self.create_assistant(use_acp=False)
        url = f"/api/lens/assistants/{assistant.uuid}/runtime/"
        data = {"updated_at": assistant.updated_at.isoformat(), "runtime_connection_ref": LOCAL_CODEX["ref"]}
        unknown = client.patch(url, {**data, "runtime_connection_ref": "unknown"}, format="json")
        self.assertEqual(unknown.status_code, 400)
        call_command("configure_acp", "prepare-rollback")
        self.assertEqual(
            [item["ref"] for item in client.get("/api/lens/assistants/runtime-connections/").data],
            ["deep-agents-local"],
        )
        self.assertEqual(client.patch(url, data, format="json").status_code, 400)
        assistant.refresh_from_db()
        self.assertFalse(assistant.use_acp)

    def test_assistant_configuration_does_not_block_default_acp(self):
        for changes in (
            {"visibility": Assistant.Visibility.PUBLIC},
            {"capability": Assistant.Capability.KNOWLEDGE_QA},
            {"agent_model_ref": None},
        ):
            with self.subTest(changes=changes):
                self.assertTrue(self.create_assistant(**changes).use_acp)

    def test_no_compatible_or_authorized_node_keeps_standard_runtime(self):
        self.node.owner_tenant = Tenant.objects.create(name="Other", slug="acp-other")
        self.node.save(update_fields=["owner_tenant"])
        self.assertFalse(self.create_assistant().use_acp)
        self.node.owner_tenant = self.tenant
        self.node.status = LensNode.Status.OFFLINE
        self.node.save(update_fields=["owner_tenant", "status"])
        self.assertFalse(self.create_assistant().use_acp)

    def test_disabled_rollout_keeps_standard_runtime(self):
        call_command("configure_acp", "prepare-rollback")
        self.assertFalse(self.create_assistant().use_acp)

    def test_bound_node_and_task_must_be_compatible(self):
        standard = LensNode.objects.create(
            name="Standard",
            owner_tenant=self.tenant,
            status=LensNode.Status.ONLINE,
            enrollment_status=LensNode.EnrollmentStatus.PRIVATE_APPROVED,
            tasks=[{"name": "general_chat"}],
        )
        self.assertFalse(self.create_assistant(lensnode=standard).use_acp)
        self.node.tasks = [{"name": "code_analysis"}]
        self.node.save(update_fields=["tasks"])
        self.assertFalse(self.create_assistant().use_acp)

    def test_existing_assistant_does_not_switch_when_a_node_appears(self):
        self.node.status = LensNode.Status.OFFLINE
        self.node.save(update_fields=["status"])
        assistant = self.create_assistant()
        self.node.status = LensNode.Status.ONLINE
        self.node.save(update_fields=["status"])
        assistant.refresh_from_db()
        self.assertFalse(assistant.use_acp)

    def test_editing_existing_assistant_preserves_bound_node_and_runtime(self):
        assistant = Assistant.objects.create(
            tenant=self.tenant, name="Existing", slug="existing-runtime", lensnode=self.node,
            capability=Assistant.Capability.GENERAL_CHAT, visibility=Assistant.Visibility.PRIVATE,
            agent_model_ref=self.model,
        )
        updated = AssistantSerializer().update(assistant, {"name": "Renamed"})
        self.assertEqual(updated.lensnode_id, self.node.pk)
        self.assertFalse(updated.use_acp)

    def test_mcp_bindings_do_not_block_or_get_silently_dropped(self):
        mcp = MCPServer.objects.create(name="MCP", tenant=self.tenant, transport="url")
        assistant = self.create_assistant(mcp_bindings=[{"mcp_uuid": mcp.uuid}])
        self.assertTrue(assistant.use_acp)
        self.assertTrue(assistant.mcp_bindings.filter(enabled=True).exists())

    def test_code_analysis_defaults_to_acp_while_respecting_data_location(self):
        self.assertTrue(
            self.create_assistant(capability=Assistant.Capability.CODE_ANALYSIS, skill_bindings=[]).use_acp
        )
        source = DataSource.objects.create(name="Code", tenant=self.tenant, source_type="git", lensnode=self.node)
        data = {
            "capability": Assistant.Capability.CODE_ANALYSIS,
            "skill_bindings": [],
            "datasource_bindings": [{"datasource": source, "mount_name": "code"}],
        }
        self.assertTrue(self.create_assistant(**data).use_acp)
        self.assertTrue(self.create_assistant(**{**data, "skill_bindings": [{"skill_uuid": self.skill.uuid}]}).use_acp)
        source.lensnode = LensNode.objects.create(name="Standard", status=LensNode.Status.ONLINE)
        source.save(update_fields=["lensnode"])
        self.assertFalse(self.create_assistant(**data).use_acp)
