"""Regression coverage for immutable datasource version storage."""

from pathlib import Path
from tempfile import TemporaryDirectory

from django.test import TestCase

from accounts.models import Tenant
from lens.datasource.versions import record_datasource_versions
from lens.models import DataSource


class DatasourceStorageTests(TestCase):
    """A resync must preserve the files earlier versions point to."""

    def test_versions_survive_resync(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            with self.settings(MEDIA_ROOT=str(root / 'media')):
                source = DataSource.objects.create(
                    name='SourceLens', source_type='git'
                )
                item = source.items.create(
                    name='SourceLens', source_type='git',
                    storage_key=f'datasources/{source.uuid}/items/repo',
                )
                live = root / 'media' / item.storage_key
                live.mkdir(parents=True)
                (live / 'README.md').write_text('SourceLens version one')
                first = record_datasource_versions(source)[0]
                (live / 'README.md').write_text('SourceLens version two')
                second = record_datasource_versions(source)[0]
                self.assertNotEqual(first.storage_key, second.storage_key)
                self.assertEqual(
                    (root / 'media' / first.storage_key / 'README.md')
                    .read_text(),
                    'SourceLens version one',
                )
                self.assertFalse((live / 'versions').exists())

    def test_tenant_versions_use_the_database_owner_and_version_uuid(self):
        tenant = Tenant.objects.create(name="Docs tenant", slug="docs-tenant")
        source = DataSource.objects.create(name="Docs", source_type="git", tenant=tenant)
        item = source.items.create(
            name="Docs", source_type="git", storage_key=f"datasources/{source.uuid}/items/repo",
        )
        with TemporaryDirectory() as directory, self.settings(MEDIA_ROOT=directory):
            live = Path(directory) / item.storage_key
            live.mkdir(parents=True)
            (live / "README.md").write_text("tenant contents")
            version = record_datasource_versions(source)[0]

            self.assertEqual(
                version.storage_key,
                f"tenants/{tenant.uuid}/datasources/{source.uuid}/versions/{version.uuid}",
            )
            self.assertEqual((Path(directory) / version.storage_key / "README.md").read_text(), "tenant contents")
