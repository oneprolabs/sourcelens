"""Guard the compressed runtime migration state."""

from django.db import connection
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.recorder import MigrationRecorder
from django.test import TestCase


class RuntimeMigrationStateTests(TestCase):
    """Keep the runtime identity schema represented by one migration."""

    def test_consolidated_migration_replaces_the_unreleased_runtime_chain(self):
        loader = MigrationLoader(connection)
        applied = MigrationRecorder(connection).applied_migrations()
        consolidated = ("lens", "0078_runtime_connections")
        replaced = set(loader.disk_migrations[consolidated].replaces)

        self.assertEqual(loader.graph.leaf_nodes("lens"), [consolidated])
        self.assertEqual(len(replaced), 6)
        self.assertTrue(replaced.isdisjoint(loader.disk_migrations))
        self.assertTrue(replaced.issubset(applied))
        self.assertIn(consolidated, loader.applied_migrations)
        self.assertNotIn(("lens", "0081_runtime_identity"), loader.disk_migrations)
        self.assertNotIn(("lens", "0081_runtime_identity"), applied)
