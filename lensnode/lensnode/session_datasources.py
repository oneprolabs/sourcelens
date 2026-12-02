"""Materialize Run-bound datasource versions from local LensNode storage."""

import os
import shutil
import tempfile
import uuid
from contextlib import nullcontext
from pathlib import Path

from .session_workspace import session_lock
from .tenant_storage import TenantPaths, _contains_readable_file, is_tenant_storage_path, locate_datasource


def materialize_datasources(
    config, command, runtime_root, cancel_event=None, on_activity=None,
):
    """Link selected local datasource directories into the Run workspace."""

    snapshots = command.get("datasource_snapshots") or []
    if not snapshots:
        return []
    paths = TenantPaths.for_config(config)
    target = _session_workspace_target(command, paths, runtime_root)
    destination = paths.session_sources(target)
    directories = []
    names = set()
    skipped = []

    def check_activity():
        """Stop cancelled downloads and report measurable progress."""

        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError("RUN_CANCELLED")
        if on_activity is not None:
            on_activity()

    # Delegated Runs are transient scratch and own no Session workspace, so
    # they must not take (or create) a Session lock.
    lock_context = (
        session_lock(config, command["session_uuid"])
        if command.get("session_uuid") and not command.get("parent_run_uuid")
        else nullcontext()
    )
    with lock_context:
        with tempfile.TemporaryDirectory(dir=runtime_root) as temporary:
            staging = Path(temporary) / "workspace"
            sources = paths.session_sources(staging)
            sources.mkdir(parents=True)
            missing = []
            for snapshot in snapshots:
                check_activity()
                name = snapshot["mount_name"]
                if (not name or name in {".", ".."} or "/" in name
                        or "\\" in name or name in names):
                    raise ValueError("SESSION_MOUNT_NAME_CONFLICT")
                names.add(name)
                datasource_uuid = snapshot.get("datasource_uuid")
                local_target = locate_datasource(paths, datasource_uuid)
                if local_target is None and paths.tenant_uuid is not None:
                    local_target = locate_datasource(paths.legacy, datasource_uuid)
                if local_target is None and snapshot.get("target_path"):
                    try:
                        permitted_root = paths.legacy_workspace
                        raw = Path(snapshot["target_path"])
                        if is_tenant_storage_path(permitted_root, raw):
                            raise ValueError("Reserved Tenant directory")
                        candidate = raw.resolve()
                        candidate.relative_to(permitted_root.resolve())
                        if candidate.is_dir() and _contains_readable_file(candidate):
                            local_target = candidate
                    except (OSError, ValueError, RuntimeError):
                        local_target = None
                if local_target is not None:
                    staged_link = sources / name
                    # Staged links resolve from their final Session location.
                    relative_target = Path(
                        os.path.relpath(local_target, destination)
                    )
                    staged_link.symlink_to(
                        relative_target, target_is_directory=True,
                    )
                    directories.append({
                        "name": name,
                        "path": str(destination / name),
                    })
                    continue
                missing.append((snapshot, name))
            check_activity()
            # Mirror the control plane: an empty source is skipped as long as
            # another source mounted, so one empty datasource never blocks a
            # question the remaining sources can still answer. A required
            # empty source is fatal only when nothing else mounted.
            if not directories:
                fatal = [
                    item for item in missing
                    if item[0].get("required", True)
                ]
                if fatal:
                    raise RuntimeError(
                        "DATASOURCE_TARGET_UNAVAILABLE:"
                        + str(fatal[0][0].get("datasource_uuid") or "")
                    )
            skipped.extend(name for _, name in missing)
            if target.is_symlink():
                raise ValueError("SESSION_WORKSPACE_PATH_INVALID")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.mkdir(parents=True, exist_ok=True)
            destination = paths.session_sources(target)
            destination.mkdir(exist_ok=True)
            for link in sources.iterdir():
                existing = destination / link.name
                if existing.exists() or existing.is_symlink():
                    if existing.is_symlink() or existing.is_file():
                        existing.unlink()
                    else:
                        shutil.rmtree(existing)
                shutil.move(str(link), str(existing))
    command["target_dirs"] = directories
    command["workspace_path"] = str(target)
    return skipped


def _session_workspace_target(command, paths, runtime_root):
    """Return the selected Session workspace or transient delegated workspace."""

    if command.get("parent_run_uuid"):
        return Path(runtime_root)
    session_uuid = command.get("session_uuid")
    if session_uuid:
        return paths.session(session_uuid)
    target_dirs = command.get("target_dirs") or []
    candidate = target_dirs[0].get("path") if target_dirs else ""
    if candidate:
        try:
            resolved = Path(candidate).resolve()
            if resolved != paths.sessions and resolved.is_relative_to(paths.sessions):
                return resolved
        except (OSError, ValueError, RuntimeError):
            pass
    return paths.session(str(uuid.UUID(command["run_uuid"])))


def local_datasource_target(datasource_uuid, workspace_root):
    """Locate an existing local datasource using the storage factory."""

    return locate_datasource(TenantPaths.for_workspace(workspace_root), datasource_uuid)


def default_datasource_target(datasource_uuid, workspace_root):
    """Return the deterministic directory used for a first sync."""

    try:
        return TenantPaths.for_workspace(workspace_root).datasource(datasource_uuid)
    except (ValueError, OSError, RuntimeError):
        return None
