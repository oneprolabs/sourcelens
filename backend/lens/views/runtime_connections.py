"""Manage tenant connections without accepting executable or credential input."""

from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.response import Response

from accounts.audit import record_audit
from accounts.delegation import get_active_delegation

from ..assistant_management import management_tenant
from ..model_scope import model_queryset
from ..models import Assistant, RuntimeConnection
from ..runtime_capabilities import match_runtime, runtime_requirement
from ..runtime_catalog import (
    INSTANCE_MANAGED,
    MODEL_MODES,
    PLATFORM_MANAGED,
    get_runtime_descriptor,
    runtime_catalog,
    runtime_descriptor,
    supports_model_source,
)
from ..runtime_connections import connection_nodes, subscription_catalog, subscription_catalog_for_node, subscription_nodes
from .base import BaseAuthenticatedViewSet


def supports_interactive_runtime(node, runtime_id, model_source=PLATFORM_MANAGED):
    """Check whether a node can run at least one assistant task on this runtime."""

    return any(
        match_runtime(
            node,
            runtime_requirement(
                task, runtime_id=runtime_id, profile="interactive", model_mode=model_source,
            ),
        )
        for task in Assistant.Capability.values
    )


def gateway_models(tenant):
    """Limit shared runtime connections to tenant-wide active chat models."""

    return model_queryset(tenant).filter(is_active=True, model_type="llm", scope="global")


class RuntimeConnectionSerializer(serializers.ModelSerializer):
    """Edit a named local runtime connection with an optional authorized target."""

    runtime_id = serializers.CharField(max_length=32)
    model_source = serializers.ChoiceField(choices=MODEL_MODES, required=False)
    lensnode_uuid = serializers.UUIDField(required=False, allow_null=True, source="lensnode.uuid")
    lensnode_name = serializers.CharField(source="lensnode.name", read_only=True, default=None)
    subscription_status = serializers.SerializerMethodField()
    subscription_models = serializers.SerializerMethodField()
    runtime_label = serializers.SerializerMethodField()
    runtime_icon = serializers.SerializerMethodField()
    runtime_description = serializers.SerializerMethodField()
    runtime_label_key = serializers.SerializerMethodField()
    runtime_description_key = serializers.SerializerMethodField()
    built_in = serializers.SerializerMethodField()
    assistant_count = serializers.SerializerMethodField()

    class Meta:
        model = RuntimeConnection
        fields = (
            "uuid",
            "name",
            "runtime_id",
            "model_source",
            "default_model_ref",
            "subscription_model_id",
            "runtime_label",
            "runtime_icon",
            "runtime_description",
            "runtime_label_key",
            "runtime_description_key",
            "lensnode_uuid",
            "lensnode_name",
            "subscription_status",
            "subscription_models",
            "enabled",
            "version",
            "built_in",
            "assistant_count",
        )
        read_only_fields = ("uuid", "version")

    def _runtime_descriptor(self, obj):
        return runtime_descriptor(obj.runtime_id) or {}

    def get_runtime_label(self, obj):
        return self._runtime_descriptor(obj).get("label", obj.runtime_id)

    def get_runtime_icon(self, obj):
        return self._runtime_descriptor(obj).get("icon", "blocks")

    def get_runtime_description(self, obj):
        return self._runtime_descriptor(obj).get("description", "")

    def get_runtime_label_key(self, obj):
        return self._runtime_descriptor(obj).get("label_key", obj.runtime_id)

    def get_runtime_description_key(self, obj):
        return self._runtime_descriptor(obj).get("description_key", "")

    def get_built_in(self, obj):
        return obj.tenant_id is None

    def get_assistant_count(self, obj):
        """Count active assistants in this tenant bound to the connection."""

        annotated = getattr(obj, "assistant_count", None)
        if annotated is not None:
            return annotated
        tenant = self.context.get("tenant")
        rows = obj.assistants.exclude(status=Assistant.Status.ARCHIVED)
        rows = rows.filter(tenant=tenant) if tenant is not None else rows.filter(tenant__isnull=True)
        return rows.count()

    def get_subscription_status(self, obj):
        if obj.model_source != INSTANCE_MANAGED:
            return "unavailable"
        return subscription_catalog(obj.tenant_id, obj)[0]

    def get_subscription_models(self, obj):
        if obj.model_source != INSTANCE_MANAGED:
            return []
        _, models = subscription_catalog(obj.tenant_id, obj)
        return [{"id": key, "name": value} for key, value in models.items()]

    def validate(self, attrs):
        """Restrict engine choice and pin only an approved ordinary LensNode."""

        runtime_id = attrs.get("runtime_id", getattr(self.instance, "runtime_id", None))
        if self.instance and runtime_id != self.instance.runtime_id:
            raise serializers.ValidationError({"runtime_id": "Create another connection to change its runtime."})
        descriptor = get_runtime_descriptor(runtime_id)
        if descriptor is None or not descriptor.selectable:
            raise serializers.ValidationError({"runtime_id": "Unknown runtime."})
        model_source = attrs.get("model_source", getattr(self.instance, "model_source", PLATFORM_MANAGED))
        source_changed = bool(self.instance and "model_source" in attrs and model_source != self.instance.model_source)
        if not supports_model_source(runtime_id, model_source):
            raise serializers.ValidationError({"model_source": "This runtime does not support this model source."})
        if model_source == INSTANCE_MANAGED and attrs.get("default_model_ref"):
            raise serializers.ValidationError({"default_model_ref": ["RUNTIME_MODEL_UNAVAILABLE"]})
        if model_source == PLATFORM_MANAGED and attrs.get("subscription_model_id"):
            raise serializers.ValidationError({"subscription_model_id": ["RUNTIME_MODEL_UNAVAILABLE"]})
        if model_source == INSTANCE_MANAGED and source_changed:
            attrs["default_model_ref"] = None
        if model_source == PLATFORM_MANAGED and source_changed:
            attrs["subscription_model_id"] = ""
            attrs.setdefault("lensnode", None)
        if model_source == PLATFORM_MANAGED and attrs.get("default_model_ref") and not gateway_models(self.context["tenant"]).filter(
            uuid=attrs["default_model_ref"],
        ).exists():
            raise serializers.ValidationError({"default_model_ref": ["RUNTIME_MODEL_UNAVAILABLE"]})
        node = None
        if "lensnode" in attrs:
            node_uuid = attrs["lensnode"]["uuid"] if attrs["lensnode"] else None
            nodes = subscription_nodes(self.context["tenant"].pk) if model_source == INSTANCE_MANAGED else connection_nodes(
                self.context["tenant"].pk
            )
            node = nodes.filter(uuid=node_uuid).first() if node_uuid else None
            if node_uuid and (node is None or not supports_interactive_runtime(node, runtime_id, model_source)):
                raise serializers.ValidationError({"lensnode_uuid": ["RUNTIME_TARGET_UNAVAILABLE"]})
            if model_source == INSTANCE_MANAGED and node is None:
                raise serializers.ValidationError({"lensnode_uuid": ["RUNTIME_TARGET_REQUIRED"]})
            attrs["lensnode"] = node
        elif model_source == INSTANCE_MANAGED:
            node = getattr(self.instance, "lensnode", None)
            if node is None or not subscription_nodes(self.context["tenant"].pk).filter(pk=node.pk).exists():
                raise serializers.ValidationError({"lensnode_uuid": ["RUNTIME_TARGET_REQUIRED"]})
        if model_source == INSTANCE_MANAGED:
            status, models = subscription_catalog_for_node(self.context["tenant"].pk, node) if node else (
                "not_configured", {}
            )
            if status != "authorized":
                raise serializers.ValidationError({"model_source": "The tenant subscription node is not authorized."})
            model = attrs.get("subscription_model_id", getattr(self.instance, "subscription_model_id", ""))
            if model and model not in models:
                raise serializers.ValidationError({"subscription_model_id": ["RUNTIME_MODEL_UNAVAILABLE"]})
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
        scope = Q(tenant=tenant)
        if self.action == "list" and self.request.query_params.get("include_builtin") == "true":
            scope |= Q(tenant__isnull=True)
        rows = RuntimeConnection.objects.filter(scope).select_related("lensnode")
        if self.request.method != "PATCH":
            # PostgreSQL rejects FOR UPDATE with aggregate annotations used by locked updates.
            rows = rows.annotate(
                assistant_count=Count(
                    "assistants",
                    filter=Q(assistants__tenant=tenant) & ~Q(assistants__status=Assistant.Status.ARCHIVED),
                    distinct=True,
                ),
            )
        rows = rows.order_by("name", "uuid")
        runtime_id = self.request.query_params.get("runtime_id")
        if runtime_id:
            rows = rows.filter(runtime_id=runtime_id)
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
            raise serializers.ValidationError({"name": ["RUNTIME_CONNECTION_NAME_EXISTS"]}) from exc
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

    @action(detail=False, methods=["get"], url_path="catalog")
    def catalog(self, request):
        """Expose supported runtime types without accepting node-provided code."""

        management_tenant(request)
        return Response(runtime_catalog())

    @action(detail=False, methods=["get"], url_path="models")
    def models(self, request):
        """List active tenant gateway models without exposing provider credentials."""

        tenant = management_tenant(request)
        rows = gateway_models(tenant).order_by("-is_default", "created_at", "pk")
        return Response([
            {
                "uuid": uuid,
                "provider": provider,
                "model": config.get("model") if isinstance(config, dict) else "",
                "is_default": is_default,
            }
            for uuid, provider, config, is_default in rows.values_list("uuid", "provider", "config", "is_default")
        ])

    @action(detail=False, methods=["get"], url_path="targets")
    def targets(self, request):
        """List ordinary or tenant subscription nodes for a connection source."""

        tenant = management_tenant(request)
        source = request.query_params.get("model_source", PLATFORM_MANAGED)
        nodes = (subscription_nodes(tenant.pk) if source == INSTANCE_MANAGED else connection_nodes(tenant.pk)).order_by(
            "name", "uuid"
        )
        runtime_id = request.query_params.get("runtime_id")
        rows = []
        for node in nodes:
            if runtime_id and not supports_interactive_runtime(node, runtime_id, source):
                continue
            status, models = subscription_catalog_for_node(tenant.pk, node) if source == INSTANCE_MANAGED else (
                "unavailable", {}
            )
            rows.append({
                "uuid": node.uuid,
                "name": node.name,
                "subscription_status": status,
                "subscription_models": [{"id": key, "name": value} for key, value in models.items()],
            })
        return Response(rows)
