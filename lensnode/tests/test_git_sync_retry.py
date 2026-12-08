import json
import subprocess

import pytest

from lensnode.datasource_manifest import MARKER_FILE, write_datasource_marker
from lensnode.datasource_sync import inspect_datasource_path, sync_datasource


def _git(path, *args):
    """Run Git against a temporary test repository."""

    return subprocess.check_output(["git", "-C", str(path), *args], text=True)


@pytest.fixture
def git_source(tmp_path):
    """Create a local source and a command for its first sync."""

    source = tmp_path / "source"
    source.mkdir()
    _git(source, "init", "-b", "main")
    (source / "README.md").write_text("first revision", encoding="utf-8")
    _commit(source)
    target = tmp_path / "datasource"
    repository = {
        "repo_url": source.as_uri(),
        "branch": "main",
        "target_subdir": "group/repo",
    }
    command = {
        "source_type": "git",
        "datasource_uuid": "datasource-804",
        "target_path": str(target),
        "config": {"repositories": [repository]},
    }
    return source, target, repository, command


def _commit(source):
    """Commit the fixture's current contents."""

    _git(source, "add", "README.md")
    _git(
        source,
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.com",
        "commit",
        "-m",
        "Fixture",
    )


def test_retry_same_git_source_after_correcting_branch(tmp_path, git_source):
    """A failed first clone must not block a corrected retry."""

    source, target, repository, command = git_source
    repository["branch"] = "missing"
    failed = sync_datasource(command, workspace_path=tmp_path)
    assert failed["status"] == "failed"
    assert "LENS_SOURCE_GIT_CLONE_FAILED" in (
        failed["failed_repositories"][0]["error"]
    )
    assert not (target / MARKER_FILE).exists()

    repository["branch"] = "main"
    assert inspect_datasource_path(command, tmp_path)["source_compatible"]
    result = sync_datasource(command, workspace_path=tmp_path)
    assert result["status"] == "success"
    assert (target / "README.md").read_text() == "first revision"

    (target / "local-notes.txt").write_text("keep", encoding="utf-8")
    (source / "README.md").write_text("second revision", encoding="utf-8")
    _commit(source)
    assert sync_datasource(command, workspace_path=tmp_path)["synced"] == 1
    assert (target / "README.md").read_text() == "second revision"
    assert (target / "local-notes.txt").read_text() == "keep"


def test_retry_recovers_legacy_marker_only_root(tmp_path, git_source):
    """A root with just its own prior sync marker can become a container."""

    _, target, repository, command = git_source
    target.mkdir()
    write_datasource_marker(target, command)

    assert inspect_datasource_path(command, tmp_path)["source_compatible"]
    assert sync_datasource(command, workspace_path=tmp_path)["synced"] == 1
    checkout = target / repository["target_subdir"]
    assert (checkout / "README.md").read_text() == "first revision"
    manifest = json.loads((target / "manifest.json").read_text())
    assert manifest["items"][0]["local_path"] == "group/repo/README.md"
    assert sync_datasource(command, workspace_path=tmp_path)["synced"] == 1


@pytest.mark.parametrize(
    "contents", ["user-file", "foreign-marker", "invalid-marker", "unmarked"]
)
def test_retry_preserves_unrecognized_target(tmp_path, git_source, contents):
    """An occupied target with uncertain ownership needs manual recovery."""

    _, target, _, command = git_source
    target.mkdir()
    if contents == "foreign-marker":
        write_datasource_marker(
            target, {**command, "datasource_uuid": "other"}
        )
    elif contents == "invalid-marker":
        (target / MARKER_FILE).write_bytes(b"\xff")
    else:
        if contents == "user-file":
            write_datasource_marker(target, command)
        (target / "notes.txt").write_text("keep", encoding="utf-8")
    before = {path.name: path.read_bytes() for path in target.iterdir()}

    result = sync_datasource(command, workspace_path=tmp_path)

    assert result["status"] == "failed"
    assert "back up and move" in result["failed_repositories"][0]["error"]
    assert {
        path.name: path.read_bytes() for path in target.iterdir()
    } == before
