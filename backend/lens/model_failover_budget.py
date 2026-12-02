"""Apply the chat failover policy at Agentcore's provider retry boundary."""

import time
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps

import httpx

FAILOVER_CHAIN_TIMEOUT_SECONDS = 600
_provider_budget = ContextVar("model_failover_provider_budget", default=None)
_END_OF_STREAM = object()


class _ModelRequestTimeout(httpx.TimeoutException):
    """This model's own time budget was exhausted."""


class ModelFailoverTimeout(_ModelRequestTimeout):
    """The request exhausted the time shared by all candidate models."""


class _StopProviderRetries(Exception):
    """Carry a terminal error through the retry loop without reclassifying it."""


class ProviderBudget:
    """Share a deadline across all retries of one model, including JSON repair."""

    def __init__(self, chain_deadline, quota_exhausted):
        self.chain_deadline = chain_deadline
        self.quota_exhausted = quota_exhausted
        self.model_deadline = None

    def limits(self, params):
        """Set both the retry loop and transport timeouts to the remaining budget."""

        now = time.monotonic()
        timeout = params.get("timeout")
        if self.model_deadline is None and isinstance(timeout, (int, float)) and timeout > 0:
            self.model_deadline = now + timeout
        remaining = self.chain_deadline - now
        if remaining <= 0:
            raise ModelFailoverTimeout("The model failover time budget was exhausted.")
        if self.model_deadline is not None:
            remaining = min(remaining, self.model_deadline - now)
            if remaining <= 0:
                raise _ModelRequestTimeout("The model request time budget was exhausted.")
        return {**params, "timeout": min(timeout, remaining) if timeout and timeout > 0 else remaining}

    def stream(self, response):
        """Check the time across raw chunks, including chunks hidden by the tracker."""

        iterator = iter(response)
        try:
            while True:
                self.limits({})
                chunk = next(iterator, _END_OF_STREAM)
                self.limits({})
                if chunk is _END_OF_STREAM:
                    return
                yield chunk
        except Exception as exc:
            if isinstance(exc, _ModelRequestTimeout) or self.quota_exhausted(exc):
                raise _StopProviderRetries(exc) from None
            raise
        finally:
            close = getattr(response, "close", None)
            if close is not None:
                close()

    def complete(self, completion, stream):
        """Guard each actual provider request while retaining Agentcore metering."""

        def guarded(**params):
            try:
                transport_params = self.limits(params)
            except _ModelRequestTimeout as exc:
                raise _StopProviderRetries(exc) from None
            try:
                response = completion(**transport_params)
            except Exception as exc:
                if self.quota_exhausted(exc):
                    raise _StopProviderRetries(exc) from None
                raise
            if stream:
                return self.stream(response)
            try:
                self.limits({})
            except _ModelRequestTimeout as exc:
                raise _StopProviderRetries(exc) from None
            return response

        return guarded


@contextmanager
def provider_budget_scope(budget):
    """Apply a model's budget only while its tracker runs in this context."""

    token = _provider_budget.set(budget)
    try:
        yield
    finally:
        _provider_budget.reset(token)


def _adapt_completion(retry):
    @wraps(retry)
    def run(completion, params, **options):
        budget = _provider_budget.get()
        if budget is None:
            return retry(completion, params, **options)
        try:
            return retry(budget.complete(completion, False), budget.limits(params), **options)
        except _StopProviderRetries as stop:
            raise stop.args[0] from None

    return run


def _adapt_stream(retry):
    @wraps(retry)
    def run(completion, params, **options):
        budget = _provider_budget.get()
        if budget is None:
            return (yield from retry(completion, params, **options))
        try:
            return (yield from retry(budget.complete(completion, True), budget.limits(params), **options))
        except _StopProviderRetries as stop:
            raise stop.args[0] from None

    return run


def install_metering_budget():
    """Wrap the tracker's retry entry points once; unrelated metering is unchanged."""

    from agentcore_metering.adapters.django.trackers import llm

    if not getattr(llm.completion_with_retry, "_sourcelens_budget", False):
        llm.completion_with_retry = _adapt_completion(llm.completion_with_retry)
        llm.completion_with_retry._sourcelens_budget = True
        llm.iter_completion_with_retry = _adapt_stream(llm.iter_completion_with_retry)
