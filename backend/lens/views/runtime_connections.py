"""Manage tenant connections without accepting executable or credential input."""

from django.db import IntegrityError, transaction
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.response import Response

from accounts.audit import record_audit
from accounts.delegation import get_active_delegation

from ..assistant_management import management_tenant
from ..models import RuntimeConnection
from ..runtime_connections import connection_nodes
from .base import BaseAuthenticatedViewSet


class RuntimeConnectionSerializer(serializers.ModelSerializer):
    """Edit a named local runtime connection with an optional authorized target."""

    lensnode_uuid = serializers.UUIDField(required=False, allow_null=True, source="lensnode.uuid")
    lensnode_name = serializers.CharField(source="lensnode.name", read_only=True, default=None)

    class Meta:
        model = RuntimeConnection
        fields = (
            "uuid",
            "name",
            "runtime_id",
            "lensnode_uuid",
            "lensnode_name",
            "allow_subscription",
            "enabled",
            "version",
        )
        read_only_fields = ("uuid", "version")

    def validate(self, attrs):
        """Restrict engine choice and pin only an approved ordinary LensNode."""

        runtime_id = attrs.get("runtime_id", getattr(self.instance, "runtime_id", None))
        if self.instance and runtime_id != self.instance.runtime_id:
            raise serializers.ValidationError({"runtime_id": "Create another connection to change its runtime."})
        if attrs.get("allow_subscription", getattr(self.instance, "allow_subscription", False)) and (
            runtime_id != RuntimeConnection.Runtime.CODEX
        ):
            raise serializers.ValidationError({"allow_subscription": "Only Codex ACP supports personal subscriptions."})
        if "lensnode" in attrs:
            node_uuid = attrs["lensnode"]["uuid"]
            node = connection_nodes(self.context["tenant"].pk).filter(uuid=node_uuid).first() if node_uuid else None
            if node_uuid and node is None:
                raise serializers.ValidationError({"lensnode_uuid": "This LensNode is unavailable."})
            attrs["lensnode"] = node
        if self.instance and any(getattr(self.instance, key) != value for key, value in attrs.items()):
            attrs["version"] = self.instance.version + 1
        return attrs


class RuntimeConnectionViewSet(BaseAuthenticatedViewSet):
    """Manage runtime connections in the current tenant."""

    serializer_class = RuntimeConnectionSerializer
    lookup_field = "uuid"
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        """Keep connection reads and writes within the managed tenant."""

        if getattr(self, "swagger_fake_view", False):
            return RuntimeConnection.objects.none()
        tenant = management_tenant(self.request, write=self.request.method == "PATCH")
        rows = RuntimeConnection.objects.filter(tenant=tenant).select_related("lensnode")
        return rows.select_for_update(of=("self",)) if self.request.method == "PATCH" else rows

    def get_serializer_context(self):
        """Supply tenant context for target validation."""

        context = super().get_serializer_context()
        if not getattr(self, "swagger_fake_view", False):
            context["tenant"] = management_tenant(self.request, write=self.request.method in {"POST", "PATCH"})
        return context

    @transaction.atomic
    def partial_update(self, request, *args, **kwargs):
        """Serialize connection version changes and authorization checks."""

        return super().partial_update(request, *args, **kwargs)

    def perform_create(self, serializer):
        """Create the connection in the authorized tenant."""

        self._save(serializer, "created", tenant=serializer.context["tenant"])

    def perform_update(self, serializer):
        """Record configuration changes without logging request values."""

        self._save(serializer, "updated")

    @transaction.atomic
    def _save(self, serializer, event, **kwargs):
        try:
            with transaction.atomic():
                connection = serializer.save(**kwargs)
        except IntegrityError as exc:
            raise serializers.ValidationError({"name": "A runtime connection with this name already exists."}) from exc
        delegation = get_active_delegation(self.request.user)
        record_audit(
            request=self.request,
            action=f"runtime_connection.{event}",
            tenant=connection.tenant,
            actor=delegation.platform_user if delegation else self.request.user,
            delegation=delegation,
            resource_type="runtime_connection",
            resource_id=connection.uuid,
        )

    @action(detail=False, methods=["get"], url_path="targets")
    def targets(self, request):
        """List existing nodes the tenant may choose; personal nodes stay hidden."""

        tenant = management_tenant(request)
        return Response(list(connection_nodes(tenant.pk).order_by("name", "uuid").values("uuid", "name")))
