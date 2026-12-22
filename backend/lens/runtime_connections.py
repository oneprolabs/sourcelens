"""Operator-owned ACP connections exposed to assistant configuration."""

from rest_framework import serializers

from .acp_rollout import lock_acp_opt_in

CONNECTION_SNAPSHOT_KEY = "runtime_connection"
LOCAL_CODEX = {
    "ref": "codex-local",
    "name": "Codex ACP",
    "type": "acp",
    "runtime_id": "codex",
    "config_version": 1,
    "transport": "stdio",
    "authentication": "host_managed",
    "model_mode": "platform_managed",
}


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
