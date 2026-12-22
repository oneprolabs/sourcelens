"""Guard the compressed runtime migration state."""

from django.db import connection
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.recorder import MigrationRecorder
from django.test import TestCase


class RuntimeMigrationStateTests(TestCase):
    """Keep the runtime identity schema represented by one migration."""

    def test_runtime_migration_is_the_lens_leaf_without_legacy_residue(self):
        loader = MigrationLoader(connection)
        applied = set(MigrationRecorder(connection).migration_qs.values_list("app", "name"))

        self.assertEqual(loader.graph.leaf_nodes("lens"), [("lens", "0083_session_subscription_model_id")])
        self.assertIn(("lens", "0080_runtime_connections"), loader.disk_migrations)
        self.assertIn(("lens", "0081_runtime_model_selection"), loader.disk_migrations)
        self.assertIn(("lens", "0082_session_model_selection"), loader.disk_migrations)
        self.assertIn(("lens", "0083_session_subscription_model_id"), loader.disk_migrations)
        self.assertNotIn(("lens", "0081_runtime_identity"), loader.disk_migrations)
        self.assertIn(("lens", "0080_runtime_connections"), applied)
        self.assertIn(("lens", "0081_runtime_model_selection"), applied)
        self.assertIn(("lens", "0082_session_model_selection"), applied)
        self.assertIn(("lens", "0083_session_subscription_model_id"), applied)
        self.assertNotIn(("lens", "0081_runtime_identity"), applied)
