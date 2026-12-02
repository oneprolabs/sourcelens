"""Regression coverage for catalogs without a LensNode."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

from django.test import SimpleTestCase

from lens.datasource.services import (
    DataSourcePathError,
    list_datasource_files,
)


class DatasourceCatalogTests(SimpleTestCase):
    """Exercise storage catalogs through the file-list service."""

    def setUp(self):
        """Create isolated storage and a datasource with no node."""

        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.storage = Path(self.temp.name)
        self.override = self.settings(MEDIA_ROOT=self.temp.name)
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.items = []
        manager = Mock()
        manager.filter.return_value.order_by.return_value = self.items
        self.datasource = SimpleNamespace(lensnode_id=None, items=manager, uuid="example", tenant_id=None)

    def test_new_datasource_returns_empty_catalog(self):
        """An unsynced datasource needs neither a node nor a directory."""

        result = list_datasource_files(self.datasource)
        self.assertEqual(result["count"], 0)
        self.assertEqual(result["results"], [])

    def test_manifest_filtering_pagination_and_conversion(self):
        """Return actual stored paths and conversion metadata."""

        root = self.storage / "datasources/example/items/one"
        root.mkdir(parents=True)
        self.items.append(SimpleNamespace(
            uuid="one", storage_key="datasources/example/items/one"
        ))
        (root / "manifest.json").write_text(json.dumps({"items": [
            {"local_path": "b.pdf", "status": "skipped"},
            {"local_path": "a.pdf", "status": "synced"},
            {"local_path": "../secret.pdf"},
            {"local_path": "/secret.pdf"},
            {"local_path": "outside.pdf"},
        ]}))
        (root / "outside.pdf").symlink_to(self.storage / "secret.pdf")
        sidecar = root / "b.pdf.sourcelens"
        sidecar.mkdir()
        (sidecar / "meta.json").write_text(json.dumps({
            "conversion": {"status": "success", "generated_at": "today"}
        }))
        result = list_datasource_files(self.datasource, page=2, page_size=1)
        self.assertEqual(result["count"], 2)
        self.assertEqual(result["results"][0]["path"], "b.pdf")
        result = list_datasource_files(
            self.datasource, query="B.PDF", sync_status="synced",
            conversion_status="success",
        )
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["results"][0]["converted_at"], "today")

    def test_hidden_and_macos_artifacts_are_omitted(self):
        """Hidden files and macOS archive artifacts never reach the catalog."""

        root = self.storage / "datasources/example/items/one"
        root.mkdir(parents=True)
        self.items.append(SimpleNamespace(
            uuid="one", storage_key="datasources/example/items/one"
        ))
        (root / "manifest.json").write_text(json.dumps({"items": [
            {"local_path": "keep.txt", "status": "synced"},
            {"local_path": ".DS_Store", "status": "synced"},
            {"local_path": "sub/.hidden.txt", "status": "synced"},
            {"local_path": "__MACOSX/keep.txt", "status": "synced"},
        ]}))
        result = list_datasource_files(self.datasource)
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["results"][0]["path"], "keep.txt")

    def test_catalog_reports_only_sizes_of_available_source_files(self):
        """Expose original bytes for browsed and matched files, including zero."""

        root = self.storage / "datasources/example/items/one"
        root.mkdir(parents=True)
        self.items.append(SimpleNamespace(
            uuid="one", storage_key="datasources/example/items/one"
        ))
        (root / "docs").mkdir()
        (root / "docs/empty.md").touch()
        (root / "docs/readme.md").write_bytes(b"source")
        (root / "docs/not-a-file.md").mkdir()
        (self.storage / "outside.md").write_bytes(b"outside data")
        (root / "docs/linked.md").symlink_to(self.storage / "outside.md")
        (root / "manifest.json").write_text(json.dumps({"items": [
            {"local_path": f"docs/{name}.md", "metadata": {"size": 99}}
            for name in ("empty", "readme", "missing", "not-a-file", "linked")
        ]}))

        result = list_datasource_files(self.datasource)
        self.assertNotIn("byte_size", result["results"][0])
        page = list_datasource_files(self.datasource, directory="docs", page_size=1)
        self.assertEqual(page["count"], 4)
        self.assertEqual(page["results"][0]["byte_size"], 0)
        found = list_datasource_files(self.datasource, query=".md")
        self.assertEqual(
            {entry["name"]: entry.get("byte_size") for entry in found["results"]},
            {"empty.md": 0, "readme.md": 6, "missing.md": None, "not-a-file.md": None},
        )

    def test_catalog_sizes_are_resolved_in_each_item_root(self):
        """Files with the same name under different items retain their sizes."""

        for item_id, data in (("one", b""), ("two", b"second")):
            key = f"datasources/example/items/{item_id}"
            root = self.storage / key
            root.mkdir(parents=True)
            self.items.append(SimpleNamespace(uuid=item_id, storage_key=key))
            (root / "report.md").write_bytes(data)
            (root / "manifest.json").write_text(json.dumps({"items": [{"file": "report.md"}]}))

        found = list_datasource_files(self.datasource, query="report.md")
        self.assertEqual(
            {entry["path"]: entry["byte_size"] for entry in found["results"]},
            {"one/report.md": 0, "two/report.md": 6},
        )

    def test_directory_browsing_lists_immediate_children(self):
        """Browsing returns one directory level with directories first."""

        root = self.storage / "datasources/example/items/one"
        root.mkdir(parents=True)
        self.items.append(SimpleNamespace(
            uuid="one", storage_key="datasources/example/items/one"
        ))
        (root / "manifest.json").write_text(json.dumps({"items": [
            {"local_path": "docs/a.md", "status": "synced"},
            {"local_path": "docs/b.md", "status": "synced"},
            {"local_path": "root.md", "status": "synced"},
        ]}))
        result = list_datasource_files(self.datasource)
        self.assertEqual(
            [entry["path"] for entry in result["results"]],
            ["docs", "root.md"],
        )
        self.assertEqual(result["results"][0]["type"], "directory")
        children = list_datasource_files(self.datasource, directory="docs")
        self.assertEqual(
            [entry["path"] for entry in children["results"]],
            ["docs/a.md", "docs/b.md"],
        )

    def test_storage_key_cannot_escape_storage(self):
        """Reject malformed keys instead of listing another directory."""

        self.items.append(SimpleNamespace(uuid="one", storage_key="../other"))
        with self.assertRaises(DataSourcePathError):
            list_datasource_files(self.datasource)

    def test_catalog_rejects_a_stored_key_for_another_tenant(self):
        self.datasource.tenant_id = uuid4()
        self.datasource.uuid = uuid4()
        key = f"tenants/{uuid4()}/datasources/{self.datasource.uuid}/items/one"
        (self.storage / key).mkdir(parents=True)
        self.items.append(SimpleNamespace(uuid="one", storage_key=key))
        with self.assertRaisesMessage(DataSourcePathError, "DATASOURCE_STORAGE_PATH_INVALID"):
            list_datasource_files(self.datasource)
