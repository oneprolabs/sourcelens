"""Build node-local resource paths from authenticated control-plane identifiers."""

import hashlib
import re
from copy import copy
from dataclasses import dataclass, is_dataclass, replace
from pathlib import Path
from uuid import UUID


_NAMESPACE = "tenants"
_SESSION_DIR = "sessions"
_RUN_DIR = "runs"
_DATASOURCE_DIR = "datasources"
_CHECKPOINT_FILE = "lensnode.sqlite"
_SESSION_IDENTIFIER = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$", re.IGNORECASE,
)
_RUN_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


def _uuid(value, label):
    """Normalize a control-plane UUID."""

    try:
        return str(UUID(str(value)))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError(f"Invalid {label} identifier") from exc


def _unaliased(path, message):
    """Reject a path that resolves through a storage alias."""

    if path.resolve() != path:
        raise ValueError(message)
    return path


@dataclass(frozen=True)
class RunResourcePaths:
    """Named directories inside a Run's already selected workspace."""

    root: Path

    @property
    def skills(self):
        return self.root / "skills"

    @property
    def mcp(self):
        return self.root / "mcp"

    @property
    def artifacts(self):
        return self.root / "conversation-artifacts"

    @property
    def subject_documents(self):
        return self.root / "subject-documents"

    @property
    def disposable(self):
        return self.root / "tmp", self.artifacts, self.subject_documents


@dataclass(frozen=True)
class TenantPaths:
    """Immutable paths for one node storage scope, including the legacy scope."""

    workspace: Path
    runtime: Path
    legacy_workspace: Path
    tenant_uuid: str | None = None

    @classmethod
    def from_roots(cls, workspace, runtime=None, *, tenant_uuid=None):
        """Build a scope from the node's configured, unscoped roots."""

        workspace = Path(workspace).resolve()
        runtime = Path(runtime).resolve() if runtime else workspace
        if tenant_uuid is None:
            return cls(workspace, runtime, workspace)
        tenant = _uuid(tenant_uuid, "Tenant")

        def scope(base):
            namespace = base / _NAMESPACE
            if namespace.is_symlink():
                raise ValueError("Invalid Tenant workspace")
            return _unaliased(namespace / tenant, "Invalid Tenant workspace")

        return cls(scope(workspace), scope(runtime), workspace, tenant)

    @classmethod
    def for_config(cls, config, tenant_uuid=None):
        """Use the scope attached at admission or build it from node configuration."""

        paths = getattr(config, "storage_paths", None)
        if isinstance(paths, cls):
            if tenant_uuid is not None and _uuid(tenant_uuid, "Tenant") != paths.tenant_uuid:
                raise ValueError("Invalid Tenant workspace")
            return paths
        return cls.from_roots(
            config.workspace_path, getattr(config, "runtime_path", None), tenant_uuid=tenant_uuid,
        )

    @classmethod
    def for_workspace(cls, value):
        """Adapt older in-process callers which pass an already selected workspace."""

        if isinstance(value, cls):
            return value
        root = Path(value).absolute()
        if root.parent.name == _NAMESPACE:
            try:
                tenant = _uuid(root.name, "Tenant")
            except ValueError:
                pass
            else:
                if tenant == root.name:
                    return cls.from_roots(root.parent.parent, tenant_uuid=tenant)
        return cls.from_roots(root)

    @property
    def namespace(self):
        """Return the reserved namespace under the node workspace."""

        return self.legacy_workspace / _NAMESPACE

    @property
    def legacy(self):
        """Return the unscoped workspace for explicit legacy lookups."""

        return self.from_roots(self.legacy_workspace)

    @property
    def datasources(self):
        """Return the root for node-managed datasource copies."""

        return self.workspace / _DATASOURCE_DIR

    def datasource(self, datasource_id, *, legacy_name=False):
        """Return the canonical datasource directory or a validated legacy name."""

        if legacy_name:
            identifier = str(datasource_id or "")
            if not identifier or identifier in {".", ".."} or Path(identifier).name != identifier or "\\" in identifier:
                raise ValueError("Invalid Datasource identifier")
        else:
            identifier = _uuid(datasource_id, "Datasource")
        return _unaliased(self.datasources / identifier, "Invalid Tenant datasource directory")

    @property
    def sessions(self):
        """Return the root for durable session workspaces."""

        return _unaliased(self.runtime / _SESSION_DIR, "Session root cannot be a symlink")

    def session(self, session_uuid):
        """Return one validated session directory."""

        identifier = str(session_uuid or "").strip()
        if not _SESSION_IDENTIFIER.fullmatch(identifier):
            raise ValueError("Invalid Session identifier")
        return _unaliased(self.sessions / identifier, "Session workspace path is invalid")

    @staticmethod
    def session_metadata(session):
        """Return the metadata file in a selected Session workspace."""

        return _unaliased(session / "session.json", "Session workspace path is invalid")

    def session_sources(self, session):
        """Return the source-mount directory below a selected session or scratch root."""

        return _unaliased(session / "sources", "Session workspace path is invalid")

    def session_lock(self, session):
        """Return the lock file corresponding to one session."""

        directory = _unaliased(self.runtime / ".session-locks", "Session lock directory is invalid")
        return directory / f"{session.name}.lock"

    @property
    def runtime_cache(self):
        """Return the cache root for materialized runtime resources."""

        return self.runtime / ".sourcelens" / "cache"

    def skill_cache(self, skill_uuid):
        """Return the cache directory for one Skill."""

        return _unaliased(self.runtime_cache / "skills", "Skill cache path is invalid") / _uuid(skill_uuid, "Skill")

    @property
    def scratch_runs(self):
        """Return the legacy Run scratch root within this scope."""

        return _unaliased(self.runtime / ".sourcelens" / "runtime" / _RUN_DIR, "Runtime root escapes workspace")

    def run(self, run_uuid, *, session_id=None, parent_session_id=None, parent_run_uuid=None, strict=False):
        """Return a top-level, delegated, or scratch Run directory."""

        identifier = str(run_uuid).strip()
        pattern = _SESSION_IDENTIFIER if strict else _RUN_IDENTIFIER
        if not pattern.fullmatch(identifier):
            raise ValueError("Invalid Run identifier")
        if parent_run_uuid and parent_session_id:
            runs = self.delegations(self.run(parent_run_uuid, session_id=parent_session_id))
        elif session_id:
            session = self.session(session_id) if strict else self.sessions / _uuid(session_id, "Session")
            runs = session / _RUN_DIR
        else:
            runs = self.scratch_runs
        return _unaliased(runs / identifier, "Run runtime path cannot be a symlink or escape runtime root")

    def session_run_entries(self, run_uuid="*"):
        """Enumerate Run paths for node maintenance."""

        return self.sessions.glob(f"*/{_RUN_DIR}/{run_uuid}")

    @staticmethod
    def delegations(run):
        """Return the directory for a Run's delegated children."""

        return _unaliased(run / "delegations", "Delegation path is invalid")

    @staticmethod
    def keeps_runtime(root):
        """Return whether a completed Run's workspace should be retained."""

        parts = root.parts
        return _SESSION_DIR in parts and _RUN_DIR in parts and "delegations" not in parts

    def plugin_state(self, run_uuid):
        """Return the private plugin state for a Run."""

        digest = hashlib.sha256(str(run_uuid).encode()).hexdigest()
        return _unaliased(self.workspace / ".sourcelens" / "plugin-state" / digest, "plugin state path is invalid")

    @property
    def run_stop_database(self):
        """Return the node-wide database for Run cancellation fences."""

        return self.legacy_workspace / ".lensnode" / "run-stops.sqlite3"

    @property
    def run_execution_locks(self):
        """Return the node-wide directory for Run execution locks."""

        return self.run_stop_database.parent / "run-locks"

    @property
    def conversion_stop_database(self):
        """Return the node-wide database for datasource conversion fences."""

        return self.legacy_workspace / ".lensnode" / "conversion-stops.sqlite3"

    def checkpoint_database(self, legacy_override=None):
        """Build a checkpoint path without applying the legacy override to tenants."""

        if self.tenant_uuid is not None:
            return _unaliased(self.workspace / "checkpoints" / _CHECKPOINT_FILE, "Invalid Tenant checkpoint directory")
        directory = Path(legacy_override) if legacy_override else self.workspace / ".checkpoints"
        return directory / _CHECKPOINT_FILE

    @classmethod
    def from_session_path(cls, path):
        """Recover the scope for tool callers that only have a workspace path."""

        root = Path(path).resolve()
        if _SESSION_DIR not in root.parts:
            return None
        scope = Path(*root.parts[:root.parts.index(_SESSION_DIR)])
        return cls.for_workspace(scope)


def scoped_config(config, tenant_uuid):
    """Attach immutable paths without mutating the node configuration."""

    if tenant_uuid is None:
        return config
    paths = TenantPaths.for_config(config, tenant_uuid)
    overrides = {
        "workspace_path": str(paths.workspace), "runtime_path": str(paths.runtime), "storage_paths": paths,
    }
    if is_dataclass(config):
        return replace(config, **overrides)
    scoped = copy(config)
    for name, value in overrides.items():
        setattr(scoped, name, value)
    return scoped


def storage_roots(workspace):
    """Enumerate legacy and valid tenant scopes for node-owned maintenance."""

    legacy = TenantPaths.from_roots(workspace)
    yield legacy
    namespace = legacy.namespace
    if namespace.is_symlink() or not namespace.is_dir():
        return
    for candidate in namespace.iterdir():
        try:
            paths = TenantPaths.from_roots(legacy.workspace, tenant_uuid=candidate.name)
        except (ValueError, RuntimeError, OSError):
            continue
        if paths.workspace == candidate and candidate.is_dir():
            yield paths


def is_tenant_storage_path(workspace, path):
    """Recognize the reserved tenant namespace and aliases into it."""

    scope = TenantPaths.from_roots(workspace)
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = scope.workspace / candidate
    namespace = scope.namespace
    return candidate.is_relative_to(namespace) or candidate.resolve().is_relative_to(namespace.resolve())


def locate_datasource(paths, datasource_uuid):
    """Locate the newest usable copy for the authorized datasource identifier."""

    try:
        identifier = _uuid(datasource_uuid, "Datasource")
    except ValueError:
        return None
    root = paths.datasources
    if root.is_symlink():
        return None
    candidates = [*root.glob(f"{identifier}-*"), root / identifier]
    candidates = [
        path for path in candidates
        if not path.is_symlink() and path.is_dir() and _contains_readable_file(path)
    ]
    candidates.sort(key=lambda path: path.stat().st_mtime, reverse=True)
    if not candidates:
        return None
    try:
        return _unaliased(candidates[0], "Invalid Tenant datasource directory")
    except (OSError, RuntimeError, ValueError):
        return None


def _contains_readable_file(path):
    """Return whether a directory contains a regular file."""

    try:
        return any(item.is_file() for item in path.rglob("*"))
    except OSError:
        return False


def datasource_command(workspace, message, *, default_target=False):
    """Resolve the datasource scope and target before dispatch to a local worker."""

    from .datasource_sync import DataSourceSyncError

    tenant = message.get("tenant_uuid")
    datasource = message.get("datasource_uuid")
    raw_target = message.get("target_path")
    source_type = message.get("source_type")
    try:
        if raw_target and is_tenant_storage_path(workspace, raw_target):
            raise ValueError("Reserved Tenant directory")
        paths = TenantPaths.from_roots(workspace)
        target = raw_target
        if tenant and datasource and source_type != "managed_workspace":
            paths = TenantPaths.from_roots(workspace, tenant_uuid=tenant)
            scoped = paths.datasource(datasource)
            selected = locate_datasource(paths, datasource)
            if selected is None and not scoped.exists():
                legacy = paths.legacy
                selected = locate_datasource(legacy, datasource)
                if selected is not None:
                    paths = legacy
            target = str(selected or scoped)
        elif default_target and datasource and source_type != "managed_workspace":
            try:
                target = str(locate_datasource(paths, datasource) or paths.datasource(datasource))
            except ValueError:
                pass
        return {**message, "target_path": target, "_datasource_paths": paths}
    except (ValueError, TypeError, OSError, RuntimeError) as exc:
        raise DataSourceSyncError("LENS_SOURCE_TARGET_PATH_INVALID") from exc
