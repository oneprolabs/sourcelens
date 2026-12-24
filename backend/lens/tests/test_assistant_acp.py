"""Manage the connection directory and verify it is the assistant runtime source."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import Tenant, TenantMembership
from lens.models import Assistant, LensNode, RuntimeConnection, Session, Skill
from lens.runtime_capabilities import CAPABILITY_LABEL, SNAPSHOT_KEY
from lens.runtime_catalog import (
    CODEX,
    CODEX_CONNECTION,
    DEFAULT_CONNECTION,
    DEEP_AGENTS,
    PLATFORM_MANAGED,
    RuntimeDescriptor,
    register_runtime,
    unregister_runtime,
)
from lens.services import (
    DOCUMENT_ATTACHMENT_CAPABILITY,
    LensNodeDispatchError,
    assistant_supports_document_attachments,
    create_execution_run,
)
from lens.tests.test_runtime_capabilities import runtime_labels


class RuntimeConnectionTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="Runtime tenant", slug="runtime-directory")
        self.node = LensNode.objects.create(
            name="Runtime node",
            owner_tenant=self.tenant,
            status=LensNode.Status.ONLINE,
            enrollment_status=LensNode.EnrollmentStatus.PRIVATE_APPROVED,
            labels={CAPABILITY_LABEL: [
                runtime_labels("release-r1", runtime_id=runtime_id)[CAPABILITY_LABEL][0]
                for runtime_id in ("codex", "deep-agents")
            ]},
            tasks=[{"name": "general_chat"}],
        )
        self.skill = Skill.objects.create(name="Report", tenant=self.tenant)

    def test_default_is_a_real_connection_and_new_runtime_comes_from_the_directory(self):
        user = get_user_model().objects.create_user(username="runtime-directory-admin")
        TenantMembership.objects.create(user=user, tenant=self.tenant, role=TenantMembership.Role.TENANT_ADMIN)
        client = APIClient()
        client.force_authenticate(user)
        self.assertEqual(
            Assistant.objects.create(name="Default", slug="default").runtime_connection_id,
            DEFAULT_CONNECTION,
        )
        self.assertTrue(RuntimeConnection.objects.filter(uuid=DEFAULT_CONNECTION, tenant__isnull=True).exists())
        url = "/api/lens/admin/runtime-connections/"
        register_runtime(RuntimeDescriptor(
            runtime_id="test-agent",
            name="Test Agent",
            model_modes=(PLATFORM_MANAGED,),
        ))
        try:
            catalog = client.get(f"{url}catalog/")
            self.assertEqual(catalog.status_code, 200, catalog.data)
            self.assertIn("test-agent", [item["runtime_id"] for item in catalog.data])
            for item in catalog.data:
                self.assertTrue(item["runtime_id"])
                self.assertTrue(item["label_key"])
                self.assertIn("description_key", item)
                self.assertTrue(item["icon"])
                self.assertIsInstance(item["model_modes"], list)
            builtins = {item["runtime_id"]: item for item in catalog.data}
            self.assertEqual(builtins[DEEP_AGENTS]["label_key"], "deepAgents")
            self.assertEqual(builtins[CODEX]["description_key"], "codexAcpDescription")
            test_descriptor = next(item for item in catalog.data if item["runtime_id"] == "test-agent")
            self.assertEqual(test_descriptor["label"], "Test Agent")
            self.assertEqual(test_descriptor["icon"], "blocks")
            connection = client.post(url, {"name": "Test Agent", "runtime_id": "test-agent"}, format="json")
            self.assertEqual(connection.status_code, 201, connection.data)
            self.node.labels = runtime_labels("test-r1", runtime_id="test-agent")
            self.node.save(update_fields=["labels"])
            assistant = Assistant.objects.create(
                name="Test Runtime", slug="test-runtime", tenant=self.tenant,
                runtime_connection_id=connection.data["uuid"],
            )
            session = Session.objects.create(user=user, tenant=self.tenant, assistant=assistant)
            run = create_execution_run(session, "Hello", user=user, enqueue=False)
            self.assertEqual(run.execution.runtime_snapshot[SNAPSHOT_KEY]["runtime_id"], "test-agent")
        finally:
            unregister_runtime("test-agent")

    def test_managed_connections_bind_and_keep_the_run_target_across_edits(self):
        user = get_user_model().objects.create_user(username="runtime-connection-admin")
        TenantMembership.objects.create(user=user, tenant=self.tenant, role=TenantMembership.Role.TENANT_ADMIN)
        client = APIClient()
        client.force_authenticate(user)
        url = "/api/lens/admin/runtime-connections/"
        deep = client.post(url, {"name": "Workspace runtime", "runtime_id": "deep-agents"}, format="json")
        self.assertEqual(deep.status_code, 201, deep.data)
        duplicate = client.post(url, {"name": "Workspace runtime", "runtime_id": "codex"}, format="json")
        self.assertEqual(duplicate.status_code, 400, duplicate.data)
        self.assertEqual(duplicate.data["name"], ["RUNTIME_CONNECTION_NAME_EXISTS"])
        codex = client.post(url, {
            "name": "Chat runtime", "runtime_id": "codex", "lensnode_uuid": str(self.node.uuid),
        }, format="json")
        self.assertEqual(codex.status_code, 201, codex.data)
        self.assertEqual(codex.data["runtime_label"], "Codex ACP")
        self.assertEqual(codex.data["runtime_icon"], "terminal-square")
        self.assertEqual(codex.data["runtime_label_key"], "codexAcp")
        self.assertEqual(codex.data["runtime_description_key"], "codexAcpDescription")
        self.assertEqual(codex.data["runtime_description"], "Codex through the Agent Client Protocol")
        ref = codex.data["uuid"]
        connection_url = f"{url}{ref}/"
        catalog = {
            row["ref"]: row for row in client.get("/api/lens/assistants/runtime-connections/").data
        }
        self.assertEqual(catalog[str(DEFAULT_CONNECTION)]["runtime_id"], DEEP_AGENTS)
        self.assertEqual(catalog[str(DEFAULT_CONNECTION)]["runtime_label_key"], "deepAgents")
        self.assertEqual(catalog[str(DEFAULT_CONNECTION)]["runtime_description_key"], "deepAgentsDescription")
        self.assertEqual(catalog[ref]["runtime_id"], CODEX)
        self.assertEqual(catalog[ref]["runtime_icon"], "terminal-square")
        self.assertEqual(catalog[ref]["runtime_label_key"], "codexAcp")
        self.assertEqual(catalog[ref]["runtime_description_key"], "codexAcpDescription")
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
        self.assertEqual(selected.data["runtime_id"], "codex")
        session = Session.objects.create(user=user, tenant=self.tenant, assistant=assistant)
        run = create_execution_run(session, "First", user=user, enqueue=False)
        frozen = run.execution.runtime_snapshot[SNAPSHOT_KEY]
        self.assertEqual(frozen["target_node_uuid"], str(self.node.uuid))
        self.assertEqual(frozen["connection_version"], 1)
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
        self.assertEqual(changed.data["lensnode_uuid"], str(alternative.uuid))
        assistant.refresh_from_db()
        self.assertTrue(assistant_supports_document_attachments(assistant, tenant_id=self.tenant.pk))
        rerun = create_execution_run(session, "Retry", user=user, enqueue=False, retry_of_run=run)
        self.assertEqual(rerun.lensnode, self.node)
        self.assertEqual(rerun.execution.runtime_snapshot[SNAPSHOT_KEY], frozen)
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
        self.assertEqual(selected.data["runtime_id"], "deep-agents")
        current = create_execution_run(session, "Deep Agents", user=user, enqueue=False)
        self.assertEqual(current.execution.runtime_snapshot[SNAPSHOT_KEY]["connection_ref"], deep.data["uuid"])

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

    def test_assistant_catalog_hides_disabled_and_foreign_connections_but_keeps_shared_builtins(self):
        user = get_user_model().objects.create_user(username="catalog-scope-admin")
        TenantMembership.objects.create(user=user, tenant=self.tenant, role=TenantMembership.Role.TENANT_ADMIN)
        visible = self.tenant.runtime_connections.create(name="Visible runtime", runtime_id=DEEP_AGENTS)
        disabled = self.tenant.runtime_connections.create(name="Disabled runtime", runtime_id=CODEX, enabled=False)
        foreign_tenant = Tenant.objects.create(name="Catalog foreign", slug="catalog-foreign")
        foreign = foreign_tenant.runtime_connections.create(name="Foreign runtime", runtime_id=CODEX)
        client = APIClient()
        client.force_authenticate(user)

        response = client.get("/api/lens/assistants/runtime-connections/")

        self.assertEqual(response.status_code, 200, response.data)
        refs = {row["ref"] for row in response.data}
        self.assertIn(str(DEFAULT_CONNECTION), refs)
        self.assertIn(str(CODEX_CONNECTION), refs)
        self.assertIn(str(visible.uuid), refs)
        self.assertNotIn(str(disabled.uuid), refs)
        self.assertNotIn(str(foreign.uuid), refs)

    def test_runtime_connection_api_filters_by_runtime_type(self):
        user = get_user_model().objects.create_user(username="runtime-filter-admin")
        TenantMembership.objects.create(user=user, tenant=self.tenant, role=TenantMembership.Role.TENANT_ADMIN)
        deep = self.tenant.runtime_connections.create(name="Deep connection", runtime_id=DEEP_AGENTS)
        codex = self.tenant.runtime_connections.create(name="Codex connection", runtime_id=CODEX)
        client = APIClient()
        client.force_authenticate(user)
        url = "/api/lens/admin/runtime-connections/"

        unfiltered = client.get(url)
        filtered_codex = client.get(url, {"runtime_id": CODEX})
        filtered_deep = client.get(url, {"runtime_id": DEEP_AGENTS})
        filtered_unknown = client.get(url, {"runtime_id": "unknown-runtime"})
        rows = lambda response: response.data["results"] if isinstance(response.data, dict) else response.data

        self.assertEqual(unfiltered.status_code, 200, unfiltered.data)
        self.assertEqual(
            {row["uuid"] for row in rows(unfiltered)},
            {str(deep.uuid), str(codex.uuid)},
        )
        self.assertEqual(filtered_codex.status_code, 200, filtered_codex.data)
        self.assertEqual([row["uuid"] for row in rows(filtered_codex)], [str(codex.uuid)])
        self.assertEqual([row["runtime_id"] for row in rows(filtered_deep)], [DEEP_AGENTS])
        self.assertEqual(filtered_unknown.status_code, 200, filtered_unknown.data)
        self.assertEqual(rows(filtered_unknown), [])

        built_in_codex = client.get(url, {"runtime_id": CODEX, "include_builtin": "true"})
        self.assertEqual(built_in_codex.status_code, 200, built_in_codex.data)
        self.assertEqual(
            {row["uuid"]: row["built_in"] for row in rows(built_in_codex)},
            {str(codex.uuid): False, str(CODEX_CONNECTION): True},
        )
        self.assertEqual(client.patch(f"{url}{CODEX_CONNECTION}/", {"enabled": False}).status_code, 404)

    def test_targets_and_pinning_require_the_selected_runtime(self):
        user = get_user_model().objects.create_user(username="runtime-target-admin")
        TenantMembership.objects.create(user=user, tenant=self.tenant, role=TenantMembership.Role.TENANT_ADMIN)
        only_deep_agents = LensNode.objects.create(
            name="Deep Agents only", owner_tenant=self.tenant,
            enrollment_status=LensNode.EnrollmentStatus.PRIVATE_APPROVED,
            labels=runtime_labels("release-r1", runtime_id=DEEP_AGENTS),
        )
        client = APIClient()
        client.force_authenticate(user)
        url = "/api/lens/admin/runtime-connections/"

        targets = client.get(f"{url}targets/", {"runtime_id": CODEX})
        self.assertEqual(targets.status_code, 200, targets.data)
        self.assertEqual({str(row["uuid"]) for row in targets.data}, {str(self.node.uuid)})
        response = client.post(url, {
            "name": "Unavailable target", "runtime_id": CODEX, "lensnode_uuid": str(only_deep_agents.uuid),
        }, format="json")
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(response.data["lensnode_uuid"][0], "RUNTIME_TARGET_UNAVAILABLE")

    def test_connection_list_reports_active_assistant_counts_within_tenant(self):
        user = get_user_model().objects.create_user(username="runtime-count-admin")
        TenantMembership.objects.create(user=user, tenant=self.tenant, role=TenantMembership.Role.TENANT_ADMIN)
        connection = self.tenant.runtime_connections.create(name="Counted runtime", runtime_id=DEEP_AGENTS)
        Assistant.objects.create(
            name="Active tenant assistant", slug="active-count", tenant=self.tenant, runtime_connection=connection,
        )
        Assistant.objects.create(
            name="Archived tenant assistant", slug="archived-count", tenant=self.tenant,
            runtime_connection=connection, status=Assistant.Status.ARCHIVED,
        )
        foreign_tenant = Tenant.objects.create(name="Count foreign", slug="count-foreign")
        Assistant.objects.create(
            name="Foreign assistant", slug="foreign-count", tenant=foreign_tenant, runtime_connection=connection,
        )
        client = APIClient()
        client.force_authenticate(user)
        url = "/api/lens/admin/runtime-connections/"
        rows = lambda response: response.data["results"] if isinstance(response.data, dict) else response.data

        listed = client.get(url)
        self.assertEqual(listed.status_code, 200, listed.data)
        counts = {row["uuid"]: row["assistant_count"] for row in rows(listed)}
        self.assertEqual(counts, {str(connection.uuid): 1})

        with_builtins = client.get(url, {"include_builtin": "true"})
        self.assertEqual(with_builtins.status_code, 200, with_builtins.data)
        builtins = {row["uuid"]: row["assistant_count"] for row in rows(with_builtins)}
        self.assertEqual(builtins[str(DEFAULT_CONNECTION)], 0)
