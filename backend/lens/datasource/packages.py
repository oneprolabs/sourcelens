"""Transfer frozen datasource versions to remote execution nodes."""

import os
import tempfile
import zipfile
from pathlib import Path

from .storage_paths import DatasourceMediaPaths


MAX_DATASOURCE_BYTES = 1024 * 1024 * 1024
MAX_DATASOURCE_FILES = 100000


def run_datasource_snapshots(run):
    """Describe selected versions without exposing node-local paths."""

    rows = list(run.session.datasource_snapshots.select_related(
        "version", "datasource"
    ))
    result = []
    for row in rows:
        result.append({
            "snapshot_uuid": str(row.uuid),
            "version_uuid": str(row.version.uuid) if row.version_id else "",
            "datasource_uuid": str(row.datasource.uuid),
            "datasource_name": row.datasource.name,
            "mount_name": row.mount_name,
            "target_path": (
                row.datasource.target_path
                if row.datasource.source_type
                == row.datasource.SourceType.MANAGED_WORKSPACE
                else ""
            ),
            "required": row.required,
        })
    return result


def datasource_version_archive(version):
    """Package one version with bounded size and no escaping links."""

    paths = DatasourceMediaPaths.for_datasource(version.item.datasource)
    root = paths.resolve_key(version.storage_key)
    if not root.is_dir():
        raise ValueError("DATASOURCE_TARGET_UNAVAILABLE")
    archive = tempfile.TemporaryFile()
    count = total = 0
    try:
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_STORED) as bundle:
            for directory, dirs, files in os.walk(root, followlinks=False):
                for name in dirs + files:
                    path = Path(directory) / name
                    if path.is_symlink():
                        raise ValueError("DATASOURCE_ARCHIVE_LINK_UNSUPPORTED")
                    if path.is_dir():
                        continue
                    if not path.is_file():
                        raise ValueError("DATASOURCE_ARCHIVE_FILE_INVALID")
                    count += 1
                    total += path.stat().st_size
                    if (count > MAX_DATASOURCE_FILES
                            or total > MAX_DATASOURCE_BYTES):
                        raise ValueError("DATASOURCE_ARCHIVE_LIMIT_EXCEEDED")
                    bundle.write(path, path.relative_to(root).as_posix())
        archive.seek(0)
        return archive
    except BaseException:
        archive.close()
        raise
