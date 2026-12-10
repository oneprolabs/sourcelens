"""Resolve a Run call's output cap from local model metadata."""

from agentcore_metering.adapters.django.services.litellm_params import (
    DEFAULT_MODELS,
    OFFICIAL_DEFAULT_MAX_TOKENS,
)
from agentcore_metering.adapters.django.services.model_catalog import get_model_capabilities
from agentcore_metering.constants import DEFAULT_MAX_TOKENS


def _positive_int(value):
    """Read integer limits published by the catalog or saved in configuration."""

    if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 10:
        value = int(value)
    return value if type(value) is int and value > 0 else None


def resolve_output_tokens(model, requested, run_ceiling):
    """Keep the configured default separate from the model's output limit."""

    from litellm import model_cost

    config = model.config or {}
    provider = (model.provider or "openai").strip().lower()
    model_id = (config.get("model") or "").strip() or DEFAULT_MODELS.get(provider, "gpt-4o-mini")
    catalog = get_model_capabilities(provider, model_id) or {}
    registry = model_cost.get(f"{provider}/{model_id}")
    if registry is None:
        # A bare registry alias from a different provider may have a different limit.
        alias = model_cost.get(model_id) or {}
        registry = alias if alias.get("litellm_provider") == provider else {}
    default = (
        _positive_int(config.get("max_tokens"))
        or _positive_int(OFFICIAL_DEFAULT_MAX_TOKENS.get(provider))
        or DEFAULT_MAX_TOKENS
    )
    declared_limits = [
        limit for source in (catalog, registry) if (limit := _positive_int(source.get("max_output_tokens"))) is not None
    ]
    # With no declared limit, do not raise the model's normal allowance on a caller override.
    return min(requested or default, min(declared_limits, default=default), run_ceiling)
