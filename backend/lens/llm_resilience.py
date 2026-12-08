"""Metered model failover before any response output is emitted."""

import logging
import time
from uuid import UUID, uuid4

import httpx
from agentcore_metering.adapters.django.services.litellm_retry import (
    is_retryable_exception,
)

LOGGER = logging.getLogger(__name__)
MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"
MODEL_STREAM_ERROR = "MODEL_STREAM_ERROR"
MAX_FALLBACKS = 3
EMPTY_RESPONSE_PREFIX = "LLM returned empty response"
FALLBACK_CONDITIONS_KEY = "fallback_conditions"
FALLBACK_CONDITIONS = frozenset({
    "timeout", "rate_limited", "server_error", "connection_error", "quota_exhausted", "empty_response",
})
QUOTA_CODES = ("insufficient_quota", "insufficient_balance", "billing_hard_limit_reached")
CIRCUIT_OPEN = "circuit_open"


def is_empty_response_error(error):
    """Return whether a non-streaming call raised the empty-response error."""

    return isinstance(error, ValueError) and str(error).startswith(EMPTY_RESPONSE_PREFIX)


def _is_quota_error(error):
    """Recognize explicit provider codes on rate-limit errors, never message text."""

    if getattr(error, "code", None) in QUOTA_CODES:
        return True
    body = getattr(error, "body", None)
    response = getattr(error, "response", None)
    if not isinstance(body, dict) and isinstance(response, httpx.Response):
        try:
            body = response.json()
        except (ValueError, httpx.ResponseNotRead):
            return False
    if not isinstance(body, dict):
        return False
    detail = body.get("error", body)
    return isinstance(detail, dict) and detail.get("code") in QUOTA_CODES


def _provider_condition(error):
    """Classify an error already accepted by the provider retry policy."""

    name = type(error).__name__
    if isinstance(error, httpx.TimeoutException) or name in {"Timeout", "APITimeoutError", "TimeoutError"}:
        return "timeout"
    if isinstance(error, (httpx.NetworkError, httpx.RemoteProtocolError)) or name == "APIConnectionError":
        return "connection_error"
    status = getattr(error, "status_code", None)
    if status is None:
        status = getattr(getattr(error, "response", None), "status_code", None)
    try:
        status = int(status) if status is not None else None
    except (ValueError, TypeError):
        return None
    if status == 408:
        return "timeout"
    if status == 429 or (status is None and name == "RateLimitError"):
        return "quota_exhausted" if _is_quota_error(error) else "rate_limited"
    if (status is not None and 500 <= status < 600) or name in {"InternalServerError", "ServiceUnavailableError"}:
        return "server_error"
    cause = error.__cause__
    if status is None and cause is not None and cause is not error:
        return _provider_condition(cause)
    return None


def _is_empty_stream_result(emitted, terminal):
    """Return whether a stream emitted no text and produced no tool calls.

    The metering stream yields a chunk only after extracting non-empty
    content or reasoning text, so ``emitted`` means the user already saw real
    output and replaying the call would duplicate it.
    """

    if emitted or not isinstance(terminal, dict):
        return False
    if terminal.get("_tool_calls"):
        return False
    return terminal.get("_finish_reason") in (None, "stop")


def is_transient_provider_error(error):
    """Use the metering package's structured transient error policy."""

    return is_retryable_exception(error)


def transient_error_code(error):
    """Return the public code when an exception is provider-transient."""

    return MODEL_UNAVAILABLE if is_transient_provider_error(error) else ""


def _primary_fallback_conditions(model_ref, tenant):
    """Read the primary model policy from its authorized credential scope."""

    from .model_scope import model_queryset

    try:
        ref = UUID(str(model_ref))
    except (ValueError, TypeError):
        return None
    config = model_queryset(tenant).filter(uuid=ref, model_type="llm", is_active=True).values_list(
        "config", flat=True
    ).first()
    return config.get(FALLBACK_CONDITIONS_KEY) if isinstance(config, dict) else None


def fallback_model_refs(model_ref, user_id=None, messages=(), *, tenant=None):
    """Resolve explicitly configured, authorized and compatible fallbacks.

    The primary config owns an ordered ``fallback_model_uuids`` list.
    No other configs are selected implicitly and fallback lists do not recurse.
    """

    from .model_scope import model_queryset, runtime_model_tenant

    if not model_ref:
        return []
    try:
        primary_uuid = UUID(str(model_ref))
    except (TypeError, ValueError):
        return []
    if tenant is None and user_id is not None:
        tenant = runtime_model_tenant({"user_id": user_id})
    eligible = model_queryset(tenant).filter(model_type="llm", is_active=True)
    primary = eligible.filter(uuid=primary_uuid).first()
    if primary is None or not isinstance(primary.config, dict):
        return []
    configured = primary.config.get("fallback_model_uuids")
    if configured is None:
        configured = primary.config.get("fallback_model_uuid", [])
    if isinstance(configured, str):
        configured = [configured]
    if not isinstance(configured, list):
        return []
    candidates = []
    for value in configured[:MAX_FALLBACKS]:
        try:
            candidate = UUID(str(value))
        except (TypeError, ValueError):
            continue
        if candidate != primary_uuid and candidate not in candidates:
            candidates.append(candidate)
    available = set(eligible.filter(uuid__in=candidates).values_list("uuid", flat=True))
    requires_vision = any(
        isinstance(message.get("content"), list)
        and any(isinstance(block, dict) and block.get("type") == "image_url" for block in message["content"])
        for message in messages
        if isinstance(message, dict)
    )
    if requires_vision:
        from .vision_capabilities import resolve_model_capability

        available = {candidate for candidate in available if resolve_model_capability(candidate)["supports_vision"]}
    return [str(value) for value in candidates if value in available]


def call_and_track_with_fallback(*, on_retry=None, **kwargs):
    """Keep per-provider retries and all metering in LLMTracker.

    Fallback starts only after the selected provider exhausts its own retry
    budget. A yielded content, reasoning or tool-call delta forbids replay.
    """

    attempts = _tracked_attempts(on_retry=on_retry, **kwargs)
    if kwargs.get("stream"):
        return attempts
    try:
        next(attempts)
    except StopIteration as done:
        return done.value
    raise RuntimeError("Non-streaming model call unexpectedly yielded output")


def _tracked_attempts(*, on_retry=None, run_output_ceiling=None, **kwargs):
    """Try the primary and its bounded fallback list once each."""

    from agentcore_metering.adapters.django import LLMTracker
    from .model_circuit import ModelCircuit, load_active_chat_model
    from .model_failover_budget import (
        FAILOVER_CHAIN_TIMEOUT_SECONDS,
        ModelFailoverTimeout,
        ProviderBudget,
        provider_budget_scope,
    )
    from .model_output_limit import resolve_output_tokens
    from .model_scope import authorized_model_ref, model_call_scope, runtime_model_tenant

    state = kwargs.get("state") or {}
    tenant = runtime_model_tenant(state)
    credential_tenant = None if state.get("_platform_model") else tenant
    primary = authorized_model_ref(kwargs.get("model_uuid"), credential_tenant)
    call_id = uuid4().hex
    candidates = None
    selected = primary
    attempt = 0
    fallback_reason = None
    conditions_loaded = False
    conditions = None
    primary_model = load_active_chat_model(primary, credential_tenant)
    circuit = ModelCircuit.for_model(primary_model, tenant)
    probe = None

    def fallback_refs():
        """Resolve the same message-compatible candidates for this call."""

        return fallback_model_refs(primary, messages=kwargs.get("messages", ()), tenant=credential_tenant)

    def finish_probe(recovered=False):
        """Resolve the reservation before continuing to a backup."""

        nonlocal probe
        if probe is not None:
            if recovered:
                circuit.recovered(probe)
            else:
                circuit.open(probe)
            probe = None

    def next_model(code, reason, *, error=None):
        """Use the next backup without metering a primary that was skipped."""

        nonlocal candidates, selected, attempt, fallback_reason, probe
        if candidates is None:
            candidates = iter(fallback_refs())
        selected = next(candidates, None)
        if selected is None:
            return False
        if circuit is not None and attempt == 0 and reason != CIRCUIT_OPEN:
            circuit.open(probe)
            probe = None
        attempt += 1
        fallback_reason = reason
        LOGGER.warning(
            "Model failover call=%s primary=%s selected=%s attempt=%d reason=%s",
            call_id,
            primary,
            selected,
            attempt,
            type(error).__name__ if error is not None else reason,
        )
        if on_retry is not None:
            on_retry({"code": code, "attempt": attempt})
        return True

    def advance_fallback(code, *, error=None, finish_reason=None):
        """Move to the next configured model; return False when exhausted."""

        nonlocal conditions_loaded, conditions
        empty = error is None or is_empty_response_error(error)
        if not empty and not is_transient_provider_error(error):
            return False
        if not conditions_loaded:
            conditions = _primary_fallback_conditions(primary, credential_tenant)
            conditions_loaded = True
        if conditions is not None:
            if empty and finish_reason not in (None, "stop"):
                return False
            condition = "empty_response" if empty else _provider_condition(error)
            if not isinstance(conditions, list) or condition not in conditions:
                return False
        return next_model(code, "empty_response" if empty else "provider_error", error=error)

    config = primary_model.config if primary_model and isinstance(primary_model.config, dict) else {}
    order = config.get("fallback_model_uuids")
    if order is None:
        order = config.get("fallback_model_uuid")
    eligible = fallback_refs() if order else []
    chain_deadline = time.monotonic() + FAILOVER_CHAIN_TIMEOUT_SECONDS if eligible else None
    if order:
        candidates = iter(eligible)
    if circuit is not None and eligible and circuit.states().exists():
        probe = circuit.admit_probe()
        if probe is None:
            next_model(MODEL_UNAVAILABLE, CIRCUIT_OPEN)

    while True:
        emitted = False
        budget = (
            ProviderBudget(chain_deadline, lambda error: _provider_condition(error) == "quota_exhausted")
            if chain_deadline is not None
            else None
        )
        attempt_state = {
            **state,
            "metadata": {
                **(state.get("metadata") or {}),
                "model_call_id": call_id,
                "primary_model_ref": str(primary or ""),
                "selected_model_ref": str(selected or ""),
                "fallback_attempt": attempt,
                "fallback_reason": fallback_reason,
            },
        }
        try:
            authorized_model_ref(selected, credential_tenant)
            attempt_kwargs = {**kwargs, "model_uuid": selected, "state": attempt_state}
            if run_output_ceiling is not None:
                model = primary_model if attempt == 0 else load_active_chat_model(selected, credential_tenant)
                if model is None:
                    raise ValueError("Model configuration is unavailable in this scope.")
                attempt_kwargs["max_tokens"] = resolve_output_tokens(
                    model, kwargs.get("max_tokens"), run_output_ceiling
                )
            if budget is not None:
                budget.limits({})
            with model_call_scope(tenant), provider_budget_scope(budget):
                result = LLMTracker.call_and_track(**attempt_kwargs)
            if not kwargs.get("stream"):
                finish_probe(recovered=True)
                return result
            try:
                while True:
                    with model_call_scope(tenant), provider_budget_scope(budget):
                        chunk = next(result)
                    emitted = True
                    yield chunk
            except StopIteration as done:
                terminal = done.value
                empty = _is_empty_stream_result(emitted, terminal)
                if empty and advance_fallback(MODEL_STREAM_ERROR):
                    continue
                finish_probe(recovered=not empty)
                return terminal
            finally:
                with model_call_scope(tenant), provider_budget_scope(budget):
                    result.close()
        except Exception as error:
            if chain_deadline is not None and time.monotonic() >= chain_deadline:
                finish_probe()
                if isinstance(error, ModelFailoverTimeout):
                    raise
                raise ModelFailoverTimeout("The model failover time budget was exhausted.") from error
            diagnostics = attempt_state["metadata"].get("empty_response_diagnostics")
            finish_reason = diagnostics.get("finish_reason") if isinstance(diagnostics, dict) else None
            if emitted or not advance_fallback(MODEL_UNAVAILABLE, error=error, finish_reason=finish_reason):
                finish_probe()
                raise
        finally:
            if probe is not None:
                circuit.release(probe)
