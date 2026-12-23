"""Guard the compressed runtime migration state."""

from uuid import uuid4

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.recorder import MigrationRecorder
from django.test import TestCase, TransactionTestCase

from tests.migration_database import migration_database


class RuntimeMigrationStateTests(TestCase):
    """Keep the runtime identity schema represented by one migration."""

    def test_runtime_migrations_keep_the_compressed_chain_and_tenant_subscription_leaf(self):
        loader = MigrationLoader(connection)
        applied = MigrationRecorder(connection).applied_migrations()
        consolidated = ("lens", "0078_runtime_connections")
        subscription = ("lens", "0079_tenant_subscription_connections")
        authorization = ("lens", "0080_tenant_subscription_authorization")
        replaced = set(loader.disk_migrations[consolidated].replaces)

        self.assertEqual(loader.graph.leaf_nodes("lens"), [authorization])
        self.assertEqual(len(replaced), 6)
        self.assertTrue(replaced.isdisjoint(loader.disk_migrations))
        self.assertTrue(replaced.issubset(applied))
        self.assertIn(consolidated, loader.applied_migrations)
        self.assertIn(subscription, loader.applied_migrations)
        self.assertIn(authorization, loader.applied_migrations)
        self.assertNotIn(("lens", "0081_runtime_identity"), loader.disk_migrations)
        self.assertNotIn(("lens", "0081_runtime_identity"), applied)


class TenantSubscriptionUpgradeTests(TransactionTestCase):
    """Keep old API columns readable without sharing legacy authorizations."""

    def test_upgrade_keeps_existing_gateway_and_does_not_copy_personal_authorization(self):
        with migration_database() as isolated:
            before = [("lens", "0078_runtime_connections")]
            executor = MigrationExecutor(isolated)
            old = executor.migrate(before).apps
            tenant = old.get_model("accounts", "Tenant").objects.create(name="Tenant", slug="tenant")
            old_connection = old.get_model("lens", "RuntimeConnection")
            old_node = old.get_model("lens", "LensNode")
            personal_id = uuid4()
            node = old_node.objects.create(
                name="Personal node", owner_tenant_id=tenant.pk, acp_subscription_only=True,
                acp_subscription_authorization=personal_id,
            )
            connection_id = old_connection.objects.create(
                name="Gateway", tenant_id=tenant.pk, runtime_id="codex", allow_subscription=True,
            ).pk

            after = [("lens", "0080_tenant_subscription_authorization")]
            current = MigrationExecutor(isolated).migrate(after).apps
            new_connection = current.get_model("lens", "RuntimeConnection")
            new_node = current.get_model("lens", "LensNode")
            self.assertEqual(new_connection.objects.get(pk=connection_id).model_source, "platform_managed")
            self.assertIsNone(new_node.objects.get(pk=node.pk).tenant_acp_subscription_authorization)
            self.assertTrue(old_connection.objects.get(pk=connection_id).allow_subscription)
            self.assertEqual(old_node.objects.get(pk=node.pk).acp_subscription_authorization, personal_id)

            created = new_connection.objects.create(name="New connection", tenant_id=tenant.pk, runtime_id="codex")
            self.assertFalse(old_connection.objects.get(pk=created.pk).allow_subscription)
