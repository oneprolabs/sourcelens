"""Tenant connections for runtimes installed on trusted LensNodes."""

import re

from django.core.exceptions import ValidationError
from django.db.models import Q
from rest_framework import serializers

from accounts.access import get_user_tenant
from .lensnode_auth import requires_protected_run_start
from .models import Assistant, LensNode, RuntimeConnection
from .node_access import nodes_available_to_tenant
from .runtime_capabilities import SNAPSHOT_KEY, match_runtime, runtime_requirement
from .runtime_catalog import (
    DEFAULT_CONNECTION,
    INSTANCE_MANAGED,
    PLATFORM_MANAGED,
    get_runtime_descriptor,
    runtime_descriptor,
    subscription_descriptor,
    supports_model_source,
)

SUBSCRIPTION_LABEL = "acp_subscription_v1"
SUBSCRIPTION_UNAVAILABLE = "ACP_SUBSCRIPTION_UNAVAILABLE"
SUBSCRIPTION_MODEL_UNAVAILABLE = "ACP_SUBSCRIPTION_MODEL_UNAVAILABLE"
SUBSCRIPTION_SCOPE = "ACP_SUBSCRIPTION_SCOPE"
CONNECTION_UNAVAILABLE = "RUNTIME_CONNECTION_UNAVAILABLE"
MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/+-]{0,119}")


def is_subscription_snapshot(snapshot):
    """Identify the chosen model source from the Run, independent of later edits."""

    contract = (snapshot or {}).get(SNAPSHOT_KEY)
    return isinstance(contract, dict) and contract.get("model_mode") == INSTANCE_MANAGED


def connection_nodes(tenant_id):
    """Select approved ordinary nodes from the tenant's authorized pool."""

    return nodes_available_to_tenant(tenant_id).filter(
        enrollment_status__in=LensNode.approved_statuses(), token_revoked=False, acp_subscription_only=False,
    ).exclude(labels__has_key=SUBSCRIPTION_LABEL)


def connection_available_to(tenant_id):
    """Include system connections and managed connections belonging to this tenant."""

    shared = Q(tenant__isnull=True)
    if tenant_id:
        shared |= Q(tenant_id=tenant_id)
    return RuntimeConnection.objects.filter(shared)


def load_admitted_connection(ref, tenant_id):
    """Lock the current connection policy without reinterpreting any frozen target."""

    return (
        connection_available_to(tenant_id)
        .filter(uuid=ref, enabled=True)
        .select_related("lensnode")
        .select_for_update(of=("self",))
        .first()
    )


def admitted_runtime(
    assistant,
    tenant_id,
    task,
    profile,
    *,
    features=(),
    internal_runtime_id=None,
    session_model_ref=None,
    session_subscription_model_id="",
):
    """Freeze the connection policy and required runtime for new work."""

    row = load_admitted_connection(assistant.runtime_connection_id, tenant_id)
    if row is None:
        return None
    mode = row.model_source
    if not supports_model_source(row.runtime_id, mode):
        return None
    requirement = {
        **runtime_requirement(task, runtime_id=internal_runtime_id or row.runtime_id, profile=profile,
                              features=features, model_mode=mode),
        "connection_ref": str(row.uuid),
        "connection_version": row.version,
        "target_node_uuid": str(row.lensnode.uuid) if row.lensnode_id else None,
    }
    if mode == PLATFORM_MANAGED and row.default_model_ref:
        requirement["platform_default_model_ref"] = str(row.default_model_ref)
    if mode == PLATFORM_MANAGED and session_model_ref:
        from .model_scope import configured_model_ref

        try:
            requirement["platform_session_model_ref"] = configured_model_ref(session_model_ref, tenant_id)
        except ValueError:
            return None
    if mode == INSTANCE_MANAGED:
        selected_model = session_subscription_model_id or assistant.subscription_model_id or row.subscription_model_id
        if selected_model:
            requirement["subscription_model_id"] = selected_model
    return requirement


def connection_allows_run(requirement, tenant_id):
    """Recheck current policy without changing a frozen execution target."""

    if not isinstance(requirement, dict) or not requirement.get("connection_ref"):
        return False
    mode = requirement.get("model_mode")
    try:
        row = load_admitted_connection(requirement["connection_ref"], tenant_id)
    except (ValueError, ValidationError):
        return False
    return bool(row and row.model_source == mode and supports_model_source(row.runtime_id, mode))


def is_subscription_node(node):
    """Keep dedicated subscription nodes out of ordinary execution pools."""

    return node.acp_subscription_only or SUBSCRIPTION_LABEL in (node.labels or {})


def subscription_nodes(tenant_id):
    """Find approved subscription nodes configured for this tenant."""

    return LensNode.objects.filter(
        acp_subscription_only=True,
        owner_tenant_id=tenant_id, enrollment_status=LensNode.EnrollmentStatus.PRIVATE_APPROVED,
        tenant_acp_subscription_authorization__isnull=False, token_revoked=False,
    )


def subscription_authorization(node):
    """Grant new work only when the dedicated node reports the current login binding."""

    report = (node.labels or {}).get(SUBSCRIPTION_LABEL)
    if (
        not node.acp_subscription_only
        or node.enrollment_status != LensNode.EnrollmentStatus.PRIVATE_APPROVED
        or node.token_revoked
        or not node.tenant_acp_subscription_authorization
        or node.status != LensNode.Status.ONLINE
        or not requires_protected_run_start(node.auth_token_hash)
        or not (node.labels or {}).get("tenant_storage_v1")
        or not isinstance(report, dict)
        or report.get("authorization_id") != str(node.tenant_acp_subscription_authorization)
        or report.get("status") != "authorized"
    ):
        return None
    return {"node_uuid": str(node.uuid), "authorization_id": str(node.tenant_acp_subscription_authorization)}


def subscription_requirement():
    """Expose only the verified text chat profile on a tenant subscription node."""

    descriptor = subscription_descriptor()
    if descriptor is None or descriptor.subscription is None:
        return {}
    policy = descriptor.subscription
    return runtime_requirement(
        policy.capability,
        runtime_id=descriptor.runtime_id,
        profile=policy.profile,
        model_mode=policy.model_mode,
    )


def subscription_model_options(node):
    """Read only bounded model IDs and display labels from an authorized node."""

    if not subscription_authorization(node):
        return {}
    models = node.labels[SUBSCRIPTION_LABEL].get("models")
    if not isinstance(models, list):
        return {}
    return {
        item["id"]: item["name"]
        for item in models[:100]
        if isinstance(item, dict) and isinstance(item.get("id"), str) and MODEL_ID.fullmatch(item["id"])
        and isinstance(item.get("name"), str) and item["name"].isprintable() and 0 < len(item["name"]) <= 120
    }


def subscription_default_model(node):
    """Return the default only when the node also lists it as available."""

    options = subscription_model_options(node)
    model = node.labels[SUBSCRIPTION_LABEL].get("default_model_id") if options else None
    return model if isinstance(model, str) and model in options else ""


def subscription_catalog(tenant_id, connection=None):
    """Return the tenant connection's authorized model choices."""

    if not tenant_id or connection is None:
        return "unavailable", {}
    node = connection.lensnode if connection.lensnode_id else None
    return subscription_catalog_for_node(tenant_id, node)


def subscription_catalog_for_node(tenant_id, node):
    """Return the authorized model choices reported by one tenant node."""

    if not node or node.owner_tenant_id != tenant_id or not is_subscription_node(node):
        return "not_configured", {}
    if not subscription_authorization(node) or not match_runtime(node, subscription_requirement()):
        return "not_ready", {}
    return "authorized", subscription_model_options(node)


def connection_catalog(tenant_id):
    """Expose each connection's source and tenant-scoped subscription status."""

    rows = connection_available_to(tenant_id).filter(enabled=True).select_related("lensnode")
    items = []
    for row in rows:
        registered = get_runtime_descriptor(row.runtime_id)
        if registered is None or not registered.selectable:
            continue
        descriptor = runtime_descriptor(row.runtime_id)
        subscription_source = row.model_source == INSTANCE_MANAGED
        subscription, models = subscription_catalog(tenant_id, row) if subscription_source else ("unavailable", {})
        items.append({
            "ref": str(row.uuid),
            "name": row.name,
            "runtime_id": row.runtime_id,
            "runtime_label": descriptor.get("label", row.runtime_id),
            "runtime_icon": descriptor.get("icon", "blocks"),
            "runtime_description": descriptor.get("description", ""),
            "runtime_label_key": descriptor.get("label_key", row.runtime_id),
            "runtime_description_key": descriptor.get("description_key", ""),
            "default": row.uuid == DEFAULT_CONNECTION,
            "built_in": row.tenant_id is None,
            "lensnode_name": row.lensnode.name if row.lensnode_id else None,
            "default_model_ref": str(row.default_model_ref) if row.default_model_ref else None,
            "model_source": row.model_source,
            "subscription_model_id": row.subscription_model_id,
            "allowed_model_modes": [row.model_source],
            "subscription_status": subscription if subscription_source else "unavailable",
            "subscription_models": [{"id": key, "name": name} for key, name in models.items()] if subscription_source else [],
        })
    return sorted(items, key=lambda row: (not row["default"], row["name"], row["ref"]))


class RuntimeConnectionField(serializers.SlugRelatedField):
    """Resolve a connection in the current tenant."""

    def __init__(self):
        super().__init__(
            slug_field="uuid", source="runtime_connection", required=False, queryset=RuntimeConnection.objects.none(),
        )

    def to_internal_value(self, data):
        """Reject malformed UUIDs as request validation errors."""

        return super().to_internal_value(serializers.UUIDField().run_validation(data))

    def get_queryset(self):
        request = self.context.get("request")
        tenant = get_user_tenant(getattr(request, "user", None))
        return connection_available_to(getattr(tenant, "pk", None))

    def to_representation(self, value):
        return str(value.uuid)


def validate_connection_change(data, *, assistant=None, tenant=None):
    """Check tenant scope and policy before writing a new binding."""

    connection = data.get("runtime_connection")
    if connection is None or (assistant and connection.uuid == assistant.runtime_connection_id):
        return
    tenant_id = assistant.tenant_id if assistant else getattr(tenant, "pk", None)
    locked = connection_available_to(tenant_id).filter(uuid=connection.uuid, enabled=True).select_related("lensnode").first()
    resolved = get_runtime_descriptor(locked.runtime_id) if locked else None
    if not locked or resolved is None or not resolved.selectable:
        raise serializers.ValidationError({"runtime_connection_ref": "This runtime connection is unavailable."})
    data["runtime_connection"] = locked


def validate_model_source(data, *, assistant=None, tenant=None):
    """Derive the assistant source from the tenant connection and validate its catalog."""

    connection = data.get("runtime_connection") or (assistant.runtime_connection if assistant else None)
    if not connection or connection.model_source != INSTANCE_MANAGED:
        if data.get("subscription_model_id"):
            raise serializers.ValidationError({"subscription_model_id": [SUBSCRIPTION_MODEL_UNAVAILABLE]})
        data.pop("subscription_model_id", None)
        return
    routing = data.get("routing_mode", getattr(assistant, "routing_mode", Assistant.Mode.DIRECT))
    capability = data.get("capability", getattr(assistant, "capability", Assistant.Capability.GENERAL_CHAT))
    if routing != Assistant.Mode.DIRECT or capability != Assistant.Capability.GENERAL_CHAT:
        raise serializers.ValidationError({"runtime_connection_ref": "Tenant subscriptions support direct text chat."})
    tenant_id = assistant.tenant_id if assistant else getattr(tenant, "pk", None)
    status, models = subscription_catalog(tenant_id, connection)
    if status != "authorized":
        raise serializers.ValidationError({
            "runtime_connection_ref": "A tenant-configured subscription connection is not authorized.",
        })
    if (
        assistant and assistant.runtime_model_mode == INSTANCE_MANAGED
        and connection.uuid != assistant.runtime_connection_id
    ):
        data.setdefault("subscription_model_id", "")
    model = data.get("subscription_model_id", getattr(assistant, "subscription_model_id", ""))
    if model and model not in models:
        raise serializers.ValidationError({"subscription_model_id": [SUBSCRIPTION_MODEL_UNAVAILABLE]})
