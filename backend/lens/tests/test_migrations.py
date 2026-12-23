"""Regression tests for Lens-owned database migrations."""

from importlib import import_module
from types import SimpleNamespace
from unittest.mock import Mock

from django.db.migrations.executor import MigrationExecutor
from django.test import SimpleTestCase, TransactionTestCase

from tests.migration_database import migration_database


class TaskExecutionDatasourceIndexMigrationTests(TransactionTestCase):
    """Verify the installed PostgreSQL index on databases that missed it."""

    def test_postgresql_upgrade_installs_the_datasource_history_index(self):
        with migration_database() as connection:
            if connection.vendor != "postgresql":
                self.skipTest("Requires a PostgreSQL expression index")

            connection.settings_dict["TEST"] = {**connection.settings_dict["TEST"], "NAME": None}
            executor = MigrationExecutor(connection)
            latest = executor.loader.graph.leaf_nodes()
            # Accounts 0010 depends on the Lens index migration, so both apps must start before it.
            before = [("lens", "0070_multitenancy"), ("accounts", "0009_multitenancy")] + [
                key for key in latest if key[0] not in {"lens", "accounts"}
            ]
            executor.migrate(before)
            with connection.cursor() as cursor:
                cursor.execute("SELECT to_regclass('agentcore_ds_uuid_created_idx')")
                self.assertIsNone(cursor.fetchone()[0], "Index already exists before the upgrade")

            executor = MigrationExecutor(connection)
            self.assertNotIn(("lens", "0071_ensure_datasource_history_index"), executor.loader.applied_migrations)
            executor.migrate(latest)

            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT i.indisvalid,
                           pg_get_indexdef(i.indexrelid, 1, true),
                           pg_get_indexdef(i.indexrelid, 2, true),
                           pg_get_indexdef(i.indexrelid, 3, true),
                           i.indoption[2]
                    FROM pg_index AS i
                    WHERE i.indexrelid = to_regclass('agentcore_ds_uuid_created_idx')
                      AND i.indrelid = to_regclass('agentcore_task_execution')
                    """
                )
                index = cursor.fetchone()
            self.assertIsNotNone(index, "Datasource task history index was not installed")
            valid, module, datasource, timestamp, timestamp_options = index
            self.assertTrue(valid)
            self.assertEqual(module, "module")
            self.assertIn("metadata -> 'datasource_uuid'", datasource)
            self.assertEqual(timestamp, "created_at")
            self.assertTrue(timestamp_options & 1, "The timestamp index key must sort descending")


class TaskExecutionDatasourceIndexBackendTests(SimpleTestCase):
    """Verify the PostgreSQL migration remains a no-op on other databases."""

    def setUp(self):
        self.migration = import_module(
            "lens.migrations.0050_taskexecution_datasource_history_index"
        )

    def test_non_postgresql_database_skips_the_expression_index(self):
        schema_editor = SimpleNamespace(
            connection=SimpleNamespace(
                vendor="sqlite",
                settings_dict={"TEST": {"NAME": ""}},
                in_atomic_block=False,
            ),
            execute=Mock(),
        )

        self.migration.create_datasource_history_index(None, schema_editor)
        self.migration.drop_datasource_history_index(None, schema_editor)

        schema_editor.execute.assert_not_called()
