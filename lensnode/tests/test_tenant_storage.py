"""Verify selection of tenant directories for datasource commands."""

from uuid import uuid4

import pytest

from lensnode.datasource_sync import DataSourceSyncError
from lensnode.runtime_resources import cleanup_stale_runtime_resources
from lensnode.tenant_storage import datasource_command


def test_datasource_command_prefers_tenant_and_preserves_legacy(tmp_path):
    first, second = str(uuid4()), str(uuid4())
    identifier = str(uuid4())
    command = {"datasource_uuid": identifier, "source_type": "git"}

    def route(tenant):
        return datasource_command(tmp_path, {**command, "tenant_uuid": tenant})["target_path"]

    first_root = tmp_path / "tenants" / first / "datasources" / identifier
    second_root = tmp_path / "tenants" / second / "datasources" / identifier
    assert route(first) == str(first_root)
    assert route(second) == str(second_root)
    legacy = tmp_path / "datasources" / identifier
    legacy.mkdir(parents=True)
    (legacy / "document.md").write_text("legacy")
    assert route(first) == str(legacy)
    first_root.mkdir(parents=True)
    assert route(first) == str(first_root)


def test_managed_and_generic_commands_cannot_select_reserved_directory(tmp_path):
    foreign = tmp_path / "tenants" / str(uuid4()) / "datasources"
    foreign.mkdir(parents=True)
    alias = tmp_path / "alias"
    alias.symlink_to(foreign, target_is_directory=True)
    for raw in (foreign, alias):
        for command in ({}, {"tenant_uuid": str(uuid4()), "source_type": "managed_workspace"}):
            with pytest.raises(DataSourceSyncError, match="LENS_SOURCE_TARGET_PATH_INVALID"):
                datasource_command(tmp_path, {**command, "target_path": str(raw)})


def test_runtime_sweep_does_not_follow_session_directory_alias(tmp_path):
    namespace = tmp_path / "tenants"
    first, second = namespace / str(uuid4()), namespace / str(uuid4())
    session = second / "sessions" / str(uuid4())
    run = session / "runs" / str(uuid4())
    run.mkdir(parents=True)
    (first / "sessions").mkdir(parents=True)
    (first / "sessions" / session.name).symlink_to(session, target_is_directory=True)

    assert cleanup_stale_runtime_resources(first, max_age_s=0) == 0
    assert run.is_dir()


def test_factory_keeps_workspace_runtime_and_checkpoint_ownership(tmp_path):
    from types import SimpleNamespace

    from lensnode.tenant_storage import TenantPaths

    tenant, session, run, child, source = (str(uuid4()) for _ in range(5))
    config = SimpleNamespace(workspace_path=tmp_path / "workspace", runtime_path=tmp_path / "runtime")
    paths = TenantPaths.for_config(config, tenant)
    workspace = config.workspace_path / "tenants" / tenant
    runtime = config.runtime_path / "tenants" / tenant
    parent = runtime / "sessions" / session / "runs" / run
    assert paths.datasource(source) == workspace / "datasources" / source
    assert paths.run(run, session_id=session) == parent
    assert paths.run(child, parent_session_id=session, parent_run_uuid=run) == parent / "delegations" / child
    assert paths.checkpoint_database(tmp_path / "legacy") == workspace / "checkpoints" / "lensnode.sqlite"
    assert TenantPaths.for_config(config).checkpoint_database(tmp_path / "legacy") == (
        tmp_path / "legacy" / "lensnode.sqlite"
    )
