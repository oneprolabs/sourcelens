"""Verify the multitenancy migration upgrades existing data."""

from importlib import import_module
from uuid import uuid4

from django.db import IntegrityError, transaction
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.recorder import MigrationRecorder
from django.test import TransactionTestCase
from django.utils import timezone

from tests.migration_database import migration_database

MAIN_HEADS = [("accounts", "0008_agent_token"), ("lens", "0069_evaluation_revisions_and_reliability")]
MULTITENANCY_HEADS = [("accounts", "0009_multitenancy"), ("lens", "0070_multitenancy")]


class MultitenancyMigrationTests(TransactionTestCase):
    """Exercise the migrations with records from before tenancy existed."""

    def test_legacy_records_receive_default_tenant(self):
        with migration_database() as connection:
            executor = MigrationExecutor(connection)
            other_heads = [key for key in executor.loader.graph.leaf_nodes() if key[0] not in {"accounts", "lens"}]
            before = MAIN_HEADS + other_heads
            targets = MULTITENANCY_HEADS + other_heads
            executor.migrate(before)
            old_apps = executor.loader.project_state(before).apps
            user = old_apps.get_model("auth", "User").objects.create(username="legacy-admin", is_staff=True)
            token = old_apps.get_model("accounts", "AgentToken").objects.create(
                user=user, token_hash="hash", token_hint="hint"
            )
            node = old_apps.get_model("lens", "LensNode").objects.create(name="Legacy", auth_token_hash="legacy")
            group = old_apps.get_model("auth", "Group").objects.create(name="legacy-group")
            assistant = old_apps.get_model("lens", "Assistant").objects.create(name="Legacy", slug="legacy")
            datasource = old_apps.get_model("lens", "DataSource").objects.create(name="Legacy", source_type="git")
            session = old_apps.get_model("lens", "Session").objects.create(assistant=assistant, user=user)
            dataset = old_apps.get_model("lens", "EvaluationDataset").objects.create(name="Legacy", assistant=assistant)

            executor = MigrationExecutor(connection)
            plan = [(migration.app_label, migration.name) for migration, _ in executor.migration_plan(targets)]
            self.assertEqual(plan, MULTITENANCY_HEADS)
            apps = executor.migrate(targets).apps

            self.assertEqual(apps.get_model("accounts", "AgentToken").objects.get(pk=token.pk).description, "")
            self.assertEqual(apps.get_model("lens", "AlertEventRead").objects.count(), 0)
            config = apps.get_model("agentcore_metering", "LLMConfig").objects.create(provider="openai")
            now = timezone.now()
            failover = apps.get_model("lens", "ModelFailoverState").objects.create(
                config_id=config.pk, billing_scope="platform", config_revision=now, open_until=now
            )
            failover.refresh_from_db()
            self.assertEqual(failover.open_until, now)
            with self.assertRaisesMessage(IntegrityError, "lens_node_protocol_guard"), transaction.atomic():
                apps.get_model("lens", "LensNode").objects.filter(pk=node.pk).update(auth_token_hash="v2$protected")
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

    def test_complete_original_history_only_records_the_squashes(self):
        with migration_database() as connection:
            executor = MigrationExecutor(connection)
            latest = executor.loader.graph.leaf_nodes()
            apps = executor.migrate(latest).apps
            tenant_uuid = uuid4()
            cleanup_model = apps.get_model("lens", "SessionCleanupOperation")
            cleanup = cleanup_model.objects.create(
                session_uuid=uuid4(), lensnode_uuid=uuid4(), tenant_uuid=tenant_uuid
            )

            recorder = MigrationRecorder(connection)
            for app, name in MULTITENANCY_HEADS:
                replaced = import_module(f"{app}.migrations.{name}").Migration.replaces
                self.assertTrue(set(replaced).issubset(recorder.applied_migrations()))
                recorder.record_unapplied(app, name)

            executor = MigrationExecutor(connection)
            self.assertEqual(executor.migration_plan(latest), [])
            executor.migrate(latest)
            self.assertTrue(set(MULTITENANCY_HEADS).issubset(recorder.applied_migrations()))
            self.assertEqual(cleanup_model.objects.get(pk=cleanup.pk).tenant_uuid, tenant_uuid)
