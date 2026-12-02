"""Validated Session and Run workspace paths and lifecycle operations."""

import fcntl
import os
from contextlib import contextmanager

from .tenant_storage import RunResourcePaths, TenantPaths


def sessions_root(config):
    """Return the node-local root containing all Session workspaces."""

    return TenantPaths.for_config(config).sessions


def session_root(config, session_uuid):
    """Return a validated Session root."""

    return TenantPaths.for_config(config).session(session_uuid)


def run_root(config, session_uuid, run_uuid):
    """Return a validated per-Run path for Session lifecycle operations."""

    return TenantPaths.for_config(config).run(run_uuid, session_id=session_uuid, strict=True)


@contextmanager
def session_lock(config, session_uuid, *, create=True):
    """Serialize Session setup, execution admission, and cleanup."""

    paths = TenantPaths.for_config(config)
    root = paths.session(session_uuid)
    lock_path = paths.session_lock(root)
    lock_path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    descriptor = os.open(
        lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600,
    )
    with os.fdopen(descriptor, "a+") as handle:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("SESSION_WORKSPACE_BUSY") from exc
        try:
            root = paths.session(session_uuid)
            if create:
                root.mkdir(parents=True, mode=0o700, exist_ok=True)
            yield root
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _remove_tree_without_following_links(path):
    """Remove a path while treating every symlink as a leaf."""

    if path.is_symlink():
        path.unlink(missing_ok=True)
        return
    if not path.exists():
        return
    for child in path.iterdir():
        if child.is_symlink():
            child.unlink(missing_ok=True)
        elif child.is_dir():
            _remove_tree_without_following_links(child)
        else:
            child.unlink(missing_ok=True)
    path.rmdir()


def cleanup_run(config, session_uuid, run_uuid):
    """Remove disposable Run files while preserving retained resources."""

    run = run_root(config, session_uuid, run_uuid)
    if not run.exists():
        return False
    for path in RunResourcePaths(run).disposable:
        _remove_tree_without_following_links(path)
    return True


def cleanup_session(config, session_uuid):
    """Remove one Session workspace without following datasource links."""

    with session_lock(config, session_uuid, create=False) as root:
        if root.exists():
            _remove_tree_without_following_links(root)
        return True
