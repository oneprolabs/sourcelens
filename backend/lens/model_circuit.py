"""Coordinate failover cooldown and recovery across model callers."""

from datetime import timedelta
from uuid import UUID, uuid4

from agentcore_metering.adapters.django.models import LLMConfig
from agentcore_metering.constants import LITELLM_REQUEST_TIMEOUT
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .model_scope import model_queryset
from .models import ModelFailoverState

COOLDOWN_FIELD = "fallback_cooldown_seconds"
AUTO_RECOVER_FIELD = "fallback_auto_recover"
MAX_COOLDOWN_SECONDS = 3600


class ModelCircuit:
    """A configured model circuit, isolated by the request's billing tenant."""

    def __init__(self, model, billing_tenant):
        self.model_id = model.pk
        self.revision = model.updated_at
        self.scope = str(billing_tenant.uuid) if billing_tenant else "platform"
        self.cooldown = model.config[COOLDOWN_FIELD]
        self.auto_recover = model.config.get(AUTO_RECOVER_FIELD, True) is not False
        try:
            timeout = int(model.config.get("request_timeout_seconds") or LITELLM_REQUEST_TIMEOUT)
        except (TypeError, ValueError):
            timeout = LITELLM_REQUEST_TIMEOUT
        self.probe_lease = timedelta(seconds=min(max(1, timeout) + 30, 86400))

    @classmethod
    def for_call(cls, model_ref, credential_tenant, billing_tenant):
        """Load an opt-in policy only from the authorized credential scope."""

        return cls.for_model(load_active_chat_model(model_ref, credential_tenant), billing_tenant)

    @classmethod
    def for_model(cls, model, billing_tenant):
        """Use the configuration snapshot already authorized at admission."""

        cooldown = model.config.get(COOLDOWN_FIELD) if model and isinstance(model.config, dict) else None
        if type(cooldown) is int and 0 < cooldown <= MAX_COOLDOWN_SECONDS:
            return cls(model, billing_tenant)
        return None

    def states(self):
        """Select only state belonging to the configuration seen at call admission."""

        return ModelFailoverState.objects.filter(
            config_id=self.model_id, billing_scope=self.scope, config_revision=self.revision
        )

    def admit_probe(self):
        """Reserve at most one real recovery call after the cooldown has elapsed."""

        if not self.auto_recover:
            return None
        now = timezone.now()
        token = uuid4()
        updated = (
            self.states()
            .filter(open_until__lte=now)
            .filter(Q(probe_until__isnull=True) | Q(probe_until__lte=now))
            .update(probe_token=token, probe_until=now + self.probe_lease)
        )
        return token if updated else None

    @transaction.atomic
    def open(self, probe=None):
        """Start cooldown once or renew it after the current trial fails."""

        model = LLMConfig.objects.select_for_update().filter(pk=self.model_id, updated_at=self.revision).first()
        if not model:
            return
        open_until = timezone.now() + timedelta(seconds=self.cooldown)
        if probe:
            self.states().filter(probe_token=probe).update(open_until=open_until, probe_token=None, probe_until=None)
        elif not self.states().exists():
            ModelFailoverState.objects.update_or_create(
                config_id=self.model_id,
                billing_scope=self.scope,
                defaults={
                    "config_revision": self.revision,
                    "open_until": open_until,
                    "probe_token": None,
                    "probe_until": None,
                },
            )

    def recovered(self, probe):
        """Close the circuit only when its admitted request completes successfully."""

        self.states().filter(probe_token=probe).delete()

    def release(self, probe):
        """Release a cancelled trial without claiming the provider recovered."""

        self.states().filter(probe_token=probe).update(probe_token=None, probe_until=None)


def load_active_chat_model(model_ref, tenant):
    """Load the call policy and its revision from the authorized credential scope."""

    try:
        ref = UUID(str(model_ref))
    except (TypeError, ValueError):
        return None
    return (
        model_queryset(tenant)
        .filter(uuid=ref, model_type="llm", is_active=True)
        .only("id", "provider", "config", "updated_at")
        .first()
    )
