"""Guard the compressed runtime migration state."""

from uuid import UUID

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.recorder import MigrationRecorder
from django.test import TestCase, TransactionTestCase

from tests.migration_database import migration_database

DEEP = UUID("00000000-0000-4000-8000-000000000001")
CODEX = UUID("00000000-0000-4000-8000-000000000002")


class RuntimeMigrationStateTests(TestCase):
    """Keep the runtime identity schema represented by one migration."""

    def test_runtime_migrations_keep_one_consolidated_leaf(self):
        loader = MigrationLoader(connection)
        applied = MigrationRecorder(connection).applied_migrations()
        consolidated = ("lens", "0078_runtime_connections")
        replaced = set(loader.disk_migrations[consolidated].replaces)

        self.assertEqual(loader.graph.leaf_nodes("lens"), [consolidated])
        self.assertEqual(
            replaced,
            {
                ("lens", "0078_remove_assistant_acp_constraint"),
                ("lens", "0079_acp_subscription"),
                ("lens", "0080_runtime_connections"),
                ("lens", "0081_runtime_model_selection"),
                ("lens", "0082_session_model_selection"),
                ("lens", "0083_session_subscription_model_id"),
                ("lens", "0079_tenant_subscription_connections"),
                ("lens", "0080_tenant_subscription_authorization"),
            },
        )
        self.assertTrue(replaced.isdisjoint(loader.disk_migrations))
        self.assertTrue(replaced.issubset(applied))
        self.assertIn(consolidated, loader.applied_migrations)
        self.assertNotIn(("lens", "0079_tenant_subscription_connections"), loader.disk_migrations)
        self.assertNotIn(("lens", "0080_tenant_subscription_authorization"), loader.disk_migrations)
        self.assertNotIn(("lens", "0081_runtime_identity"), loader.disk_migrations)
        self.assertNotIn(("lens", "0081_runtime_identity"), applied)


class TenantSubscriptionUpgradeTests(TransactionTestCase):
    """Verify the consolidated migration produces the final runtime schema and data."""

    def test_upgrade_seeds_platform_connections_and_maps_assistant_runtime_choice(self):
        with migration_database() as isolated:
            before = [("lens", "0077_tenant_setting")]
            old = MigrationExecutor(isolated).migrate(before).apps
            tenant = old.get_model("accounts", "Tenant").objects.create(name="Tenant", slug="tenant")
            old_assistant = old.get_model("lens", "Assistant")
            old_node = old.get_model("lens", "LensNode")
            acp_assistant = old_assistant.objects.create(
                name="ACP assistant", slug="acp-assistant", tenant_id=tenant.pk, use_acp=True,
            )
            deep_assistant = old_assistant.objects.create(
                name="Deep assistant", slug="deep-assistant", tenant_id=tenant.pk, use_acp=False,
            )
            node = old_node.objects.create(name="Subscription node", owner_tenant_id=tenant.pk)

            after = [("lens", "0078_runtime_connections")]
            current = MigrationExecutor(isolated).migrate(after).apps
            new_assistant = current.get_model("lens", "Assistant")
            new_connection = current.get_model("lens", "RuntimeConnection")
            new_node = current.get_model("lens", "LensNode")
            new_session = current.get_model("lens", "Session")

            deep = new_connection.objects.get(uuid=DEEP)
            codex = new_connection.objects.get(uuid=CODEX)
            self.assertEqual((deep.runtime_id, deep.model_source), ("deep-agents", "platform_managed"))
            self.assertEqual((codex.runtime_id, codex.model_source), ("codex", "platform_managed"))
            self.assertEqual(new_assistant.objects.get(pk=acp_assistant.pk).runtime_connection_id, CODEX)
            self.assertEqual(new_assistant.objects.get(pk=deep_assistant.pk).runtime_connection_id, DEEP)
            self.assertFalse(new_node.objects.get(pk=node.pk).acp_subscription_only)
            self.assertIsNone(new_node.objects.get(pk=node.pk).tenant_acp_subscription_authorization)

            connection_fields = {field.name for field in new_connection._meta.fields}
            self.assertIn("model_source", connection_fields)
            self.assertIn("subscription_model_id", connection_fields)
            self.assertNotIn("allow_subscription", connection_fields)
            assistant_fields = {field.name for field in new_assistant._meta.fields}
            self.assertNotIn("use_acp", assistant_fields)
            self.assertNotIn("runtime_model_mode", assistant_fields)
            node_fields = {field.name for field in new_node._meta.fields}
            self.assertIn("tenant_acp_subscription_authorization", node_fields)
            self.assertNotIn("acp_subscription_authorization", node_fields)
            self.assertNotIn("acp_subscription_user", node_fields)
            session_fields = {field.name for field in new_session._meta.fields}
            self.assertIn("model_ref", session_fields)
            self.assertIn("subscription_model_id", session_fields)

            created = new_connection.objects.create(
                name="Tenant subscription", tenant_id=tenant.pk, runtime_id="codex",
                model_source="instance_managed", subscription_model_id="gpt-5",
            )
            self.assertEqual(created.model_source, "instance_managed")
            self.assertEqual(created.subscription_model_id, "gpt-5")
