"""Operator-owned ACP connections exposed to assistant configuration."""

from rest_framework import serializers

from accounts.delegation import is_delegated_request
from accounts.models import TenantMembership

from .acp_rollout import acp_opt_in_enabled, lock_acp_opt_in
from .lensnode_auth import requires_protected_run_start
from .models import Assistant, LensNode, Session
from .runtime_capabilities import match_runtime, runtime_matching_enabled, runtime_requirement

CONNECTION_SNAPSHOT_KEY = "runtime_connection"
PLATFORM_MANAGED = "platform_managed"
INSTANCE_MANAGED = "instance_managed"
MODEL_MODES = (PLATFORM_MANAGED, INSTANCE_MANAGED)
SUBSCRIPTION_LABEL = "acp_subscription_v1"
SUBSCRIPTION_UNAVAILABLE = "ACP_SUBSCRIPTION_UNAVAILABLE"
SUBSCRIPTION_SCOPE = "ACP_SUBSCRIPTION_SCOPE"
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


def is_subscription_snapshot(snapshot):
    """Identify personal Runs independently of the Assistant's current choice."""

    return (snapshot or {}).get(CONNECTION_SNAPSHOT_KEY) == PERSONAL_CODEX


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

    if not tenant_id or not user_id or is_delegated_request() or not runtime_matching_enabled(lock=False):
        return "unavailable"
    nodes = list(personal_nodes(tenant_id, user_id))
    if not nodes:
        return "not_configured"
    if any(personal_authorization(node) and match_runtime(node, subscription_requirement()) for node in nodes):
        return "authorized"
    return "not_ready"


def connection_catalog(tenant_id, user_id):
    """Expose both possible sources and the viewer's personal authorization status."""

    if not acp_opt_in_enabled():
        return []
    status = subscription_status(tenant_id, user_id)
    return [{
        **LOCAL_CODEX,
        "default_model_mode": PLATFORM_MANAGED,
        "allowed_model_modes": list(MODEL_MODES) if status != "unavailable" else [PLATFORM_MANAGED],
        "subscription_status": status,
    }]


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


class RuntimeConnectionField(serializers.ChoiceField):
    """Map the single built-in connection to the existing ACP selection bit."""

    def __init__(self):
        super().__init__(choices=[LOCAL_CODEX["ref"]], allow_null=True, required=False, source="use_acp")

    def to_representation(self, value):
        """Expose a stable connection reference to both new and existing assistants."""

        return LOCAL_CODEX["ref"] if value else None

    def to_internal_value(self, data):
        """Reject unknown targets and use the built-in connection for the accepted ref."""

        return bool(super().to_internal_value(data))


def validate_connection_change(data, *, was_enabled=False, field="runtime_connection_ref"):
    """Keep new bindings behind the existing deployment authorization."""

    if "use_acp" not in data:
        return
    data["use_acp"] = bool(data["use_acp"])
    if data["use_acp"] and not was_enabled and lock_acp_opt_in().value is not True:
        raise serializers.ValidationError({field: "ACP opt-in is disabled for this deployment."})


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
    if previous != mode and (
        lock_acp_opt_in().value is not True or subscription_status(tenant_id, owner_id) != "authorized"
    ):
        raise serializers.ValidationError({
            "runtime_model_mode": "A connected personal LensNode with a ChatGPT login is required.",
        })
