"""Validated assistant datasource configuration."""

from rest_framework import serializers

from accounts.access import get_user_tenant

from ..models import AssistantDataSourceBinding, DataSource, DataSourceItem, ScheduledTask
from ..plugins.registry import installed_plugin


class BindingInput(serializers.Serializer):
    """Resolve public resource IDs without accepting filesystem paths."""

    datasource_uuid = serializers.SlugRelatedField(
        source="datasource", slug_field="uuid",
        queryset=DataSource.objects.filter(status="active"),
    )
    item_uuid = serializers.SlugRelatedField(
        source="item", slug_field="uuid", required=False, allow_null=True,
        queryset=DataSourceItem.objects.filter(status="active"),
    )
    mount_name = serializers.RegexField(
        r"^[A-Za-z0-9][A-Za-z0-9_-]*$", max_length=120
    )
    required = serializers.BooleanField(default=True)

    def __init__(self, *args, **kwargs):
        """Limit datasource choices to the caller's tenant."""

        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        tenant = get_user_tenant(getattr(request, "user", None))
        if tenant is not None:
            self.fields["datasource_uuid"].queryset = (
                DataSource.objects.filter(
                    status="active",
                    tenant=tenant,
                )
            )

    def validate(self, attrs):
        """Reject resources belonging to another datasource."""
        item = attrs.get("item")
        if item and item.datasource_id != attrs["datasource"].pk:
            raise serializers.ValidationError("DATASOURCE_ITEM_MISMATCH")
        if item and attrs["datasource"].plugin_key:
            plugin = installed_plugin(attrs["datasource"].plugin_key)
            if (plugin.datasource or {}).get("supports_item_selection") is False:
                attrs["item"] = None
        return attrs


class DatasourceBindingsField(serializers.Field):
    """Read and replace a complete set of assistant bindings."""

    def to_internal_value(self, data):
        """Validate the full selection before any database mutation."""
        serializer = BindingInput(
            data=data,
            many=True,
            context=getattr(self.parent, "context", {}),
        )
        serializer.is_valid(raise_exception=True)
        rows = serializer.validated_data
        mounts = [row["mount_name"] for row in rows]
        resources = [(row["datasource"].pk, getattr(row.get("item"), "pk", None))
                     for row in rows]
        if len(set(mounts)) != len(rows) or len(set(resources)) != len(rows):
            raise serializers.ValidationError("DUPLICATE_DATASOURCE_BINDING")
        return rows

    def to_representation(self, manager):
        """Expose names for display and UUIDs for stable selection."""
        rows = list(manager.select_related("datasource", "item"))
        include_status = self.context.get("include_datasource_display", False)
        statuses = (
            _binding_display_statuses(rows, manager.instance.tenant_id)
            if include_status else {}
        )
        return [{
            "uuid": str(row.uuid),
            "datasource_uuid": str(row.datasource.uuid),
            "datasource_name": row.datasource.name,
            "source_type": row.datasource.source_type,
            "plugin_key": row.datasource.plugin_key,
            "item_uuid": str(row.item.uuid) if row.item else None,
            "item_name": row.item.name if row.item else None,
            "item_names": (
                list(row.datasource.items.filter(status="active").values_list(
                    "name", flat=True
                ))
                if row.item is None else []
            ),
            "mount_name": row.mount_name,
            "required": row.required,
            **({"display_status": statuses.get(row.datasource_id)} if include_status else {}),
        } for row in rows]


def _binding_display_statuses(rows, tenant_id):
    """Return source-level display states without including errors or remote configuration."""

    sources = {
        row.datasource_id: row.datasource for row in rows
        if row.datasource.tenant_id == tenant_id
    }
    sync_ids = [
        source.uuid for source in sources.values()
        if source.status == DataSource.Status.ACTIVE
        and source.source_type not in (DataSource.SourceType.UPLOAD, DataSource.SourceType.MANAGED_WORKSPACE)
    ]
    latest = {}
    if sync_ids:
        schedules = ScheduledTask.objects.filter(
            task_type=ScheduledTask.TaskType.SOURCE_SYNC, target_type="datasource", target_id__in=sync_ids,
        ).order_by("-updated_at", "-uuid").values_list("target_id", "last_status")
        for uuid, status in schedules:
            latest.setdefault(uuid, status)

    statuses = {}
    for pk, source in sources.items():
        if source.status == DataSource.Status.DISABLED:
            statuses[pk] = "disabled"
        elif source.source_type == DataSource.SourceType.MANAGED_WORKSPACE:
            statuses[pk] = source.availability_status or "unknown"
        elif source.source_type != DataSource.SourceType.UPLOAD:
            state = latest.get(source.uuid)
            if state == ScheduledTask.Status.RUNNING:
                statuses[pk] = "syncing"
            elif source.last_error or state == ScheduledTask.Status.FAILED:
                statuses[pk] = "sync_failed"
            elif source.last_synced_at or state == ScheduledTask.Status.SUCCESS:
                statuses[pk] = "synced"
            else:
                statuses[pk] = "not_synced"
    return statuses


def replace_datasource_bindings(assistant, rows):
    """Replace validated bindings inside the caller's transaction."""
    if rows is None:
        return
    assistant.datasource_bindings.all().delete()
    AssistantDataSourceBinding.objects.bulk_create([
        AssistantDataSourceBinding(assistant=assistant, **row) for row in rows
    ])
