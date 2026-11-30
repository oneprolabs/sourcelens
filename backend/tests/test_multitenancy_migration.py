"""Verify the multitenancy migration upgrades existing data."""

from unittest.mock import patch

from django.db.migrations.exceptions import NodeNotFoundError
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.recorder import MigrationRecorder
from django.test import TransactionTestCase
from django.utils import timezone

from tests.migration_database import migration_database

FAILOVER = ("lens", "0088_model_failover_state")
ALERT_INBOX = ("lens", "0089_admin_alert_inbox")
FAILOVER_AND_ALERT_INBOX = ("lens", "0088_model_failover_and_alert_inbox")


class MultitenancyMigrationTests(TransactionTestCase):
    """Exercise the migrations with records from before tenancy existed."""

    def test_partially_applied_run_delivery_squash_blocks_migration_planning(self):
        with migration_database() as connection:
            MigrationRecorder(connection).record_applied("lens", "0071_tenantnodepolicy")

            with self.assertRaisesMessage(NodeNotFoundError, "some of the replaced migrations are already applied"):
                MigrationExecutor(connection)

    def test_legacy_records_receive_default_tenant(self):
        with migration_database() as connection:
            executor = MigrationExecutor(connection)
            latest = executor.loader.graph.leaf_nodes()
            before = [("accounts", "0008_agent_token"), ("lens", "0069_evaluation_revisions_and_reliability")]
            executor.migrate(before)
            old_apps = executor.loader.project_state(before).apps
            user = old_apps.get_model("auth", "User").objects.create(username="legacy-admin", is_staff=True)
            group = old_apps.get_model("auth", "Group").objects.create(name="legacy-group")
            assistant = old_apps.get_model("lens", "Assistant").objects.create(name="Legacy", slug="legacy")
            datasource = old_apps.get_model("lens", "DataSource").objects.create(name="Legacy", source_type="git")
            session = old_apps.get_model("lens", "Session").objects.create(assistant=assistant, user=user)
            dataset = old_apps.get_model("lens", "EvaluationDataset").objects.create(name="Legacy", assistant=assistant)

            executor = MigrationExecutor(connection)
            plan = {(migration.app_label, migration.name) for migration, _ in executor.migration_plan(latest)}
            self.assertIn(FAILOVER_AND_ALERT_INBOX, plan)
            self.assertFalse(plan.intersection((FAILOVER, ALERT_INBOX)))
            executor.migrate(latest)
            apps = executor.loader.project_state(latest).apps

            tenant = apps.get_model("accounts", "Tenant").objects.get(slug="default")
            membership = apps.get_model("accounts", "TenantMembership").objects.get(user_id=user.pk)
            self.assertEqual((membership.tenant_id, membership.role), (tenant.pk, "tenant_admin"))
            self.assertEqual(
                apps.get_model("accounts", "Profile").objects.get(user_id=user.pk).platform_role, "super_admin"
            )
            self.assertEqual(
                apps.get_model("accounts", "TenantGroup").objects.get(auth_group_id=group.pk).tenant_id, tenant.pk
            )
            for model, pk in (
                ("Assistant", assistant.pk),
                ("DataSource", datasource.pk),
                ("Session", session.pk),
                ("EvaluationDataset", dataset.pk),
            ):
                self.assertEqual(apps.get_model("lens", model).objects.get(pk=pk).tenant_id, tenant.pk)

    def test_failover_only_database_runs_just_the_original_alert_inbox_migration(self):
        load_disk = MigrationLoader.load_disk

        def load_previous_release(loader):
            load_disk(loader)
            loader.disk_migrations.pop(FAILOVER_AND_ALERT_INBOX)
            loader.disk_migrations.pop(ALERT_INBOX)

        with migration_database() as connection:
            with patch.object(MigrationLoader, "load_disk", load_previous_release):
                executor = MigrationExecutor(connection)
                old_apps = executor.migrate(executor.loader.graph.leaf_nodes()).apps
                config = old_apps.get_model("agentcore_metering", "LLMConfig").objects.create(provider="openai")
                now = timezone.now()
                state = old_apps.get_model("lens", "ModelFailoverState").objects.create(
                    config_id=config.pk, billing_scope="platform", config_revision=now, open_until=now
                )

            executor = MigrationExecutor(connection)
            latest = executor.loader.graph.leaf_nodes()
            plan = [(migration.app_label, migration.name) for migration, _ in executor.migration_plan(latest)]
            self.assertEqual(plan, [ALERT_INBOX])
            apps = executor.migrate(latest).apps
            self.assertEqual(apps.get_model("lens", "ModelFailoverState").objects.get(pk=state.pk).open_until, now)
            self.assertEqual(apps.get_model("lens", "AlertEventRead").objects.count(), 0)

            executor = MigrationExecutor(connection)
            self.assertIn(FAILOVER_AND_ALERT_INBOX, executor.loader.graph.leaf_nodes())
            self.assertEqual(executor.migration_plan(executor.loader.graph.leaf_nodes()), [])

    def test_database_with_both_original_migrations_only_records_the_squash(self):
        load_disk = MigrationLoader.load_disk

        def load_previous_release(loader):
            load_disk(loader)
            loader.disk_migrations.pop(FAILOVER_AND_ALERT_INBOX)

        with migration_database() as connection:
            with patch.object(MigrationLoader, "load_disk", load_previous_release):
                executor = MigrationExecutor(connection)
                executor.migrate(executor.loader.graph.leaf_nodes())

            recorder = MigrationRecorder(connection)
            recorded = recorder.applied_migrations()
            self.assertIn(FAILOVER, recorded)
            self.assertIn(ALERT_INBOX, recorded)
            self.assertNotIn(FAILOVER_AND_ALERT_INBOX, recorded)
            executor = MigrationExecutor(connection)
            latest = executor.loader.graph.leaf_nodes()
            self.assertIn(FAILOVER_AND_ALERT_INBOX, latest)
            self.assertEqual(executor.migration_plan(latest), [])

            executor.migrate(latest)
            self.assertIn(FAILOVER_AND_ALERT_INBOX, recorder.applied_migrations())
