import base64
import hashlib
import io
import json
import os
import subprocess
import tarfile
import zipfile
from concurrent.futures import ThreadPoolExecutor as RealThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread

import httpx
import pytest

from lensnode.datasource_manifest import MARKER_FILE, SyncResult, build_manifest
from lensnode.datasource_sync import (
    DataSourceSyncError,
    _cleanup_removed_git_repositories,
    datasource_sync_workers,
    inspect_datasource_path,
    _default_git_branch,
    _export_feishu_document,
    _export_filename,
    _feishu_folder_token,
    _feishu_export_extension,
    _feishu_export_type,
    _discover_git_organization,
    _is_feishu_exportable_type,
    _feishu_item_unchanged,
    _feishu_target_file_path,
    _git_remote_branches,
    _git_auth_environment,
    _git_error_detail,
    _run_git,
    _validate_git_tree_size,
    _http_json,
    _manifest_item_to_sync_item,
    list_datasource_files,
    _poll_feishu_export_task,
    _raise_feishu_business_error,
    _resolve_git_repository_target,
    repo_target_subdir,
    _sync_git,
    _sync_git_submodules,
    _sync_feishu_folder,
    sync_datasource,
    delete_datasource_upload,
    upload_managed_workspace,
)
from lensnode.datasource_sync import (
    append_managed_upload_chunk,
    cleanup_managed_upload,
    find_duplicate_upload,
    prepare_managed_upload,
    read_upload_index,
)
from lensnode.path_rules import source_sha256
from lensnode.path_rules import stable_suffix


def source_sha256_bytes(content):
    """Return the sha256 hex digest for in-memory bytes."""

    return hashlib.sha256(content).hexdigest()


def test_datasource_sync_workers_defaults_to_four():
    """Datasource sync workers default to four and accept command override."""

    assert datasource_sync_workers({}) == 4
    assert datasource_sync_workers({"max_workers": "8"}) == 8
    assert datasource_sync_workers({"max_workers": "invalid"}) == 4


def test_git_collection_path_accepts_non_git_parent_directory(tmp_path):
    """Multi-repository checks treat the datasource root as a container."""

    target = tmp_path / "collection"
    (target / "group" / "repo").mkdir(parents=True)

    result = inspect_datasource_path(
        {
            "source_type": "git",
            "target_path": str(target),
            "config": {
                "repositories": [
                    {
                        "repo_url": "https://git.example.com/group/a.git",
                        "target_subdir": "group/a",
                    },
                    {
                        "repo_url": "https://git.example.com/group/b.git",
                        "target_subdir": "group/b",
                    },
                ]
            },
        },
        workspace_path=tmp_path,
    )

    assert result["status"] == "available"
    assert result["message_code"] == "merge"
    assert result["is_git_repo"] is False


def test_git_collection_path_rejects_repository_as_parent(tmp_path):
    """A multi-repository root cannot also be a standalone repository."""

    target = tmp_path / "collection"
    (target / ".git").mkdir(parents=True)

    result = inspect_datasource_path(
        {
            "source_type": "git",
            "target_path": str(target),
            "config": {
                "repositories": [
                    {"target_subdir": "group/a"},
                    {"target_subdir": "group/b"},
                ]
            },
        },
        workspace_path=tmp_path,
    )

    assert result["status"] == "blocked"
    assert result["message_code"] == "git_layout_migration_required"


def test_single_git_collection_path_rejects_unknown_non_empty_root(tmp_path):
    """Direct single-repository sync never overwrites unrelated files."""

    target = tmp_path / "collection"
    target.mkdir()
    (target / "unrelated.txt").write_text("keep", encoding="utf-8")

    result = inspect_datasource_path(
        {
            "source_type": "git",
            "datasource_uuid": "datasource-1",
            "target_path": str(target),
            "config": {
                "repositories": [
                    {
                        "repo_url": "https://git.example.com/group/repo.git",
                        "target_subdir": "group/repo",
                    }
                ]
            },
        },
        workspace_path=tmp_path,
    )

    assert result["status"] == "blocked"
    assert result["message_code"] == "not_git_repo"


def test_single_git_path_rejects_unrelated_existing_repository(
    tmp_path,
    monkeypatch,
):
    """A single repository target must match the configured remote."""

    target = tmp_path / "repository"
    (target / ".git").mkdir(parents=True)
    monkeypatch.setattr(
        "lensnode.datasource_sync._git_output",
        lambda *args, **kwargs: "https://git.example.com/other/repo.git",
    )

    result = inspect_datasource_path(
        {
            "source_type": "git",
            "target_path": str(target),
            "config": {
                "repositories": [
                    {
                        "repo_url": "https://git.example.com/group/repo.git",
                        "target_subdir": "group/repo",
                    }
                ]
            },
        },
        workspace_path=tmp_path,
    )

    assert result["status"] == "blocked"
    assert result["message_code"] == "remote_mismatch"


def test_single_git_collection_path_checks_existing_canonical_child(
    tmp_path,
    monkeypatch,
):
    """An existing one-repository child layout remains editable."""

    target = tmp_path / "collection"
    repository = target / "group" / "repo"
    (repository / ".git").mkdir(parents=True)
    monkeypatch.setattr(
        "lensnode.datasource_sync._git_output",
        lambda *args, **kwargs: "https://git.example.com/group/repo.git",
    )

    result = inspect_datasource_path(
        {
            "source_type": "git",
            "datasource_uuid": "datasource-1",
            "target_path": str(target),
            "config": {
                "repositories": [
                    {
                        "repo_url": "https://git.example.com/group/repo.git",
                        "target_subdir": "group/repo",
                    }
                ]
            },
        },
        workspace_path=tmp_path,
    )

    assert result["status"] == "available"
    assert result["message_code"] == "git_update"
    assert result["path"] == str(repository.resolve())


def test_list_datasource_files_returns_safe_paginated_manifest_items(tmp_path):
    """Datasource file catalogs expose relative paths, never workspace paths."""

    target = tmp_path / "catalog"
    target.mkdir()
    (target / ".sourcelens-datasource.json").write_text(
        json.dumps({"datasource_uuid": "datasource-1"}),
        encoding="utf-8",
    )
    (target / "report.pdf").write_bytes(b"pdf")
    sidecar = target / "report.pdf.sourcelens"
    sidecar.mkdir()
    (sidecar / "meta.json").write_text(
        json.dumps(
            {
                "conversion": {
                    "status": "success",
                    "generated_at": "2026-09-09T00:00:00Z",
                }
            }
        ),
        encoding="utf-8",
    )
    (target / "manifest.json").write_text(
        json.dumps(
            {
                "items": [
                    {
                        "source_id": "feishu:token:doc_one",
                        "local_path": "report.pdf",
                        "name": "Report",
                        "file_extension": "pdf",
                        "status": "synced",
                        "metadata": {"modified_time": "2026-09-08T00:00:00Z"},
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    result = list_datasource_files(
        {
            "datasource_uuid": "datasource-1",
            "target_path": str(target),
            "page": 1,
            "page_size": 20,
        },
        workspace_path=tmp_path,
    )

    assert result["count"] == 1
    assert result["results"] == [
        {
            "type": "file",
            "path": "report.pdf",
            "name": "Report",
            "extension": "pdf",
            "byte_size": 3,
            "sync_status": "synced",
            "conversion_status": "success",
            "source_updated_at": "2026-09-08T00:00:00Z",
            "converted_at": "2026-09-09T00:00:00Z",
            "conversion_error": "",
        }
    ]


def test_list_datasource_files_lists_managed_workspace_files(tmp_path):
    """Managed workspaces list source files without exposing sidecar content."""

    target = tmp_path / "managed"
    target.mkdir()
    (target / "notes.txt").write_text("notes", encoding="utf-8")
    sidecar = target / "notes.txt.sourcelens"
    sidecar.mkdir()
    (sidecar / "content.md").write_text("derived", encoding="utf-8")

    result = list_datasource_files(
        {
            "datasource_uuid": "datasource-1",
            "source_type": "managed_workspace",
            "target_path": str(target),
        },
        workspace_path=tmp_path,
    )

    assert result["count"] == 1
    assert result["results"][0]["path"] == "notes.txt"
    assert result["results"][0]["byte_size"] == 5
    assert result["results"][0]["conversion_status"] == "not_converted"


def test_list_datasource_files_hides_hidden_and_macos_artifacts(tmp_path):
    """Hidden files and macOS archive artifacts never reach the catalog."""

    target = tmp_path / "managed"
    target.mkdir()
    (target / "notes.txt").write_text("notes", encoding="utf-8")
    (target / "sub").mkdir()
    (target / "sub" / "keep.txt").write_text("keep", encoding="utf-8")
    (target / ".DS_Store").write_bytes(b"junk")
    (target / "sub" / ".hidden.txt").write_text("hidden", encoding="utf-8")
    macosx = target / "__MACOSX" / "notes.txt"
    macosx.parent.mkdir()
    macosx.write_bytes(b"junk")

    result = list_datasource_files(
        {
            "datasource_uuid": "datasource-1",
            "source_type": "managed_workspace",
            "target_path": str(target),
        },
        workspace_path=tmp_path,
    )

    assert [entry["path"] for entry in result["results"]] == [
        "sub",
        "notes.txt",
    ]
    assert result["results"][0]["type"] == "directory"


def test_list_datasource_files_lists_one_directory_level(tmp_path):
    """Browsing a directory returns immediate children with dirs first."""

    target = tmp_path / "managed"
    target.mkdir()
    (target / "root.txt").write_text("root", encoding="utf-8")
    sub = target / "sub"
    sub.mkdir()
    (sub / "keep.txt").write_text("keep", encoding="utf-8")
    (sub / "nested").mkdir()
    (sub / "nested" / "deep.txt").write_text("deep", encoding="utf-8")

    root = list_datasource_files(
        {
            "datasource_uuid": "datasource-1",
            "source_type": "managed_workspace",
            "target_path": str(target),
        },
        workspace_path=tmp_path,
    )
    assert [entry["path"] for entry in root["results"]] == [
        "sub",
        "root.txt",
    ]

    children = list_datasource_files(
        {
            "datasource_uuid": "datasource-1",
            "source_type": "managed_workspace",
            "target_path": str(target),
            "directory": "sub",
        },
        workspace_path=tmp_path,
    )
    assert [entry["path"] for entry in children["results"]] == [
        "sub/nested",
        "sub/keep.txt",
    ]
    assert children["results"][0]["type"] == "directory"
    assert children["results"][1]["type"] == "file"


def test_list_datasource_files_lists_manifest_directory_children(tmp_path):
    """Manifest-backed datasources browse one directory level at a time."""

    target = tmp_path / "catalog"
    target.mkdir()
    (target / ".sourcelens-datasource.json").write_text(
        json.dumps({"datasource_uuid": "datasource-1"}),
        encoding="utf-8",
    )
    (target / "docs").mkdir()
    (target / "docs/a.md").touch()
    (target / "manifest.json").write_text(
        json.dumps(
            {
                "items": [
                    {"local_path": "docs/a.md", "status": "synced"},
                    {"local_path": "docs/b.md", "status": "synced"},
                    {"local_path": "root.md", "status": "synced"},
                ]
            }
        ),
        encoding="utf-8",
    )

    root = list_datasource_files(
        {
            "datasource_uuid": "datasource-1",
            "target_path": str(target),
        },
        workspace_path=tmp_path,
    )
    assert [entry["path"] for entry in root["results"]] == [
        "docs",
        "root.md",
    ]
    assert all("byte_size" not in entry for entry in root["results"])

    children = list_datasource_files(
        {
            "datasource_uuid": "datasource-1",
            "target_path": str(target),
            "directory": "docs",
        },
        workspace_path=tmp_path,
    )
    assert [entry["path"] for entry in children["results"]] == [
        "docs/a.md",
        "docs/b.md",
    ]
    assert children["results"][0]["byte_size"] == 0
    assert "byte_size" not in children["results"][1]

    matches = list_datasource_files(
        {"datasource_uuid": "datasource-1", "target_path": str(target), "query": "a.md"},
        workspace_path=tmp_path,
    )
    assert matches["results"][0]["byte_size"] == 0


def test_list_datasource_files_normalizes_unchanged_sync_status(tmp_path):
    """A current file remains visible through the public synced filter."""

    target = tmp_path / "catalog"
    target.mkdir()
    (target / ".sourcelens-datasource.json").write_text(
        json.dumps({"datasource_uuid": "datasource-1"}),
        encoding="utf-8",
    )
    (target / "report.txt").write_text("report", encoding="utf-8")
    (target / "manifest.json").write_text(
        json.dumps(
            {
                "items": [
                    {"local_path": "report.txt", "status": "skipped"}
                ]
            }
        ),
        encoding="utf-8",
    )

    result = list_datasource_files(
        {
            "datasource_uuid": "datasource-1",
            "target_path": str(target),
            "sync_status": "synced",
        },
        workspace_path=tmp_path,
    )

    assert result["results"][0]["sync_status"] == "synced"


def test_list_datasource_files_skips_unsafe_manifest_paths(tmp_path):
    """A corrupt manifest entry cannot break or escape the file catalog."""

    target = tmp_path / "catalog"
    target.mkdir()
    (target / ".sourcelens-datasource.json").write_text(
        json.dumps({"datasource_uuid": "datasource-1"}),
        encoding="utf-8",
    )
    (target / "manifest.json").write_text(
        json.dumps(
            {
                "items": [
                    {"local_path": "../outside.txt", "status": "synced"}
                ]
            }
        ),
        encoding="utf-8",
    )

    result = list_datasource_files(
        {
            "datasource_uuid": "datasource-1",
            "target_path": str(target),
            "conversion_status": "success",
        },
        workspace_path=tmp_path,
    )

    assert result["count"] == 0
    assert result["results"] == []


def test_manifest_normalization_preserves_missing_scan_count(tmp_path):
    """A deferred deletion survives the top-level manifest rewrite."""

    item = _manifest_item_to_sync_item(
        {
            "local_path": "missing.docx",
            "status": "missing",
            "missing_scans": 1,
        },
        tmp_path,
    )

    manifest = build_manifest({}, SyncResult(items=[item]))

    assert manifest["items"][0]["missing_scans"] == 1


def test_managed_workspace_path_must_exist(tmp_path):
    """Managed workspace inspection never offers to create missing paths."""

    result = inspect_datasource_path(
        {
            "source_type": "managed_workspace",
            "target_path": str(tmp_path / "missing"),
        },
        workspace_path=tmp_path,
    )

    assert result["status"] == "blocked"
    assert result["message_code"] == "managed_workspace_missing"
    assert result["will_create"] is False


def test_managed_workspace_accepts_non_git_directory(tmp_path):
    """Managed workspace inspection accepts externally populated content."""

    target = tmp_path / "restored"
    target.mkdir()
    (target / "snapshot.txt").write_text("external data")

    result = inspect_datasource_path(
        {
            "source_type": "managed_workspace",
            "target_path": str(target),
        },
        workspace_path=tmp_path,
    )

    assert result["status"] == "available"
    assert result["message_code"] == "managed_workspace_available"
    assert result["exists"] is True
    assert result["is_directory"] is True


def test_managed_workspace_rejects_symlink_outside_workspace(tmp_path):
    """Managed workspace inspection resolves symlinks before validation."""

    outside = tmp_path.parent / f"{tmp_path.name}-outside"
    outside.mkdir()
    target = tmp_path / "outside-link"
    target.symlink_to(outside, target_is_directory=True)

    with pytest.raises(
        DataSourceSyncError,
        match="LENS_SOURCE_TARGET_PATH_INVALID",
    ):
        inspect_datasource_path(
            {
                "source_type": "managed_workspace",
                "target_path": str(target),
            },
            workspace_path=tmp_path,
        )


def test_managed_workspace_upload_extracts_archive_into_named_directory(
    tmp_path,
    monkeypatch,
):
    """Archive uploads are extracted into a directory named after the file."""

    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as package:
        package.writestr("nested/guide.pdf", b"pdf")
    monkeypatch.setattr(
        "lensnode.datasource_sync.convert_managed_workspace",
        lambda command, workspace_path: {
            "status": "success",
            "conversion_summary": {"converted": 1},
        },
    )

    result = upload_managed_workspace(
        {
            "datasource_uuid": "uuid-1",
            "filename": "package.zip",
            "content_base64": base64.b64encode(archive.getvalue()).decode(),
        },
        workspace_path=tmp_path,
    )

    root = tmp_path / "datasources" / "uuid-1"
    assert result["uploaded"] == "package.zip"
    assert not (root / "package.zip").exists()
    assert (root / "package" / "nested" / "guide.pdf").read_bytes() == b"pdf"


def _strip_zip_utf8_flag(data):
    """Clear the ZIP UTF-8 flag to mimic macOS Finder archives."""

    result = bytearray(data)
    for signature, offset in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        start = 0
        while True:
            index = result.find(signature, start)
            if index < 0:
                break
            position = index + offset
            flags = int.from_bytes(result[position : position + 2], "little")
            result[position : position + 2] = (flags & ~0x800).to_bytes(
                2, "little"
            )
            start = position + 2
    return bytes(result)


def test_managed_workspace_upload_recovers_zip_name_encoding(
    tmp_path,
    monkeypatch,
):
    """UTF-8 ZIP names without the flag bit are not left as mojibake."""

    monkeypatch.setattr(
        "lensnode.datasource_sync.convert_managed_workspace",
        lambda command, workspace_path: {"status": "success"},
    )
    name = "贵州茅台 2025 年年度报告.pdf"
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as package:
        package.writestr(name, b"pdf")
    payload = _strip_zip_utf8_flag(archive.getvalue())

    upload_managed_workspace(
        {
            "datasource_uuid": "uuid-1",
            "filename": "package.zip",
            "content_base64": base64.b64encode(payload).decode(),
        },
        workspace_path=tmp_path,
    )

    root = tmp_path / "datasources" / "uuid-1"
    assert (root / "package" / name).read_bytes() == b"pdf"


def test_managed_workspace_upload_skips_zip_symlink_members(
    tmp_path,
    monkeypatch,
):
    """Symlink entries are skipped instead of failing the whole archive."""

    monkeypatch.setattr(
        "lensnode.datasource_sync.convert_managed_workspace",
        lambda command, workspace_path: {"status": "success"},
    )
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as package:
        package.writestr("real.txt", b"data")
        link = zipfile.ZipInfo("link.txt")
        link.external_attr = 0o120777 << 16
        package.writestr(link, "real.txt")

    upload_managed_workspace(
        {
            "datasource_uuid": "uuid-1",
            "filename": "package.zip",
            "content_base64": base64.b64encode(archive.getvalue()).decode(),
        },
        workspace_path=tmp_path,
    )

    root = tmp_path / "datasources" / "uuid-1" / "package"
    assert (root / "real.txt").read_bytes() == b"data"
    assert not (root / "link.txt").exists()


def test_managed_workspace_upload_skips_tar_symlink_members(
    tmp_path,
    monkeypatch,
):
    """Symlink entries in a tar archive are skipped, not fatal."""

    monkeypatch.setattr(
        "lensnode.datasource_sync.convert_managed_workspace",
        lambda command, workspace_path: {"status": "success"},
    )
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w") as package:
        payload = b"data"
        entry = tarfile.TarInfo("real.txt")
        entry.size = len(payload)
        package.addfile(entry, io.BytesIO(payload))
        link = tarfile.TarInfo("link.txt")
        link.type = tarfile.SYMTYPE
        link.linkname = "real.txt"
        package.addfile(link)

    upload_managed_workspace(
        {
            "datasource_uuid": "uuid-1",
            "filename": "package.tar",
            "content_base64": base64.b64encode(archive.getvalue()).decode(),
        },
        workspace_path=tmp_path,
    )

    root = tmp_path / "datasources" / "uuid-1" / "package"
    assert (root / "real.txt").read_bytes() == b"data"
    assert not (root / "link.txt").exists()


def test_managed_workspace_upload_stores_single_document(tmp_path, monkeypatch):
    """A lone document is stored directly under the datasource root."""

    monkeypatch.setattr(
        "lensnode.datasource_sync.convert_managed_workspace",
        lambda command, workspace_path: {"status": "success"},
    )

    result = upload_managed_workspace(
        {
            "datasource_uuid": "uuid-1",
            "filename": "report.pdf",
            "content_base64": base64.b64encode(b"%PDF-1.4").decode(),
        },
        workspace_path=tmp_path,
    )

    root = tmp_path / "datasources" / "uuid-1"
    assert result["uploaded"] == "report.pdf"
    assert (root / "report.pdf").read_bytes() == b"%PDF-1.4"


def test_managed_workspace_upload_reports_storage_usage(tmp_path, monkeypatch):
    """A finished upload reports the measured datasource storage usage."""

    monkeypatch.setattr(
        "lensnode.datasource_sync.convert_managed_workspace",
        lambda command, workspace_path: {"status": "success"},
    )
    content = b"%PDF-1.4 storage"

    result = upload_managed_workspace(
        {
            "datasource_uuid": "uuid-1",
            "filename": "report.pdf",
            "content_base64": base64.b64encode(content).decode(),
        },
        workspace_path=tmp_path,
    )

    usage = result["storage_usage"]
    assert usage["status"] == "complete"
    assert usage["raw_bytes"] >= len(content)
    assert usage["total_bytes"] >= len(content)


def test_managed_workspace_upload_records_source_metadata(tmp_path):
    """Every uploaded file gets a sidecar even without a converter."""

    content = b"legacy binary"
    upload_managed_workspace(
        {
            "datasource_uuid": "uuid-1",
            "filename": "legacy.doc",
            "content_base64": base64.b64encode(content).decode(),
        },
        workspace_path=tmp_path,
    )

    root = tmp_path / "datasources" / "uuid-1"
    stored = root / "legacy.doc"
    meta = json.loads(
        (root / "legacy.doc.sourcelens" / "meta.json").read_text(
            encoding="utf-8"
        )
    )
    assert meta["source"]["name"] == "legacy.doc"
    assert meta["source"]["size"] == len(content)
    assert meta["source"]["sha256"] == source_sha256(stored)
    assert meta["conversion"]["status"] == "not_converted"


def test_managed_workspace_upload_rejects_archive_path_traversal(tmp_path):
    """Managed uploads reject archive members escaping the workspace."""

    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as package:
        package.writestr("../outside.txt", b"unsafe")

    with pytest.raises(
        DataSourceSyncError,
        match="DATASOURCE_UPLOAD_ARCHIVE_PATH_INVALID",
    ):
        upload_managed_workspace(
            {
                "datasource_uuid": "uuid-1",
                "filename": "package.zip",
                "content_base64": base64.b64encode(
                    archive.getvalue()
                ).decode(),
            },
            workspace_path=tmp_path,
        )
    assert not (tmp_path / "outside.txt").exists()


def test_managed_workspace_upload_replaces_previous_archive_dataset(tmp_path):
    """Replacement archive uploads remove stale files and keep the rest."""

    def archive_bytes(entries):
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as package:
            for name, content in entries.items():
                package.writestr(name, content)
        return base64.b64encode(archive.getvalue()).decode()

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(
        "lensnode.datasource_sync.convert_managed_workspace",
        lambda command, workspace_path: {
            "status": "success",
            "conversion_summary": {"converted": 0},
        },
    )
    try:
        upload_managed_workspace(
            {
                "datasource_uuid": "uuid-1",
                "filename": "package.zip",
                "content_base64": archive_bytes(
                    {"old.txt": b"old", "same.txt": b"before"}
                ),
            },
            workspace_path=tmp_path,
        )
        upload_managed_workspace(
            {
                "datasource_uuid": "uuid-1",
                "filename": "package.zip",
                "content_base64": archive_bytes(
                    {"new.txt": b"new", "same.txt": b"after"}
                ),
            },
            workspace_path=tmp_path,
        )
    finally:
        monkeypatch.undo()

    root = tmp_path / "datasources" / "uuid-1" / "package"
    assert not (root / "old.txt").exists()
    assert (root / "new.txt").read_bytes() == b"new"
    assert (root / "same.txt").read_bytes() == b"after"


def test_managed_workspace_upload_replaces_archive_in_place(tmp_path):
    """Re-uploading an archive replaces the previous extracted directory."""

    def archive_bytes(entries):
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as package:
            for name, content in entries.items():
                package.writestr(name, content)
        return base64.b64encode(archive.getvalue()).decode()

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(
        "lensnode.datasource_sync.convert_managed_workspace",
        lambda command, workspace_path: {"status": "success"},
    )
    try:
        upload_managed_workspace(
            {
                "datasource_uuid": "uuid-1",
                "filename": "package.zip",
                "upload_version": 1,
                "content_base64": archive_bytes({"old.txt": b"old"}),
            },
            workspace_path=tmp_path,
        )
        upload_managed_workspace(
            {
                "datasource_uuid": "uuid-1",
                "filename": "package.zip",
                "upload_version": 2,
                "content_base64": archive_bytes({"new.txt": b"new"}),
            },
            workspace_path=tmp_path,
        )
    finally:
        monkeypatch.undo()

    root = tmp_path / "datasources" / "uuid-1"
    assert not (root / "package.v2").exists()
    assert not (root / "package" / "old.txt").exists()
    assert (root / "package" / "new.txt").read_bytes() == b"new"


def test_delete_datasource_upload_removes_file_and_metadata(tmp_path):
    """Deleting a plain upload removes the file and its sidecar."""

    root = tmp_path / "datasources" / "uuid-1"
    root.mkdir(parents=True)
    (root / "report.pdf").write_bytes(b"pdf")
    sidecar = root / "report.pdf.sourcelens"
    sidecar.mkdir()
    (sidecar / "meta.json").write_text("{}", encoding="utf-8")

    result = delete_datasource_upload(
        {"datasource_uuid": "uuid-1", "filename": "report.pdf"},
        workspace_path=tmp_path,
    )

    assert result["deleted"] == "report.pdf"
    assert not (root / "report.pdf").exists()
    assert not sidecar.exists()


def test_delete_datasource_upload_removes_archive_directory(tmp_path):
    """Deleting an archive upload removes its extracted directory."""

    root = tmp_path / "datasources" / "uuid-1"
    (root / "package" / "nested").mkdir(parents=True)
    (root / "package" / "nested" / "guide.pdf").write_bytes(b"pdf")

    result = delete_datasource_upload(
        {"datasource_uuid": "uuid-1", "filename": "package.zip"},
        workspace_path=tmp_path,
    )

    assert result["deleted"] == "package"
    assert not (root / "package").exists()


def test_delete_datasource_upload_ignores_same_stem_directory(tmp_path):
    """Deleting a plain file never removes a directory with its stem."""

    root = tmp_path / "datasources" / "uuid-1"
    (root / "report").mkdir(parents=True)
    (root / "report" / "keep.txt").write_bytes(b"keep")
    (root / "report.pdf").write_bytes(b"pdf")

    result = delete_datasource_upload(
        {"datasource_uuid": "uuid-1", "filename": "report.pdf"},
        workspace_path=tmp_path,
    )

    assert result["deleted"] == "report.pdf"
    assert not (root / "report.pdf").exists()
    assert (root / "report" / "keep.txt").read_bytes() == b"keep"


def test_delete_datasource_upload_removes_all_archive_versions(tmp_path):
    """Deleting a versioned archive upload removes every version."""

    root = tmp_path / "datasources" / "uuid-1"
    for name in ("package", "package.v2"):
        (root / name).mkdir(parents=True)
        (root / name / "data.txt").write_bytes(name.encode())

    result = delete_datasource_upload(
        {
            "datasource_uuid": "uuid-1",
            "filename": "package.zip",
            "upload_version": 2,
        },
        workspace_path=tmp_path,
    )

    assert result["deleted"]
    assert not (root / "package").exists()
    assert not (root / "package.v2").exists()


def test_anonymous_git_disables_ambient_credentials_and_prompts(monkeypatch):
    """Anonymous sync cannot inherit a host credential helper or auth header."""

    monkeypatch.setenv("GIT_CONFIG_PARAMETERS", "'http.extraHeader=Authorization: test'")
    environment = _git_auth_environment({"auth_scheme": "none"})
    assert environment["GIT_TERMINAL_PROMPT"] == "0"
    assert environment["GIT_CONFIG_GLOBAL"] == os.devnull
    assert "GIT_CONFIG_PARAMETERS" not in environment
    assert environment["GIT_CONFIG_KEY_0"] == "credential.helper"
    assert environment["GIT_CONFIG_VALUE_0"] == ""
    assert environment["GIT_CONFIG_KEY_1"] == "http.extraHeader"
    assert environment["GIT_CONFIG_VALUE_1"] == ""


def test_anonymous_git_does_not_send_netrc_credentials(tmp_path, monkeypatch):
    """An HTTP challenge must not use credentials from the user's netrc."""

    (tmp_path / ".netrc").write_text("machine 127.0.0.1 login unrelated password test-secret\n")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    authorization = []

    class Handler(BaseHTTPRequestHandler):
        """Challenge Git without serving repository data."""

        def do_GET(self):
            """Record whether Git authenticated with the host's credentials."""

            authorization.append(self.headers.get("Authorization"))
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="test"')
            self.end_headers()

        def log_message(self, *args):
            """Suppress HTTP server diagnostics for this fixture."""

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        subprocess.run(
            ["git", "ls-remote", f"http://127.0.0.1:{server.server_port}/repo.git"],
            env=_git_auth_environment({"auth_scheme": "none"}),
            capture_output=True,
            timeout=10,
            check=False,
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    assert authorization
    assert not any(authorization)


def test_git_auth_environment_keeps_token_out_of_repository_url():
    """Git credentials are supplied through ephemeral process config."""

    environment = _git_auth_environment(
        {
            "auth_scheme": "token",
            "access_token": "ghp_example",
        }
    )

    assert environment["GIT_TERMINAL_PROMPT"] == "0"
    assert environment["GIT_CONFIG_KEY_0"] == "http.extraHeader"
    assert "ghp_example" not in environment["GIT_CONFIG_VALUE_0"]
    assert "Basic" in environment["GIT_CONFIG_VALUE_0"]


def test_git_error_detail_redacts_url_credentials():
    """Git diagnostics must not return credentials to task history."""

    class Failure:
        stderr = (
            "fatal: unable to access "
            "'https://oauth2:secret@github.com/repo'"
        )
        stdout = ""

    assert "secret" not in _git_error_detail(Failure())
    assert "https://***@github.com/repo" in _git_error_detail(Failure())


def test_run_git_honors_cancellation_before_start():
    """Cancelled datasource work must not start a Git subprocess."""

    cancel_event = Event()
    cancel_event.set()

    with pytest.raises(DataSourceSyncError, match="LENS_SOURCE_SYNC_CANCELLED"):
        _run_git(["--version"], cancel_event=cancel_event)


def test_validate_git_tree_size_enforces_file_ceiling(tmp_path, monkeypatch):
    """Git repositories must stay within the LensNode resource budget."""

    target = tmp_path / "repo"
    target.mkdir()
    (target / "one.txt").write_text("content", encoding="utf-8")
    monkeypatch.setattr("lensnode.datasource_sync.GIT_MAX_FILES", 0)

    with pytest.raises(
        DataSourceSyncError,
        match="LENS_SOURCE_RESOURCE_LIMIT_EXCEEDED",
    ):
        _validate_git_tree_size(target)


def test_validate_git_tree_size_ignores_generated_paths(tmp_path):
    """Git metadata must not count against the resource budget."""

    target = tmp_path / "repo"
    (target / ".git" / "objects" / "pack").mkdir(parents=True)
    (target / ".git" / "objects" / "pack" / "pack.pack").write_bytes(
        b"x" * 4096
    )
    (target / "one.txt").write_text("content", encoding="utf-8")

    _validate_git_tree_size(target, max_bytes=1024)


def test_git_remote_branches_parses_heads():
    """Remote branch discovery returns branch names."""

    output = (
        "abc\trefs/heads/main\n"
        "def\trefs/heads/feature/demo\n"
        "ghi\trefs/tags/v1.0.0\n"
    )

    assert _git_remote_branches(output) == ["main", "feature/demo"]


def test_default_git_branch_prefers_main():
    """Git connection tests can choose a branch when input is empty."""

    assert _default_git_branch(["dev", "main"]) == "main"
    assert _default_git_branch(["dev", "master"]) == "master"
    assert _default_git_branch(["release"]) == "release"


def test_cleanup_removed_git_repositories_keeps_current_and_foreign(tmp_path):
    """Only stale child repositories owned by this datasource are removed."""

    stale = tmp_path / "team" / "stale"
    current = tmp_path / "team" / "current"
    foreign = tmp_path / "other" / "foreign"
    for child, datasource_uuid in [
        (stale, "datasource-1"),
        (current, "datasource-1"),
        (foreign, "datasource-2"),
    ]:
        child.mkdir(parents=True)
        (child / MARKER_FILE).write_text(
            json.dumps({"datasource_uuid": datasource_uuid}),
            encoding="utf-8",
        )

    removed = _cleanup_removed_git_repositories(
        tmp_path,
        {"team/current"},
        "datasource-1",
    )

    assert removed == ["team/stale"]
    assert not stale.exists()
    assert current.exists()
    assert foreign.exists()


def test_repo_target_subdir_preserves_safe_resource_path():
    assert repo_target_subdir({"target_subdir": "group/team/repo"}) == (
        "group/team/repo"
    )


@pytest.mark.parametrize(
    "target_subdir",
    ["/absolute/repo", "../escape", "group//repo", "group/./repo"],
)
def test_repo_target_subdir_rejects_unsafe_resource_path(target_subdir):
    with pytest.raises(
        DataSourceSyncError,
        match="LENS_SOURCE_CONFIG_INVALID",
    ):
        repo_target_subdir({"target_subdir": target_subdir})


def test_repository_target_reuses_owned_legacy_encoded_path(tmp_path):
    legacy = tmp_path / "group%2Frepo"
    (legacy / ".git").mkdir(parents=True)
    (legacy / MARKER_FILE).write_text(
        json.dumps({"datasource_uuid": "datasource-1"}),
        encoding="utf-8",
    )

    identity, target = _resolve_git_repository_target(
        tmp_path,
        {"target_subdir": "group/repo"},
        "datasource-1",
        single_repository=False,
    )

    assert identity == "group/repo"
    assert target == legacy.resolve()


def test_repository_target_reuses_unmarked_matching_legacy_repo(
    tmp_path,
    monkeypatch,
):
    legacy = tmp_path / "group%2Frepo"
    (legacy / ".git").mkdir(parents=True)
    monkeypatch.setattr(
        "lensnode.datasource_sync._git_output",
        lambda *args, **kwargs: "https://git.example.com/group/repo.git",
    )

    identity, target = _resolve_git_repository_target(
        tmp_path,
        {
            "repo_url": "https://git.example.com/group/repo.git",
            "target_subdir": "group/repo",
        },
        "datasource-1",
        single_repository=False,
    )

    assert identity == "group/repo"
    assert target == legacy.resolve()


def test_repository_target_does_not_reuse_foreign_marked_repo(
    tmp_path,
    monkeypatch,
):
    legacy = tmp_path / "group%2Frepo"
    (legacy / ".git").mkdir(parents=True)
    (legacy / MARKER_FILE).write_text(
        json.dumps({"datasource_uuid": "datasource-2"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "lensnode.datasource_sync._git_output",
        lambda *args, **kwargs: "https://git.example.com/group/repo.git",
    )

    identity, target = _resolve_git_repository_target(
        tmp_path,
        {
            "repo_url": "https://git.example.com/group/repo.git",
            "target_subdir": "group/repo",
        },
        "datasource-1",
        single_repository=False,
    )

    assert identity == "group/repo"
    assert target == (tmp_path / "group" / "repo").resolve()


def test_repository_target_reuses_owned_single_repository_root(tmp_path):
    (tmp_path / ".git").mkdir()
    (tmp_path / MARKER_FILE).write_text(
        json.dumps({"datasource_uuid": "datasource-1"}),
        encoding="utf-8",
    )

    identity, target = _resolve_git_repository_target(
        tmp_path,
        {"target_subdir": "group/repo"},
        "datasource-1",
        single_repository=True,
    )

    assert identity == "group/repo"
    assert target == tmp_path.resolve()


def test_repository_target_reuses_owned_legacy_leaf_path(tmp_path):
    legacy = tmp_path / "repo"
    (legacy / ".git").mkdir(parents=True)
    (legacy / MARKER_FILE).write_text(
        json.dumps({"datasource_uuid": "datasource-1"}),
        encoding="utf-8",
    )

    identity, target = _resolve_git_repository_target(
        tmp_path,
        {"target_subdir": "group/repo"},
        "datasource-1",
        single_repository=True,
    )

    assert identity == "group/repo"
    assert target == legacy.resolve()


def test_repository_target_uses_root_for_new_single_repository(tmp_path):
    identity, target = _resolve_git_repository_target(
        tmp_path,
        {"target_subdir": "group/team/repo"},
        "datasource-1",
        single_repository=True,
    )

    assert identity == "group/team/repo"
    assert target == tmp_path.resolve()


def test_repository_target_blocks_unrecognized_existing_single_layout(tmp_path):
    (tmp_path / "manifest.json").write_text(
        json.dumps({"datasource_uuid": "datasource-1", "items": []}),
        encoding="utf-8",
    )

    with pytest.raises(
        DataSourceSyncError,
        match="LENS_SOURCE_GIT_LAYOUT_MIGRATION_REQUIRED",
    ):
        _resolve_git_repository_target(
            tmp_path,
            {"target_subdir": "group/repo"},
            "datasource-1",
            single_repository=True,
        )


def test_new_single_git_datasource_syncs_directly_to_target_path(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    subprocess.run(["git", "init"], cwd=source, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"],
        cwd=source,
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test User"],
        cwd=source,
        check=True,
    )
    subprocess.run(
        ["git", "branch", "-M", "main"],
        cwd=source,
        check=True,
    )
    (source / "README.md").write_text("hello", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=source, check=True)
    subprocess.run(["git", "commit", "-m", "initial"], cwd=source, check=True)

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    target = workspace / "datasource"
    result = sync_datasource(
        {
            "source_type": "git",
            "datasource_uuid": "datasource-1",
            "target_path": str(target),
            "config": {
                "repositories": [
                    {
                        "repo_url": str(source),
                        "branch": "main",
                        "target_subdir": "group/repo",
                    }
                ]
            },
        },
        workspace_path=workspace,
    )

    manifest = json.loads((target / "manifest.json").read_text())
    assert result["status"] == "success"
    assert (target / ".git").is_dir()
    assert manifest["items"][0]["local_path"] == "README.md"
    assert manifest["items"][0]["source_id"] == (
        f"git:{source}:main:README.md"
    )


def test_git_manifest_items_honors_repository_directory(tmp_path, monkeypatch):
    """Git datasource manifests include only the selected subdirectory."""

    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "guide.md").write_text("guide")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("app")
    monkeypatch.setattr(
        "lensnode.datasource_sync._git_output",
        lambda *args, **kwargs: "commit",
    )

    from lensnode.datasource_sync import _git_manifest_items

    items = _git_manifest_items(
        tmp_path,
        "https://github.com/owner/repo.git",
        "main",
        directory="docs",
    )

    assert [item.local_path for item in items] == ["docs/guide.md"]


def test_discover_github_org_repositories(monkeypatch):
    """GitHub organization URLs use the GitHub organization API."""

    calls = []

    def fake_api(url, config, auth_style, timeout=30):
        del config, timeout
        calls.append((url, auth_style))
        return [
            {
                "name": "repo",
                "full_name": "Acme/repo",
                "clone_url": "https://github.com/Acme/repo.git",
                "default_branch": "main",
            }
        ], ""

    monkeypatch.setattr("lensnode.datasource_sync._git_api_json", fake_api)
    monkeypatch.setattr(
        "lensnode.datasource_sync._git_repo_branches",
        lambda repo_url, config: ["main"],
    )

    result = _discover_git_organization(
        {
            "repo_url": "https://github.com/Acme",
            "provider": "github",
            "auth_scheme": "token",
            "access_token": "ghp_example",
        }
    )

    assert result["status"] == "success"
    assert result["details"]["owner_type"] == "org"
    assert result["details"]["repositories"][0]["repo_url"].endswith(
        "/repo.git"
    )
    assert calls[0] == (
        "https://api.github.com/orgs/Acme/repos?per_page=100&page=1",
        "github",
    )


def test_discover_github_user_repositories_after_org_404(monkeypatch):
    """GitHub user namespace URLs fall back from orgs to users."""

    calls = []

    def fake_api(url, config, auth_style, timeout=30):
        del config, timeout
        calls.append((url, auth_style))
        if "/orgs/" in url:
            return None, 'HTTP 404: {"message":"Not Found"}'
        return [
            {
                "name": "dotfiles",
                "full_name": "CarltonXu/dotfiles",
                "clone_url": "https://github.com/CarltonXu/dotfiles.git",
                "default_branch": "main",
            }
        ], ""

    monkeypatch.setattr("lensnode.datasource_sync._git_api_json", fake_api)
    monkeypatch.setattr(
        "lensnode.datasource_sync._git_repo_branches",
        lambda repo_url, config: ["main"],
    )

    result = _discover_git_organization(
        {
            "repo_url": "https://github.com/CarltonXu/",
            "provider": "github",
            "auth_scheme": "token",
            "access_token": "ghp_example",
        }
    )

    assert result["status"] == "success"
    assert result["details"]["owner_type"] == "user"
    assert result["details"]["repositories"][0]["path"] == (
        "CarltonXu/dotfiles"
    )
    assert calls[0][0] == (
        "https://api.github.com/orgs/CarltonXu/repos?per_page=100&page=1"
    )
    assert calls[1][0] == (
        "https://api.github.com/users/CarltonXu/repos?per_page=100&page=1"
    )


def test_discover_github_repository_url(monkeypatch):
    """GitHub owner/repo URLs use the repository API."""

    calls = []

    def fake_api(url, config, auth_style, timeout=30):
        del config, timeout
        calls.append((url, auth_style))
        return {
            "name": "repo",
            "full_name": "Acme/repo",
            "clone_url": "https://github.com/Acme/repo.git",
            "default_branch": "main",
        }, ""

    monkeypatch.setattr("lensnode.datasource_sync._git_api_json", fake_api)
    monkeypatch.setattr(
        "lensnode.datasource_sync._git_repo_branches",
        lambda repo_url, config: ["main"],
    )

    result = _discover_git_organization(
        {
            "repo_url": "https://github.com/Acme/repo",
            "provider": "github",
            "auth_scheme": "token",
            "access_token": "ghp_example",
        }
    )

    assert result["status"] == "success"
    assert result["details"]["owner_type"] == "repo"
    assert result["details"]["repositories"][0]["name"] == "repo"
    assert calls == [
        ("https://api.github.com/repos/Acme/repo", "github"),
    ]


def test_sync_git_uses_shallow_clone(tmp_path, monkeypatch):
    """Git clone uses depth=1 for datasource cache sync."""

    calls = []

    def run_git(args, cwd=None, timeout=600, detail_prefix=""):
        del timeout
        calls.append((args, cwd, detail_prefix))
        target = tmp_path / "repo"
        target.mkdir(exist_ok=True)
        return None

    monkeypatch.setattr("lensnode.datasource_sync._run_git", run_git)
    monkeypatch.setattr(
        "lensnode.datasource_sync._count_files",
        lambda path: 1,
    )

    result = _sync_git(
        {
            "config": {
                "repo_url": "https://github.com/example/repo.git",
                "branch": "main",
            },
            "target_path": str(tmp_path / "repo"),
        },
        str(tmp_path),
        None,
    )

    assert result["synced"] == 1
    assert calls[0][0][:3] == ["clone", "--depth", "1"]
    assert calls[0][2] == "LENS_SOURCE_GIT_CLONE_FAILED"


def test_sync_git_honors_command_max_bytes(tmp_path, monkeypatch):
    """The configured Git byte budget must come from the sync command."""

    def run_git(args, **kwargs):
        del args, kwargs
        target = tmp_path / "repo"
        target.mkdir(exist_ok=True)
        (target / "large.bin").write_bytes(b"x" * 2048)
        return None

    monkeypatch.setattr("lensnode.datasource_sync._run_git", run_git)

    with pytest.raises(
        DataSourceSyncError,
        match="LENS_SOURCE_RESOURCE_LIMIT_EXCEEDED",
    ):
        _sync_git(
            {
                "config": {
                    "repo_url": "https://github.com/example/repo.git",
                    "branch": "main",
                },
                "target_path": str(tmp_path / "repo"),
                "git_max_bytes": 1024,
            },
            str(tmp_path),
            None,
        )


def test_sync_git_update_uses_shallow_fetch(tmp_path, monkeypatch):
    """Existing Git datasource updates use shallow fetch and hard reset."""

    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    calls = []

    def run_git(args, cwd=None, timeout=600, detail_prefix=""):
        del timeout
        calls.append((args, cwd, detail_prefix))
        return None

    monkeypatch.setattr("lensnode.datasource_sync._run_git", run_git)
    monkeypatch.setattr(
        "lensnode.datasource_sync._git_output",
        lambda args, cwd=None: (
            "https://github.com/example/repo.git"
            if args[:3] == ["remote", "get-url", "origin"]
            else "commit1"
        ),
    )
    monkeypatch.setattr(
        "lensnode.datasource_sync._count_files",
        lambda path: 1,
    )

    _sync_git(
        {
            "config": {
                "repo_url": "https://github.com/example/repo.git",
                "branch": "main",
            },
            "target_path": str(repo),
        },
        str(tmp_path),
        None,
    )

    assert calls[0][0] == [
        "fetch",
        "--depth",
        "1",
        "origin",
        "main",
        "--prune",
    ]
    assert calls[1][0] == ["checkout", "main"]
    assert calls[2][0] == ["reset", "--hard", "origin/main"]


def test_sync_git_reports_manifest_delta(tmp_path, monkeypatch):
    """Git sync reports changed, skipped, and deleted paths from manifest."""

    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    unchanged = repo / "unchanged.md"
    changed = repo / "changed.md"
    unchanged.write_text("same", encoding="utf-8")
    changed.write_text("new", encoding="utf-8")
    (repo / "manifest.json").write_text(
        json.dumps(
            {
                "items": [
                    {
                        "source_id": (
                            "git:https://github.com/example/repo.git:"
                            "main:unchanged.md"
                        ),
                        "source_type": "git",
                        "local_path": "unchanged.md",
                        "extension": "md",
                        "metadata": {
                            "size": str(unchanged.stat().st_size),
                            "sha256": source_sha256(unchanged),
                        },
                    },
                    {
                        "source_id": (
                            "git:https://github.com/example/repo.git:"
                            "main:deleted.md"
                        ),
                        "source_type": "git",
                        "local_path": "deleted.md",
                        "extension": "md",
                        "metadata": {"size": "7", "sha256": "deleted"},
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    def git_output(args, cwd=None):
        del cwd
        if args[:3] == ["remote", "get-url", "origin"]:
            return "https://github.com/example/repo.git"
        if args == ["rev-parse", "HEAD"]:
            return "commit1"
        return ""

    monkeypatch.setattr("lensnode.datasource_sync._git_output", git_output)
    monkeypatch.setattr(
        "lensnode.datasource_sync._run_git",
        lambda *args, **kwargs: None,
    )

    result = _sync_git(
        {
            "config": {
                "repo_url": "https://github.com/example/repo.git",
                "branch": "main",
            },
            "target_path": str(repo),
        },
        str(tmp_path),
        None,
    )

    assert result["changed"] == 1
    assert result["skipped"] == 1
    assert result["deleted"] == 1
    assert result["_changed_paths"] == ["changed.md"]
    assert result["_deleted_paths"] == ["deleted.md"]


def test_sync_git_submodules_runs_when_declared(tmp_path, monkeypatch):
    """Repositories declaring submodules synchronize them recursively."""

    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".gitmodules").write_text("", encoding="utf-8")
    calls = []

    def run_git(args, cwd=None, timeout=600, detail_prefix=""):
        del timeout
        calls.append((args, cwd, detail_prefix))
        return None

    monkeypatch.setattr("lensnode.datasource_sync._run_git", run_git)

    _sync_git_submodules(repo)

    assert calls[0][0] == ["submodule", "sync", "--recursive"]
    assert calls[1][0] == [
        "submodule",
        "update",
        "--init",
        "--recursive",
        "--depth",
        "1",
    ]
    assert calls[1][2] == "LENS_SOURCE_GIT_SUBMODULE_UPDATE_FAILED"


def test_sync_git_submodules_uses_plugin_url_rewrites(tmp_path, monkeypatch):
    """The generic executor applies a Plugin-provided URL rewrite plan."""

    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".gitmodules").write_text("", encoding="utf-8")
    calls = []

    def run_git(args, cwd=None, timeout=600, detail_prefix=""):
        del timeout
        calls.append((args, cwd, detail_prefix))
        return None

    monkeypatch.setattr("lensnode.datasource_sync._run_git", run_git)

    _sync_git_submodules(
        repo,
        config={
            "submodule_url_resolver": lambda _target, _config: [
                {"from": "git@example:", "to": "https://example/"},
            ],
        },
    )

    assert calls[0][0][:2] == [
        "-c",
        'url."https://example/".insteadOf=git@example:',
    ]


def test_feishu_folder_token_from_drive_url():
    """Feishu folder URLs can be normalized to folder tokens."""

    token = _feishu_folder_token(
        {"folder_url": "https://example.feishu.cn/drive/folder/fldabc123"}
    )

    assert token == "fldabc123"


def test_sync_feishu_folder_preserves_tree(tmp_path, monkeypatch):
    """Drive folder sync writes nested documents to local directories."""

    def list_children(folder_token, headers):
        del headers
        if folder_token == "root":
            return [
                {
                    "token": "child",
                    "name": "Child Folder",
                    "type": "folder",
                },
                {
                    "token": "doc1",
                    "name": "Root Doc",
                    "type": "docx",
                },
            ]
        if folder_token == "child":
            return [
                {
                    "token": "doc2",
                    "name": "Nested Doc",
                    "type": "docx",
                }
            ]
        return []

    def export_document(doc_id, item_type, headers):
        del item_type
        del headers
        return {
            "file_name": doc_id,
            "file_extension": "docx",
            "type": "docx",
            "content": f"content {doc_id}".encode("utf-8"),
        }

    monkeypatch.setattr(
        "lensnode.datasource_sync._list_feishu_folder_children",
        list_children,
    )
    monkeypatch.setattr(
        "lensnode.datasource_sync._export_feishu_document",
        export_document,
    )

    result = _sync_feishu_folder(
        {
            "folder_token": "root",
            "recursive": True,
            "max_depth": 5,
        },
        tmp_path,
        {},
        None,
    )

    assert result["synced"] == 2
    assert (tmp_path / "doc1.docx").exists()
    assert (tmp_path / "Child Folder" / "doc2.docx").exists()


def test_sync_feishu_folder_uses_configured_workers(tmp_path, monkeypatch):
    """Drive folder sync creates a worker pool with configured size."""

    max_workers = []

    def list_children(folder_token, headers):
        del folder_token, headers
        return []

    def thread_pool_executor(*args, **kwargs):
        max_workers.append(kwargs.get("max_workers"))
        return RealThreadPoolExecutor(*args, **kwargs)

    monkeypatch.setattr(
        "lensnode.datasource_sync._list_feishu_folder_children",
        list_children,
    )
    monkeypatch.setattr(
        "lensnode.datasource_sync.ThreadPoolExecutor",
        thread_pool_executor,
    )

    _sync_feishu_folder(
        {
            "folder_token": "root",
            "recursive": True,
            "max_depth": 5,
        },
        tmp_path,
        {},
        None,
        max_workers=4,
    )

    assert max_workers == [4]


def test_sync_feishu_folder_skips_unchanged_item(tmp_path, monkeypatch):
    """Drive folder sync skips unchanged items from previous manifest."""

    exports = []

    def list_children(folder_token, headers):
        del folder_token, headers
        return [
            {
                "token": "doc1",
                "name": "Root Doc",
                "type": "docx",
                "modified_time": "100",
            }
        ]

    def export_document(doc_id, item_type, headers):
        del item_type, headers
        exports.append(doc_id)
        return {
            "file_name": "Root Doc",
            "file_extension": "docx",
            "type": "docx",
            "content": b"content",
        }

    monkeypatch.setattr(
        "lensnode.datasource_sync._list_feishu_folder_children",
        list_children,
    )
    monkeypatch.setattr(
        "lensnode.datasource_sync._export_feishu_document",
        export_document,
    )

    first = _sync_feishu_folder(
        {"folder_token": "root", "recursive": True, "max_depth": 5},
        tmp_path,
        {},
        None,
        max_workers=1,
    )
    second = _sync_feishu_folder(
        {"folder_token": "root", "recursive": True, "max_depth": 5},
        tmp_path,
        {},
        None,
        max_workers=1,
    )
    manifest = json.loads((tmp_path / "manifest.json").read_text())

    assert exports == ["doc1"]
    assert first["synced"] == 1
    assert second["synced"] == 0
    assert second["skipped"] == 1
    assert manifest["items"][0]["status"] == "skipped"


def test_sync_feishu_folder_skips_unchanged_nested_item(tmp_path, monkeypatch):
    """Nested Feishu items use root-relative manifest paths when skipped."""

    exports = []

    def list_children(folder_token, headers):
        del headers
        if folder_token == "root":
            return [
                {
                    "token": "child",
                    "name": "Child Folder",
                    "type": "folder",
                }
            ]
        if folder_token == "child":
            return [
                {
                    "token": "doc1",
                    "name": "Nested Doc",
                    "type": "docx",
                    "modified_time": "100",
                }
            ]
        return []

    def export_document(doc_id, item_type, headers):
        del item_type, headers
        exports.append(doc_id)
        return {
            "file_name": "Nested Doc",
            "file_extension": "docx",
            "type": "docx",
            "content": b"content",
        }

    monkeypatch.setattr(
        "lensnode.datasource_sync._list_feishu_folder_children",
        list_children,
    )
    monkeypatch.setattr(
        "lensnode.datasource_sync._export_feishu_document",
        export_document,
    )

    first = _sync_feishu_folder(
        {"folder_token": "root", "recursive": True, "max_depth": 5},
        tmp_path,
        {},
        None,
        max_workers=1,
    )
    second = _sync_feishu_folder(
        {"folder_token": "root", "recursive": True, "max_depth": 5},
        tmp_path,
        {},
        None,
        max_workers=1,
    )

    assert exports == ["doc1"]
    assert first["synced"] == 1
    assert second["synced"] == 0
    assert second["skipped"] == 1


def test_sync_feishu_folder_skips_raw_file_without_metadata(
    tmp_path,
    monkeypatch,
):
    """Raw Feishu files without mtime/size still use stable identity."""

    downloads = []

    def list_children(folder_token, headers):
        del folder_token, headers
        return [
            {
                "token": "file1",
                "name": "Report.pdf",
                "type": "pdf",
            }
        ]

    def download_file(file_token, headers):
        del headers
        downloads.append(file_token)
        return b"pdf content"

    monkeypatch.setattr(
        "lensnode.datasource_sync._list_feishu_folder_children",
        list_children,
    )
    monkeypatch.setattr(
        "lensnode.datasource_sync._download_feishu_file",
        download_file,
    )

    first = _sync_feishu_folder(
        {"folder_token": "root", "recursive": True, "max_depth": 5},
        tmp_path,
        {},
        None,
        max_workers=1,
    )
    second = _sync_feishu_folder(
        {"folder_token": "root", "recursive": True, "max_depth": 5},
        tmp_path,
        {},
        None,
        max_workers=1,
    )

    assert downloads == ["file1"]
    assert first["synced"] == 1
    assert second["synced"] == 0
    assert second["skipped"] == 1


def test_feishu_unchanged_uses_remote_type_from_unified_manifest(tmp_path):
    """Feishu comparison survives the unified manifest type field."""

    source = tmp_path / "Root Doc.docx"
    source.write_bytes(b"content")
    previous = _manifest_item_to_sync_item(
        {
            "kind": "document",
            "token": "doc1",
            "source_id": "feishu:token:doc1",
            "source_path": "Root Doc",
            "name": "Root Doc",
            "type": "docx",
            "file": "Root Doc.docx",
            "local_path": "Root Doc.docx",
            "file_extension": "docx",
            "metadata": {"modified_time": "100"},
            "remote": {"token": "doc1", "type": "docx"},
        },
        tmp_path,
    ).to_manifest()

    assert previous["type"] == "document"
    assert _feishu_item_unchanged(
        {
            "token": "doc1",
            "name": "Root Doc",
            "type": "docx",
            "modified_time": "100",
        },
        previous,
        tmp_path,
        tmp_path,
    )


def test_feishu_unchanged_matches_raw_file_extension_from_name(tmp_path):
    """Raw Feishu files compare manifest extension with filename suffix."""

    source = (
        tmp_path
        / "个人内容"
        / "2026年出差"
        / "4月份-4.13-15-武汉"
        / "26379166812001512498"
        / "26379166812001512498.pdf"
    )
    source.parent.mkdir(parents=True)
    source.write_bytes(b"pdf content")
    local_path = source.relative_to(tmp_path).as_posix()
    previous = {
        "source_id": "feishu:token:TZGzbnwqPobSdhxv4aIcjnnsnvd",
        "source_type": "feishu",
        "source_path": "26379166812001512498.pdf",
        "local_path": local_path,
        "file": local_path,
        "name": "26379166812001512498.pdf",
        "kind": "file",
        "type": "file",
        "extension": "pdf",
        "file_extension": "pdf",
        "status": "synced",
        "metadata": {"modified_time": "1782438856"},
        "remote": {
            "token": "TZGzbnwqPobSdhxv4aIcjnnsnvd",
            "type": "file",
        },
        "token": "TZGzbnwqPobSdhxv4aIcjnnsnvd",
    }

    assert _feishu_item_unchanged(
        {
            "token": "TZGzbnwqPobSdhxv4aIcjnnsnvd",
            "name": "26379166812001512498.pdf",
            "type": "file",
            "modified_time": "1782438856",
        },
        previous,
        source.parent,
        tmp_path,
    )


def test_feishu_target_path_reuses_existing_stable_hash_file(tmp_path):
    """Repeated raw file sync reuses an existing token-suffixed file."""

    filename = "Report.pdf"
    hashed = tmp_path / f"Report__{stable_suffix('file1')}.pdf"
    hashed.write_bytes(b"old")
    path = _feishu_target_file_path(
        tmp_path,
        tmp_path,
        filename,
        "file1",
        None,
    )

    assert path == hashed


def test_sync_feishu_folder_overwrites_changed_previous_file(
    tmp_path,
    monkeypatch,
):
    """Changed Feishu items keep the previous local path."""

    modified_times = ["100", "200"]

    def list_children(folder_token, headers):
        del folder_token, headers
        return [
            {
                "token": "doc1",
                "name": "Root Doc",
                "type": "docx",
                "modified_time": modified_times[0],
            }
        ]

    def export_document(doc_id, item_type, headers):
        del item_type, headers
        return {
            "file_name": "Root Doc",
            "file_extension": "docx",
            "type": "docx",
            "content": f"content {modified_times[0]}".encode("utf-8"),
        }

    monkeypatch.setattr(
        "lensnode.datasource_sync._list_feishu_folder_children",
        list_children,
    )
    monkeypatch.setattr(
        "lensnode.datasource_sync._export_feishu_document",
        export_document,
    )

    _sync_feishu_folder(
        {"folder_token": "root", "recursive": True, "max_depth": 5},
        tmp_path,
        {},
        None,
        max_workers=1,
    )
    modified_times[0] = "200"
    second = _sync_feishu_folder(
        {"folder_token": "root", "recursive": True, "max_depth": 5},
        tmp_path,
        {},
        None,
        max_workers=1,
    )

    files = list(tmp_path.glob("Root Doc*.docx"))
    assert second["changed"] == 1
    assert len(files) == 1
    assert files[0].read_bytes() == b"content 200"


def test_feishu_export_filename_uses_original_extension():
    exported = {
        "file_name": "Example Doc",
        "file_extension": "docx",
    }

    assert _export_filename(exported, "fallback", "docx") == "Example Doc.docx"
    assert _feishu_export_extension("bitable") == "xlsx"
    assert _is_feishu_exportable_type("slides")
    assert _is_feishu_exportable_type("slide")
    assert _feishu_export_type("slides") == "slides"
    assert _feishu_export_type("slide") == "slides"
    assert _feishu_export_extension("slides") == "pptx"
    assert _feishu_export_extension("slide") == "pptx"


def test_poll_feishu_export_task_waits_while_processing(monkeypatch):
    """Feishu job_status=2 means processing, not failed."""

    responses = [
        {"data": {"result": {"job_status": 2}}},
        {
            "data": {
                "result": {
                    "job_status": 0,
                    "file_token": "exported",
                }
            }
        },
    ]

    def http_json(*args, **kwargs):
        del args, kwargs
        return responses.pop(0)

    monkeypatch.setattr("lensnode.datasource_sync._http_json", http_json)
    monkeypatch.setattr("time.sleep", lambda *args, **kwargs: None)

    result = _poll_feishu_export_task("ticket", "doc", "docx", {})

    assert result["job_status"] == 0
    assert result["file_token"] == "exported"
    assert responses == []


def test_poll_feishu_export_task_accepts_string_processing_status(monkeypatch):
    """Feishu job_status may be returned as a string by API clients."""

    responses = [
        {"data": {"result": {"job_status": "2"}}},
        {
            "data": {
                "result": {
                    "job_status": "0",
                    "file_token": "exported",
                }
            }
        },
    ]

    def http_json(*args, **kwargs):
        del args, kwargs
        return responses.pop(0)

    monkeypatch.setattr("lensnode.datasource_sync._http_json", http_json)
    monkeypatch.setattr("time.sleep", lambda *args, **kwargs: None)

    result = _poll_feishu_export_task("ticket", "doc", "docx", {})

    assert result["job_status"] == "0"
    assert result["file_token"] == "exported"
    assert responses == []


def test_feishu_business_error_is_preserved():
    with pytest.raises(DataSourceSyncError) as exc:
        _raise_feishu_business_error(
            {"code": 99991663, "msg": "permission denied"}
        )

    assert "99991663" in str(exc.value)
    assert "permission denied" in str(exc.value)


def test_export_feishu_document_preserves_failed_result(monkeypatch):
    """Export failures keep Feishu result details for diagnosis."""

    monkeypatch.setattr(
        "lensnode.datasource_sync._create_feishu_export_task",
        lambda *args, **kwargs: "ticket1",
    )
    monkeypatch.setattr(
        "lensnode.datasource_sync._poll_feishu_export_task",
        lambda *args, **kwargs: {
            "job_status": 2,
            "job_error_msg": "permission denied",
            "file_extension": "docx",
        },
    )

    with pytest.raises(DataSourceSyncError) as exc:
        _export_feishu_document("doc1", "docx", {})

    message = str(exc.value)
    assert "LENS_SOURCE_EXPORT_FAILED" in message
    assert "doc1" in message
    assert "ticket1" in message
    assert "job_status=2" in message
    assert "processing" in message
    assert "permission denied" in message


def test_export_feishu_document_shows_official_status_reason(monkeypatch):
    """Export failures include Feishu job status and reason."""

    monkeypatch.setattr(
        "lensnode.datasource_sync._create_feishu_export_task",
        lambda *args, **kwargs: "ticket1",
    )
    monkeypatch.setattr(
        "lensnode.datasource_sync._poll_feishu_export_task",
        lambda *args, **kwargs: {
            "job_status": 107,
            "job_error_msg": "file exceeds limit",
        },
    )

    with pytest.raises(DataSourceSyncError) as exc:
        _export_feishu_document("doc1", "docx", {})

    message = str(exc.value)
    assert "job_status=107" in message
    assert "document too large" in message
    assert "file exceeds limit" in message


def test_sync_feishu_folder_fails_when_every_item_fails(tmp_path, monkeypatch):
    """A folder sync with only failed items should not be marked successful."""

    monkeypatch.setattr(
        "lensnode.datasource_sync._list_feishu_folder_children",
        lambda *args, **kwargs: [
            {
                "token": "doc1",
                "name": "Broken Doc",
                "type": "docx",
            }
        ],
    )

    def export_document(*args, **kwargs):
        del args, kwargs
        raise DataSourceSyncError("export failed")

    monkeypatch.setattr(
        "lensnode.datasource_sync._export_feishu_document",
        export_document,
    )

    with pytest.raises(DataSourceSyncError) as exc:
        _sync_feishu_folder(
            {
                "folder_token": "root",
                "recursive": True,
                "max_depth": 5,
            },
            tmp_path,
            {},
            None,
        )

    assert "all Feishu Drive items failed" in str(exc.value)
    assert (tmp_path / "manifest.json").exists()


def test_http_json_preserves_network_error(monkeypatch):
    class FailingClient:
        def request(self, *args, **kwargs):
            del args, kwargs
            raise TimeoutError("timed out")

    monkeypatch.setattr(
        "lensnode.datasource_sync._shared_http_client",
        lambda: FailingClient(),
    )

    with pytest.raises(DataSourceSyncError) as exc:
        _http_json("https://example.invalid")

    assert "TimeoutError" in str(exc.value)


def test_http_json_retries_connect_errors(monkeypatch):
    calls = []

    class FlakyClient:
        def request(self, *args, **kwargs):
            del args, kwargs
            calls.append(1)
            if len(calls) < 3:
                raise httpx.ConnectError("connect failed")
            return type(
                "Response",
                (),
                {
                    "status_code": 200,
                    "reason_phrase": "OK",
                    "text": '{"code": 0, "data": {"ok": true}}',
                    "content": b"",
                },
            )()

    monkeypatch.setattr(
        "lensnode.datasource_sync._shared_http_client",
        lambda: FlakyClient(),
    )
    monkeypatch.setattr("lensnode.datasource_sync.time.sleep", lambda _s: None)

    assert _http_json("https://example.invalid")["data"]["ok"] is True
    assert len(calls) == 3


def test_http_json_retries_read_timeout_for_get(monkeypatch):
    calls = []

    class FlakyClient:
        def request(self, *args, **kwargs):
            del args, kwargs
            calls.append(1)
            if len(calls) < 2:
                raise httpx.ReadTimeout("slow response")
            return type(
                "Response",
                (),
                {
                    "status_code": 200,
                    "reason_phrase": "OK",
                    "text": '{"code": 0, "data": {"ok": true}}',
                    "content": b"",
                },
            )()

    monkeypatch.setattr(
        "lensnode.datasource_sync._shared_http_client",
        lambda: FlakyClient(),
    )
    monkeypatch.setattr("lensnode.datasource_sync.time.sleep", lambda _s: None)

    assert _http_json("https://example.invalid")["data"]["ok"] is True
    assert len(calls) == 2


def test_http_json_does_not_retry_read_timeout_for_post(monkeypatch):
    calls = []

    class FailingClient:
        def request(self, *args, **kwargs):
            del args, kwargs
            calls.append(1)
            raise httpx.ReadTimeout("slow response")

    monkeypatch.setattr(
        "lensnode.datasource_sync._shared_http_client",
        lambda: FailingClient(),
    )
    monkeypatch.setattr("lensnode.datasource_sync.time.sleep", lambda _s: None)

    with pytest.raises(DataSourceSyncError):
        _http_json("https://example.invalid", method="POST", data=b"{}")

    assert len(calls) == 1


def test_http_json_reports_http_error_detail(monkeypatch):
    class ErrorClient:
        def request(self, *args, **kwargs):
            del args, kwargs
            return type(
                "Response",
                (),
                {
                    "status_code": 400,
                    "reason_phrase": "Bad Request",
                    "text": '{"code": 999, "msg": "bad request"}',
                    "content": b"",
                },
            )()

    monkeypatch.setattr(
        "lensnode.datasource_sync._shared_http_client",
        lambda: ErrorClient(),
    )

    with pytest.raises(DataSourceSyncError) as exc:
        _http_json("https://example.invalid")

    assert str(exc.value) == "HTTP_400: 999 bad request"


def test_file_upload_initializes_directory_and_keeps_multiple_archives(
    tmp_path, monkeypatch,
):
    """File upload initializes storage and retains earlier uploaded files."""
    monkeypatch.setattr(
        "lensnode.datasource_sync.convert_managed_workspace",
        lambda command, workspace_path: {"status": "success"},
    )
    for name in ("first", "second"):
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as package:
            package.writestr(f"{name}.txt", name)
        result = upload_managed_workspace(
            {
                "plugin_key": "file_upload",
                "datasource_uuid": "datasource-123",
                "filename": f"{name}.zip",
                "content_base64": base64.b64encode(
                    archive.getvalue()
                ).decode(),
            },
            workspace_path=tmp_path,
        )
        assert result["status"] == "success"
    root = tmp_path / "datasources" / "datasource-123"
    for name in ("first", "second"):
        assert (root / name / f"{name}.txt").read_text() == name


def test_prepare_managed_upload_resumes_from_staged_bytes(tmp_path):
    """A second begin resumes from the bytes already staged on disk."""

    content = b"chunked upload payload"
    command = {
        "datasource_uuid": "uuid-resume",
        "task_id": "task-resume",
        "filename": "report.pdf",
        "total_bytes": len(content),
        "sha256": source_sha256_bytes(content),
    }

    state = prepare_managed_upload(command, workspace_path=tmp_path)
    assert state["duplicate"] is False
    assert state["offset"] == 0
    assert append_managed_upload_chunk(
        state["part_path"], 0, content[:7]
    ) == 7

    resumed = prepare_managed_upload(command, workspace_path=tmp_path)
    assert resumed["offset"] == 7
    assert append_managed_upload_chunk(
        resumed["part_path"], 7, content[7:]
    ) == len(content)
    assert Path(resumed["part_path"]).read_bytes() == content

    cleanup_managed_upload(command, workspace_path=tmp_path)
    assert not Path(resumed["part_path"]).exists()


def test_prepare_managed_upload_stale_meta_resets_offset(tmp_path):
    """A staged part for different content must not resume."""

    command = {
        "datasource_uuid": "uuid-stale",
        "task_id": "task-stale",
        "filename": "report.pdf",
        "total_bytes": 10,
        "sha256": source_sha256_bytes(b"0123456789"),
    }
    state = prepare_managed_upload(command, workspace_path=tmp_path)
    Path(state["part_path"]).write_bytes(b"old-bytes")

    changed = prepare_managed_upload(
        {**command, "sha256": source_sha256_bytes(b"different")},
        workspace_path=tmp_path,
    )
    assert changed["offset"] == 0
    assert Path(changed["part_path"]).read_bytes() == b""


def test_append_managed_upload_chunk_reports_mismatched_offset(tmp_path):
    """An out-of-order chunk is not written; the durable offset is returned."""

    command = {
        "datasource_uuid": "uuid-order",
        "task_id": "task-order",
        "filename": "report.pdf",
        "total_bytes": 16,
        "sha256": source_sha256_bytes(b"x" * 16),
    }
    state = prepare_managed_upload(command, workspace_path=tmp_path)
    assert append_managed_upload_chunk(state["part_path"], 0, b"abcd") == 4
    assert append_managed_upload_chunk(state["part_path"], 99, b"zz") == 4
    assert Path(state["part_path"]).read_bytes() == b"abcd"


def test_upload_deduplicates_identical_content(tmp_path, monkeypatch):
    """A repeated upload of identical content is detected as a duplicate."""

    monkeypatch.setattr(
        "lensnode.datasource_sync.convert_managed_workspace",
        lambda command, workspace_path: {"status": "success"},
    )
    content = b"same document bytes"
    result = upload_managed_workspace(
        {
            "datasource_uuid": "uuid-dedupe",
            "filename": "report.pdf",
            "content_base64": base64.b64encode(content).decode(),
        },
        workspace_path=tmp_path,
    )
    digest = result["sha256"]
    assert digest == source_sha256_bytes(content)

    duplicate = prepare_managed_upload(
        {
            "datasource_uuid": "uuid-dedupe",
            "task_id": "task-dedupe",
            "filename": "report.pdf",
            "total_bytes": len(content),
            "sha256": digest,
        },
        workspace_path=tmp_path,
    )
    assert duplicate["duplicate"] is True
    assert duplicate["duplicate_path"] == "report.pdf"
    assert duplicate["duplicate_filename"] == "report.pdf"


def test_upload_index_forgets_overwritten_path(tmp_path, monkeypatch):
    """Replacing a file drops the index entry for its previous content."""

    monkeypatch.setattr(
        "lensnode.datasource_sync.convert_managed_workspace",
        lambda command, workspace_path: {"status": "success"},
    )
    first = upload_managed_workspace(
        {
            "datasource_uuid": "uuid-overwrite",
            "filename": "report.pdf",
            "content_base64": base64.b64encode(b"first").decode(),
        },
        workspace_path=tmp_path,
    )
    upload_managed_workspace(
        {
            "datasource_uuid": "uuid-overwrite",
            "filename": "report.pdf",
            "content_base64": base64.b64encode(b"second").decode(),
        },
        workspace_path=tmp_path,
    )

    root = tmp_path / "datasources" / "uuid-overwrite"
    assert find_duplicate_upload(root, first["sha256"]) is None
    entries = read_upload_index(root)["entries"]
    assert source_sha256_bytes(b"second") in entries


def test_delete_upload_removes_index_entry(tmp_path, monkeypatch):
    """Deleting an upload also forgets its content index entry."""

    monkeypatch.setattr(
        "lensnode.datasource_sync.convert_managed_workspace",
        lambda command, workspace_path: {"status": "success"},
    )
    content = b"deletable content"
    result = upload_managed_workspace(
        {
            "datasource_uuid": "uuid-delete",
            "filename": "report.pdf",
            "content_base64": base64.b64encode(content).decode(),
        },
        workspace_path=tmp_path,
    )
    delete_datasource_upload(
        {
            "datasource_uuid": "uuid-delete",
            "filename": "report.pdf",
            "upload_version": 1,
        },
        workspace_path=tmp_path,
    )
    root = tmp_path / "datasources" / "uuid-delete"
    assert find_duplicate_upload(root, result["sha256"]) is None


def test_upload_managed_workspace_consumes_staged_file(tmp_path, monkeypatch):
    """A chunked transfer's staged part becomes the stored upload."""

    monkeypatch.setattr(
        "lensnode.datasource_sync.convert_managed_workspace",
        lambda command, workspace_path: {"status": "success"},
    )
    content = b"%PDF-1.4 staged payload"
    command = {
        "datasource_uuid": "uuid-staged",
        "task_id": "task-staged",
        "filename": "report.pdf",
        "total_bytes": len(content),
        "sha256": source_sha256_bytes(content),
        "upload_version": 1,
    }
    state = prepare_managed_upload(command, workspace_path=tmp_path)
    assert (
        append_managed_upload_chunk(state["part_path"], 0, content)
        == len(content)
    )

    result = upload_managed_workspace(
        command,
        workspace_path=tmp_path,
        staged_path=state["part_path"],
    )

    root = tmp_path / "datasources" / "uuid-staged"
    assert result["uploaded"] == "report.pdf"
    assert result["sha256"] == source_sha256_bytes(content)
    assert (root / "report.pdf").read_bytes() == content
    assert not Path(state["part_path"]).exists()
