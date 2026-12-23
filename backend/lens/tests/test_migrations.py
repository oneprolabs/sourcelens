"""Regression tests for Lens-owned database migrations."""

from importlib import import_module
from types import SimpleNamespace
from unittest.mock import Mock

from django.db import IntegrityError, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import SimpleTestCase, TransactionTestCase
from django.utils import timezone

from tests.migration_database import migration_database


class UnifiedTaskExecutionMigrationTests(TransactionTestCase):
    def test_upgrade_preserves_report_policy_and_existing_occurrences(self):
        """Upgrade real legacy rows before accepting a new backfill occurrence."""

        with migration_database() as connection:
            executor = MigrationExecutor(connection)
            latest = executor.loader.graph.leaf_nodes()
            before = [("lens", "0077_tenant_setting"), *(key for key in latest if key[0] != "lens")]
            old = executor.migrate(before).apps
            tenant = old.get_model("accounts", "Tenant").objects.create(name="Legacy", slug="legacy")
            assistant = old.get_model("lens", "Assistant")
            task = old.get_model("lens", "AutomationTask")
            execution = old.get_model("lens", "AutomationExecution")
            budget = {"execution_budget": {"max_tokens": 30000}}
            quality = assistant.objects.create(tenant=tenant, name="Quality", slug="quality", settings=budget)
            acp = assistant.objects.create(tenant=tenant, name="ACP Reports", slug="reports", use_acp=True)
            standard = assistant.objects.create(
                tenant=tenant, name="Standard", slug="standard", use_acp=True,
                settings={"execution_profile": "standard"},
            )
            schedule = {"frequency": "daily", "mode": "fixed", "time_zone": "UTC", "time": "08:15"}
            quality_task = task.objects.create(
                tenant_id=tenant.pk, assistant_id=quality.pk, name="\t测试质量日报 ", schedule=schedule,
            )
            task.objects.create(tenant_id=tenant.pk, assistant_id=acp.pk, name="Reports", schedule=schedule)
            task.objects.create(tenant_id=tenant.pk, assistant_id=standard.pk, name="Standard task", schedule=schedule)
            slot = timezone.now()
            scheduled = execution.objects.create(task_id=quality_task.pk, kind="scheduled", scheduled_at=slot)
            trial = execution.objects.create(task_id=quality_task.pk, kind="trial")

            apps = MigrationExecutor(connection).migrate(latest).apps
            assistant = apps.get_model("lens", "Assistant")
            execution = apps.get_model("lens", "AutomationExecution")
            self.assertEqual(
                assistant.objects.get(pk=quality.pk).settings, {**budget, "execution_profile": "testplanit_report"},
            )
            self.assertEqual(assistant.objects.get(pk=acp.pk).settings["execution_profile"], "acp_report")
            self.assertEqual(assistant.objects.get(pk=standard.pk).settings["execution_profile"], "standard")
            self.assertEqual(execution.objects.get(pk=scheduled.pk).scheduled_at, slot)
            self.assertIsNone(execution.objects.get(pk=trial.pk).backfill_for)
            execution.objects.create(task_id=quality_task.pk, kind="backfill", backfill_for=slot)
            with self.assertRaisesMessage(IntegrityError, "lens_automation_slot_kind"), transaction.atomic():
                execution.objects.create(task_id=quality_task.pk, kind="backfill")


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
