"""Record ready datasource versions after successful processing."""

import shutil
import uuid
from django.db import transaction

from ..models import DataSourceVersion
from .storage_paths import DatasourceMediaPaths


@transaction.atomic
def record_datasource_versions(datasource):
    """Record a ready version for each active child after conversion."""

    paths = DatasourceMediaPaths.for_datasource(datasource)
    versions = []
    for item in datasource.items.filter(status="active").select_for_update():
        version_uuid = uuid.uuid4()
        version_name = version_uuid.hex
        version_key = paths.version_key(version_uuid)
        source = paths.resolve_key(item.storage_key)
        target = paths.resolve_key(version_key)
        if not source.is_dir():
            raise ValueError("DATASOURCE_SOURCE_UNAVAILABLE")
        shutil.copytree(source, target, symlinks=True)
        version = DataSourceVersion.objects.create(
            uuid=version_uuid,
            item=item,
            version=version_name,
            storage_key=version_key,
            status="ready",
        )
        item.current_version = version_name
        item.save(update_fields=["current_version", "updated_at"])
        versions.append(version)
    return versions
