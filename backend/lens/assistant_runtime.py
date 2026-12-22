"""Versioned quick edits of an assistant's execution settings."""

from django.db import transaction
from rest_framework import serializers

from accounts.audit import record_audit
from accounts.delegation import get_active_delegation
from lens.assistant_management import StaleAssistantBatch
from lens.model_checks import build_model_check_settings
from lens.model_scope import configured_model_ref
from lens.runtime_catalog import MODEL_MODES
from lens.runtime_connections import (
    RuntimeConnectionField,
    validate_connection_change,
    validate_model_mode,
)


class AssistantRuntimeUpdateSerializer(serializers.Serializer):
    """Accept only the fields displayed in the runtime form."""

    updated_at = serializers.DateTimeField()
    agent_model_ref = serializers.UUIDField(required=False, allow_null=True)
    subscription_model_id = serializers.CharField(max_length=120, required=False, allow_blank=True)
    deep_thinking = serializers.BooleanField(required=False)
    runtime_connection_ref = RuntimeConnectionField()
    runtime_model_mode = serializers.ChoiceField(choices=MODEL_MODES, required=False)
    max_agent_turns = serializers.IntegerField(min_value=0, max_value=2147483647, required=False)
    max_tokens = serializers.IntegerField(min_value=0, max_value=2147483647, required=False)

    @transaction.atomic
    def update(self, assistant, validated_data):
        """Merge runtime changes into the locked row without rewriting bindings."""
        if assistant.updated_at != validated_data.pop("updated_at"):
            raise StaleAssistantBatch()
        validate_connection_change(validated_data, assistant=assistant)
        validate_model_mode(validated_data, request=self.context["request"], assistant=assistant)

        settings = assistant.settings.copy() if isinstance(assistant.settings, dict) else {}
        current_budget = settings.get("execution_budget")
        budget = current_budget.copy() if isinstance(current_budget, dict) else {}
        changes = []
        fields = set()
        for name, value in validated_data.items():
            if name in ("max_agent_turns", "max_tokens"):
                if budget.get(name, 0) != value:
                    budget[name] = value
                    changes.append(name)
                    fields.add("settings")
                continue
            if getattr(assistant, name) == value:
                continue
            if name == "agent_model_ref" and value is not None:
                try:
                    configured_model_ref(value, assistant.tenant)
                except ValueError as exc:
                    raise serializers.ValidationError({name: str(exc)}) from exc
            setattr(assistant, name, value)
            changes.append("runtime_connection_ref" if name == "runtime_connection" else name)
            fields.add(name)
        if not changes:
            return assistant

        if any(name in changes for name in ("max_agent_turns", "max_tokens")):
            settings["execution_budget"] = budget
        if "agent_model_ref" in fields:
            settings["_model_check"] = build_model_check_settings(assistant)
            fields.add("settings")
        assistant.settings = settings
        assistant.save(update_fields=[*fields, "updated_at"])
        request = self.context["request"]
        delegation = get_active_delegation(request.user)
        record_audit(
            request=request,
            action="assistant.runtime_updated",
            tenant=assistant.tenant,
            actor=delegation.platform_user if delegation else request.user,
            delegation=delegation,
            resource_type="assistant",
            resource_id=assistant.uuid,
            metadata={"fields": sorted(changes)},
        )
        return assistant
