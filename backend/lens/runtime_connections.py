"""Tenant connections for runtimes installed on trusted LensNodes."""

from uuid import UUID

from rest_framework import serializers

from accounts.access import get_user_tenant
from accounts.delegation import is_delegated_request
from accounts.models import TenantMembership

from .acp_rollout import acp_opt_in_enabled, lock_acp_opt_in
from .lensnode_auth import requires_protected_run_start
from .models import Assistant, LensNode, RuntimeConnection, Session
from .node_access import nodes_available_to_tenant
from .runtime_capabilities import match_runtime, runtime_requirement

CONNECTION_SNAPSHOT_KEY = "runtime_connection"
PLATFORM_MANAGED = "platform_managed"
INSTANCE_MANAGED = "instance_managed"
MODEL_MODES = (PLATFORM_MANAGED, INSTANCE_MANAGED)
SUBSCRIPTION_LABEL = "acp_subscription_v1"
SUBSCRIPTION_UNAVAILABLE = "ACP_SUBSCRIPTION_UNAVAILABLE"
SUBSCRIPTION_SCOPE = "ACP_SUBSCRIPTION_SCOPE"
CONNECTION_UNAVAILABLE = "RUNTIME_CONNECTION_UNAVAILABLE"
LOCAL_DEEP_AGENTS = {
    "ref": "deep-agents-local", "name": "Deep Agents", "type": "native",
    "runtime_id": RuntimeConnection.Runtime.DEEP_AGENTS, "config_version": 1,
    "transport": "local", "authentication": "host_managed", "model_mode": PLATFORM_MANAGED,
}
LOCAL_CODEX = {
    "ref": "codex-local",
    "name": "Codex ACP",
    "type": "acp",
    "runtime_id": "codex",
    "config_version": 1,
    "transport": "stdio",
    "authentication": "host_managed",
    "model_mode": PLATFORM_MANAGED,
}
PERSONAL_CODEX = {**LOCAL_CODEX, "authentication": "personal_login", "model_mode": INSTANCE_MANAGED}


def connection_runtime_id(connection):
    """Recognize the two built-ins and versioned tenant connection snapshots."""

    if connection == LOCAL_DEEP_AGENTS:
        return RuntimeConnection.Runtime.DEEP_AGENTS
    if connection in (LOCAL_CODEX, PERSONAL_CODEX):
        return RuntimeConnection.Runtime.CODEX
    if not isinstance(connection, dict) or connection.get("managed") is not True:
        return None
    runtime_id = connection.get("runtime_id")
    mode = connection.get("model_mode")
    if (
        runtime_id in RuntimeConnection.Runtime.values and mode in MODEL_MODES
        and (mode == PLATFORM_MANAGED or runtime_id == RuntimeConnection.Runtime.CODEX)
    ):
        return runtime_id
    return None


def is_subscription_snapshot(snapshot):
    """Identify personal Runs independently of the Assistant's current choice."""

    connection = (snapshot or {}).get(CONNECTION_SNAPSHOT_KEY)
    return connection_runtime_id(connection) == RuntimeConnection.Runtime.CODEX and (
        connection.get("model_mode") == INSTANCE_MANAGED
    )


def connection_nodes(tenant_id):
    """Select approved ordinary nodes from the tenant's authorized pool."""

    return nodes_available_to_tenant(tenant_id).filter(
        enrollment_status__in=LensNode.approved_statuses(), token_revoked=False, acp_subscription_only=False,
    ).exclude(labels__has_key=SUBSCRIPTION_LABEL)


def connection_snapshot(connection, mode=PLATFORM_MANAGED):
    """Freeze the execution settings without embedding live authorization material."""

    base = LOCAL_DEEP_AGENTS if connection.runtime_id == RuntimeConnection.Runtime.DEEP_AGENTS else (
        PERSONAL_CODEX if mode == INSTANCE_MANAGED else LOCAL_CODEX
    )
    return {
        **base, "ref": str(connection.uuid), "name": connection.name, "managed": True,
        "config_version": connection.version,
        "lensnode_uuid": str(connection.lensnode.uuid) if connection.lensnode_id and mode == PLATFORM_MANAGED else None,
    }


def assistant_connection_snapshot(assistant):
    """Resolve the selected connection, retaining virtual defaults for existing rows."""

    mode = assistant.runtime_model_mode
    if assistant.runtime_connection_id:
        connection = RuntimeConnection.objects.select_related("lensnode").select_for_update(of=("self",)).get(
            uuid=assistant.runtime_connection_id,
        )
        return connection_snapshot(connection, mode)
    if not assistant.use_acp:
        return LOCAL_DEEP_AGENTS
    return PERSONAL_CODEX if mode == INSTANCE_MANAGED else LOCAL_CODEX


def connection_available_for_admission(connection, tenant_id):
    """Verify a managed connection is still available without reinterpreting a frozen target."""

    runtime_id = connection_runtime_id(connection)
    if not runtime_id:
        return False
    if not connection.get("managed"):
        return True
    return RuntimeConnection.objects.select_for_update().filter(
        uuid=connection["ref"], tenant_id=tenant_id, runtime_id=runtime_id, enabled=True,
        **({"allow_subscription": True} if connection["model_mode"] == INSTANCE_MANAGED else {}),
    ).exists()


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

    if (
        node.status != LensNode.Status.ONLINE
        or not requires_protected_run_start(node.auth_token_hash)
        or not (node.labels or {}).get("tenant_storage_v1")
        or (node.labels or {}).get(SUBSCRIPTION_LABEL) != {
            "authorization_id": str(node.acp_subscription_authorization), "status": "authorized",
        }
    ):
        return None
    return {"node_uuid": str(node.uuid), "authorization_id": str(node.acp_subscription_authorization)}


def subscription_requirement():
    """Expose only the verified text chat profile on a personal node."""

    return runtime_requirement("general_chat", use_acp=True, profile="interactive", model_mode=INSTANCE_MANAGED)


def subscription_status(tenant_id, user_id):
    """Return status without exposing a node identity or provider account."""

    if not tenant_id or not user_id or is_delegated_request():
        return "unavailable"
    nodes = list(personal_nodes(tenant_id, user_id))
    if not nodes:
        return "not_configured"
    if any(personal_authorization(node) and match_runtime(node, subscription_requirement()) for node in nodes):
        return "authorized"
    return "not_ready"


def connection_catalog(tenant_id, user_id):
    """Expose both possible sources and the viewer's personal authorization status."""

    acp_enabled = acp_opt_in_enabled()
    subscription = subscription_status(tenant_id, user_id) if acp_enabled else "unavailable"
    items = [(LOCAL_CODEX, True)] if acp_enabled else []
    items.append((LOCAL_DEEP_AGENTS, False))
    connections = RuntimeConnection.objects.filter(tenant_id=tenant_id, enabled=True).select_related("lensnode")
    if not acp_enabled:
        connections = connections.exclude(runtime_id=RuntimeConnection.Runtime.CODEX)
    items.extend((
        {**connection_snapshot(item), "lensnode_name": item.lensnode.name if item.lensnode_id else None},
        item.allow_subscription,
    ) for item in connections)
    return [{
        **item,
        "default_model_mode": PLATFORM_MANAGED,
        "allowed_model_modes": list(MODEL_MODES) if allowed and subscription != "unavailable" else [PLATFORM_MANAGED],
        "subscription_status": subscription if allowed else "unavailable",
    } for item, allowed in items]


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


class RuntimeConnectionField(serializers.Field):
    """Read a connection reference and keep old nodes' engine bit in sync."""

    def __init__(self):
        super().__init__(allow_null=True, required=False, source="*")

    def to_representation(self, assistant):
        """Expose a stable connection reference to both new and existing assistants."""

        if assistant.runtime_connection_id:
            return str(assistant.runtime_connection_id)
        return LOCAL_CODEX["ref"] if assistant.use_acp else LOCAL_DEEP_AGENTS["ref"]

    def to_internal_value(self, data):
        """Resolve the engine in the current tenant before assistant validation."""

        if data in (None, LOCAL_DEEP_AGENTS["ref"], LOCAL_CODEX["ref"]):
            return {"runtime_connection_id": None, "use_acp": data == LOCAL_CODEX["ref"]}
        try:
            ref = UUID(data)
        except (TypeError, ValueError, AttributeError) as exc:
            raise serializers.ValidationError("Unknown runtime connection.") from exc
        request = self.context.get("request")
        tenant = get_user_tenant(getattr(request, "user", None))
        connection = RuntimeConnection.objects.filter(uuid=ref, tenant=tenant).first()
        if connection is None:
            raise serializers.ValidationError("Unknown runtime connection.")
        return {"runtime_connection_id": ref, "use_acp": connection.runtime_id == RuntimeConnection.Runtime.CODEX}


def validate_connection_change(data, *, assistant=None, tenant=None, field="runtime_connection_ref"):
    """Keep new bindings behind the existing deployment authorization."""

    if "use_acp" not in data:
        return
    current_ref = getattr(assistant, "runtime_connection_id", None)
    was_enabled = bool(assistant and assistant.use_acp)
    if "runtime_connection_id" not in data and data["use_acp"] != was_enabled and current_ref:
        data["runtime_connection_id"] = None
    ref = data.get("runtime_connection_id", current_ref)
    if data["use_acp"] and (not was_enabled or ref != current_ref) and lock_acp_opt_in().value is not True:
        raise serializers.ValidationError({field: "ACP opt-in is disabled for this deployment."})
    if ref and ref != current_ref:
        tenant_id = assistant.tenant_id if assistant else getattr(tenant, "pk", None)
        runtime_id = RuntimeConnection.Runtime.CODEX if data["use_acp"] else RuntimeConnection.Runtime.DEEP_AGENTS
        if not RuntimeConnection.objects.select_for_update().filter(
            uuid=ref, tenant_id=tenant_id, runtime_id=runtime_id, enabled=True,
        ).exists():
            raise serializers.ValidationError({field: "This runtime connection is unavailable."})


def validate_model_mode(data, *, request, assistant=None, tenant=None, access_grants=None):
    """Keep subscription settings owner-only and fail closed on unsupported assistant types."""

    use_acp = data.get("use_acp", bool(assistant and assistant.use_acp))
    previous = assistant.runtime_model_mode if assistant else PLATFORM_MANAGED
    mode = data.get("runtime_model_mode", previous)
    if not use_acp:
        if data.get("runtime_model_mode") == INSTANCE_MANAGED:
            raise serializers.ValidationError({"runtime_model_mode": "Select an ACP connection first."})
        if previous != PLATFORM_MANAGED:
            data["runtime_model_mode"] = PLATFORM_MANAGED
        return
    if mode != INSTANCE_MANAGED:
        return
    current_ref = getattr(assistant, "runtime_connection_id", None)
    connection_ref = data.get("runtime_connection_id", current_ref)
    if connection_ref and not RuntimeConnection.objects.filter(uuid=connection_ref, allow_subscription=True).exists():
        raise serializers.ValidationError({
            "runtime_model_mode": "This connection does not allow personal subscriptions.",
        })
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
    if (previous != mode or connection_ref != current_ref) and (
        lock_acp_opt_in().value is not True or subscription_status(tenant_id, owner_id) != "authorized"
    ):
        raise serializers.ValidationError({
            "runtime_model_mode": "A connected personal LensNode with a ChatGPT login is required.",
        })
