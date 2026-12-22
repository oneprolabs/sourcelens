"""Tenant connections for runtimes installed on trusted LensNodes."""

import re

from django.core.exceptions import ValidationError
from django.db.models import Q
from rest_framework import serializers

from accounts.access import get_user_tenant
from accounts.delegation import is_delegated_request
from accounts.models import TenantMembership

from .lensnode_auth import requires_protected_run_start
from .models import Assistant, LensNode, RuntimeConnection, Session
from .node_access import nodes_available_to_tenant
from .runtime_capabilities import SNAPSHOT_KEY, match_runtime, runtime_requirement
from .runtime_catalog import (
    CODEX,
    DEFAULT_CONNECTION,
    INSTANCE_MANAGED,
    PLATFORM_MANAGED,
    RUNTIME_CATALOG,
    runtime_descriptor,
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
    return RuntimeConnection.objects.filter(shared | Q(tenant_id=tenant_id) if tenant_id else shared)


def load_admitted_connection(ref, mode, tenant_id):
    """Lock the current connection policy without reinterpreting any frozen target."""

    return (
        connection_available_to(tenant_id)
        .filter(uuid=ref, enabled=True, **({"allow_subscription": True} if mode == INSTANCE_MANAGED else {}))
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

    mode = assistant.runtime_model_mode
    row = load_admitted_connection(assistant.runtime_connection_id, mode, tenant_id)
    if row is None or mode not in RUNTIME_CATALOG.get(row.runtime_id, {}).get("model_modes", ()):
        return None
    requirement = {
        **runtime_requirement(task, runtime_id=internal_runtime_id or row.runtime_id, profile=profile,
                              features=features, model_mode=mode),
        "connection_ref": str(row.uuid),
        "connection_version": row.version,
        "target_node_uuid": str(row.lensnode.uuid) if row.lensnode_id and mode == PLATFORM_MANAGED else None,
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
        selected_model = session_subscription_model_id or assistant.subscription_model_id
        if selected_model:
            requirement["subscription_model_id"] = selected_model
    return requirement


def connection_allows_run(requirement, tenant_id):
    """Recheck current policy without changing a frozen execution target."""

    if not isinstance(requirement, dict) or not requirement.get("connection_ref"):
        return False
    mode = requirement.get("model_mode")
    try:
        row = load_admitted_connection(requirement["connection_ref"], mode, tenant_id)
    except (ValueError, ValidationError):
        return False
    return bool(row and mode in RUNTIME_CATALOG.get(row.runtime_id, {}).get("model_modes", ()))


def is_subscription_node(node):
    """Keep dedicated personal nodes out of ordinary execution pools."""

    return node.acp_subscription_only or SUBSCRIPTION_LABEL in (node.labels or {})


def personal_nodes(tenant_id, user_id):
    """Find approved nodes explicitly assigned to this human in this tenant."""

    return LensNode.objects.filter(
        acp_subscription_only=True, acp_subscription_user_id=user_id,
        owner_tenant_id=tenant_id, enrollment_status=LensNode.EnrollmentStatus.PRIVATE_APPROVED,
        acp_subscription_authorization__isnull=False, token_revoked=False,
    )


def personal_authorization(node):
    """Grant new work only when the dedicated node reports the current login binding."""

    report = (node.labels or {}).get(SUBSCRIPTION_LABEL)
    if (
        node.status != LensNode.Status.ONLINE
        or not requires_protected_run_start(node.auth_token_hash)
        or not (node.labels or {}).get("tenant_storage_v1")
        or not isinstance(report, dict)
        or report.get("authorization_id") != str(node.acp_subscription_authorization)
        or report.get("status") != "authorized"
    ):
        return None
    return {"node_uuid": str(node.uuid), "authorization_id": str(node.acp_subscription_authorization)}


def subscription_requirement():
    """Expose only the verified text chat profile on a personal node."""

    return runtime_requirement("general_chat", runtime_id=CODEX, profile="interactive", model_mode=INSTANCE_MANAGED)


def personal_model_options(node):
    """Read only bounded model IDs and display labels from an authorized node."""

    if not personal_authorization(node):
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


def personal_default_model(node):
    """Return the default only when the node also lists it as available."""

    options = personal_model_options(node)
    model = node.labels[SUBSCRIPTION_LABEL].get("default_model_id") if options else None
    return model if isinstance(model, str) and model in options else ""


def subscription_catalog(tenant_id, user_id):
    """Return the viewer's authorized model choices without exposing their account or node."""

    if not tenant_id or not user_id or is_delegated_request():
        return "unavailable", {}
    nodes = list(personal_nodes(tenant_id, user_id).order_by("pk"))
    if not nodes:
        return "not_configured", {}
    eligible = [
        node for node in nodes if personal_authorization(node) and match_runtime(node, subscription_requirement())
    ]
    if not eligible:
        return "not_ready", {}
    return "authorized", {key: value for node in eligible for key, value in personal_model_options(node).items()}


def subscription_status(tenant_id, user_id):
    """Return the authorization state without account information."""

    return subscription_catalog(tenant_id, user_id)[0]


def connection_catalog(tenant_id, user_id):
    """Expose both possible sources and the viewer's personal authorization status."""

    subscription, models = subscription_catalog(tenant_id, user_id)
    rows = connection_available_to(tenant_id).filter(enabled=True).select_related("lensnode")
    items = []
    for row in rows:
        descriptor = runtime_descriptor(row.runtime_id)
        if not descriptor:
            continue
        personal = row.allow_subscription and INSTANCE_MANAGED in descriptor["model_modes"]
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
            "allowed_model_modes": descriptor["model_modes"] if personal and subscription != "unavailable" else (
                [PLATFORM_MANAGED]
            ),
            "subscription_status": subscription if personal else "unavailable",
            "subscription_models": [{"id": key, "name": name} for key, name in models.items()] if personal else [],
        })
    return sorted(items, key=lambda row: (not row["default"], row["name"], row["ref"]))


def subscription_scope(assistant, session, user_id):
    """Require the owner, a private direct assistant, and its human's private session."""

    return (
        assistant.owner_user_id == user_id == session.user_id
        and assistant.tenant_id == session.tenant_id and bool(session.tenant_id and user_id)
        and not assistant.is_system and assistant.visibility == Assistant.Visibility.PRIVATE
        and assistant.routing_mode == Assistant.Mode.DIRECT
        and assistant.capability == Assistant.Capability.GENERAL_CHAT
        and session.source == Session.Source.USER and session.routing_mode == Session.RoutingMode.DIRECT
        and not session.api_key_id and not assistant.access_grants.exists()
        and TenantMembership.objects.filter(
            tenant_id=session.tenant_id, user_id=user_id, status="active", user__is_active=True,
        ).exists()
    )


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
    locked = load_admitted_connection(connection.uuid, PLATFORM_MANAGED, tenant_id)
    if not locked or locked.runtime_id not in RUNTIME_CATALOG:
        raise serializers.ValidationError({"runtime_connection_ref": "This runtime connection is unavailable."})
    data["runtime_connection"] = locked


def validate_model_mode(data, *, request, assistant=None, tenant=None, access_grants=None):
    """Keep subscription settings owner-only and fail closed on unsupported assistant types."""

    connection = data.get("runtime_connection") or (assistant.runtime_connection if assistant else None)
    previous = assistant.runtime_model_mode if assistant else PLATFORM_MANAGED
    mode = data.get("runtime_model_mode", previous)
    if mode != INSTANCE_MANAGED:
        if "subscription_model_id" in data:
            raise serializers.ValidationError({"subscription_model_id": [SUBSCRIPTION_MODEL_UNAVAILABLE]})
        return
    if not connection or not connection.allow_subscription or INSTANCE_MANAGED not in (
        RUNTIME_CATALOG.get(connection.runtime_id, {}).get("model_modes", [])
    ):
        if "runtime_model_mode" not in data and "runtime_connection" in data:
            data.pop("subscription_model_id", None)
            data["runtime_model_mode"] = PLATFORM_MANAGED
            return
        raise serializers.ValidationError({
            "runtime_model_mode": "This connection does not allow personal subscriptions.",
        })
    current_ref = getattr(assistant, "runtime_connection_id", None)
    user = getattr(request, "user", None)
    owner_id = assistant.owner_user_id if assistant else getattr(data.get("owner_user"), "pk", None)
    existing_grants = bool(assistant and assistant.access_grants.exists()) if access_grants is None else access_grants
    tenant_id = assistant.tenant_id if assistant else getattr(tenant, "pk", None)
    if (
        not owner_id or owner_id != getattr(user, "pk", None) or is_delegated_request()
        or data.get("visibility", getattr(assistant, "visibility", None)) != Assistant.Visibility.PRIVATE
        or data.get("routing_mode", getattr(assistant, "routing_mode", Assistant.Mode.DIRECT)) != Assistant.Mode.DIRECT
        or data.get("capability", getattr(assistant, "capability", Assistant.Capability.GENERAL_CHAT)) != "general_chat"
        or getattr(assistant, "is_system", False) or existing_grants
    ):
        raise serializers.ValidationError({
            "runtime_model_mode": "Use a private chat assistant that you own and have not shared.",
        })
    if (
        (previous != mode or connection.uuid != current_ref)
        and subscription_status(tenant_id, owner_id) != "authorized"
    ):
        raise serializers.ValidationError({
            "runtime_model_mode": "A connected personal LensNode with a ChatGPT login is required.",
        })
    previous_model = getattr(assistant, "subscription_model_id", "")
    model = data.get("subscription_model_id", previous_model)
    if model and (model != previous_model or previous != mode or connection.uuid != current_ref):
        _, models = subscription_catalog(tenant_id, owner_id)
        if model not in models:
            raise serializers.ValidationError({"subscription_model_id": [SUBSCRIPTION_MODEL_UNAVAILABLE]})
