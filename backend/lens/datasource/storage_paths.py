"""Factories for control-plane datasource media keys and node target references."""

from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from django.conf import settings


_NAMESPACE = "tenants"
_DATASOURCES = "datasources"
_INVALID_STORAGE_PATH = "DATASOURCE_STORAGE_PATH_INVALID"


@dataclass(frozen=True)
class DatasourceMediaPaths:
    """Build media paths for a datasource using its authenticated owner."""

    media: Path
    prefix: PurePosixPath

    @classmethod
    def for_datasource(cls, datasource):
        """Bind datasource storage to the owner recorded by Django."""

        tenant = datasource.tenant_id
        scope = PurePosixPath(_NAMESPACE, str(tenant)) if tenant else PurePosixPath()
        return cls(Path(settings.MEDIA_ROOT).resolve(), scope / _DATASOURCES / str(datasource.uuid))

    def item_key(self, item_id):
        """Build the persisted key for one datasource item."""

        return str(self.prefix / "items" / self._identifier(item_id))

    def version_key(self, version_id):
        """Build the persisted key for an immutable version."""

        return str(self.prefix / "versions" / self._identifier(version_id))

    def resolve_key(self, storage_key):
        """Locate data by its stored key while enforcing storage ownership."""

        key = PurePosixPath(storage_key or "")
        if key.is_absolute() or ".." in key.parts or not key.parts:
            raise ValueError(_INVALID_STORAGE_PATH)
        if key.parts[0] == _NAMESPACE and not key.is_relative_to(self.prefix):
            raise ValueError(_INVALID_STORAGE_PATH)
        path = self.media / key
        try:
            if path.resolve() != path:
                raise ValueError(_INVALID_STORAGE_PATH)
        except (OSError, RuntimeError) as exc:
            raise ValueError(_INVALID_STORAGE_PATH) from exc
        return path

    @staticmethod
    def _identifier(value):
        """Validate a single identifier before making it a path segment."""

        segment = str(value)
        if not segment or segment in {".", ".."} or "/" in segment or "\\" in segment:
            raise ValueError(_INVALID_STORAGE_PATH)
        return segment


@dataclass(frozen=True)
class NodeDatasourcePaths:
    """Build configured target references; LensNode resolves actual local storage."""

    workspace: str

    @classmethod
    def for_workspace(cls, workspace):
        """Bind references to a workspace as reported by LensNode."""

        return cls(str(workspace or "").strip().rstrip("/"))

    def default_target(self, datasource_uuid):
        """Build a legacy-compatible default target reference."""

        if not self.workspace:
            raise ValueError("LENS_SOURCE_WORKSPACE_PATH_INVALID")
        return f"{self.workspace}/{_DATASOURCES}/{datasource_uuid}"

    def configured_target(self, value):
        """Normalize a configured target without accepting the reserved namespace."""

        raw = str(value or "").strip()
        if not self.workspace.startswith("/"):
            raise ValueError("LENS_SOURCE_WORKSPACE_PATH_INVALID")
        if not raw or raw == self.workspace:
            raise ValueError("LENS_SOURCE_TARGET_PATH_REQUIRED")
        if raw.startswith(f"{self.workspace}/"):
            raw = raw[len(self.workspace) + 1:]
        path = PurePosixPath(raw)
        if path.is_absolute() or ".." in path.parts or path.parts[:1] == (_NAMESPACE,):
            raise ValueError("LENS_SOURCE_TARGET_PATH_INVALID")
        return f"{self.workspace}/{path.as_posix()}"
