from unittest.mock import Mock, patch

import httpx
from litellm import APIConnectionError, RateLimitError
from django.contrib.auth import get_user_model
from django.test import TestCase

from agentcore_metering.adapters.django.models import LLMConfig
from lens.llm_resilience import (
    MODEL_UNAVAILABLE,
    fallback_model_refs,
    is_transient_provider_error,
    transient_error_code,
    call_and_track_with_fallback,
)


User = get_user_model()


class LLMResilienceTests(TestCase):
    def setUp(self):
        """Retry unit tests use symbolic provider names; isolation has its own integration coverage."""

        authorization = patch("lens.model_scope.authorized_model_ref", side_effect=lambda ref, tenant: str(ref))
        authorization.start()
        self.addCleanup(authorization.stop)

    def test_stream_fallback_happens_before_first_chunk(self):
        class ProviderBusyError(Exception):
            status_code = 503

        calls = []

        def tracked_call(**kwargs):
            calls.append(kwargs["model_uuid"])
            if len(calls) == 1:
                def failed_stream():
                    raise ProviderBusyError("busy")
                    yield None

                return failed_stream()

            def successful_stream():
                yield "content", "ok"
                return {"total_tokens": 1}

            return successful_stream()

        with (
            patch(
                "agentcore_metering.adapters.django.LLMTracker.call_and_track",
                side_effect=tracked_call,
            ),
            patch(
                "lens.llm_resilience.fallback_model_refs",
                return_value=["fallback"],
            ),
        ):
            generator = call_and_track_with_fallback(
                messages=[{"role": "user", "content": "hello"}],
                model_uuid="primary",
                state={},
                stream=True,
            )
            self.assertEqual(next(generator), ("content", "ok"))

        self.assertEqual(calls, ["primary", "fallback"])

    def test_stream_failure_after_output_is_not_replayed(self):
        class ProviderBusyError(Exception):
            status_code = 503

        def tracked_call(**_kwargs):
            def failed_stream():
                yield "content", "partial"
                raise ProviderBusyError("busy")

            return failed_stream()

        with (
            patch(
                "agentcore_metering.adapters.django.LLMTracker.call_and_track",
                side_effect=tracked_call,
            ),
            patch(
                "lens.llm_resilience.fallback_model_refs",
                return_value=["fallback"],
            ),
        ):
            generator = call_and_track_with_fallback(
                messages=[{"role": "user", "content": "hello"}],
                model_uuid="primary",
                state={},
                stream=True,
            )
            self.assertEqual(next(generator), ("content", "partial"))
            with self.assertRaises(ProviderBusyError):
                next(generator)

    def test_stream_empty_response_falls_back_before_output(self):
        calls = []
        metadata = []

        def tracked_call(**kwargs):
            calls.append(kwargs["model_uuid"])
            metadata.append(kwargs["state"]["metadata"])
            if len(calls) == 1:
                def empty_stream():
                    if False:
                        yield None
                    return {"_finish_reason": "stop"}

                return empty_stream()

            def successful_stream():
                yield "content", "recovered"
                return {"_finish_reason": "stop"}

            return successful_stream()

        with (
            patch(
                "agentcore_metering.adapters.django.LLMTracker.call_and_track",
                side_effect=tracked_call,
            ),
            patch(
                "lens.llm_resilience.fallback_model_refs",
                return_value=["fallback"],
            ),
        ):
            generator = call_and_track_with_fallback(
                messages=[{"role": "user", "content": "hello"}],
                model_uuid="primary",
                state={},
                stream=True,
            )
            self.assertEqual(next(generator), ("content", "recovered"))

        self.assertEqual(calls, ["primary", "fallback"])
        self.assertEqual([item["fallback_attempt"] for item in metadata], [0, 1])
        self.assertEqual([item["fallback_reason"] for item in metadata], [None, "empty_response"])
        self.assertEqual(metadata[0]["model_call_id"], metadata[1]["model_call_id"])

    def test_stream_empty_response_without_fallback_is_unchanged(self):
        def tracked_call(**_kwargs):
            def empty_stream():
                if False:
                    yield None
                return {"_finish_reason": "stop"}

            return empty_stream()

        with (
            patch(
                "agentcore_metering.adapters.django.LLMTracker.call_and_track",
                side_effect=tracked_call,
            ),
            patch(
                "lens.llm_resilience.fallback_model_refs",
                return_value=[],
            ),
        ):
            generator = call_and_track_with_fallback(
                messages=[{"role": "user", "content": "hello"}],
                model_uuid="primary",
                state={},
                stream=True,
            )
            with self.assertRaises(StopIteration) as stopped:
                next(generator)
            self.assertEqual(stopped.exception.value, {"_finish_reason": "stop"})

    def test_stream_tool_call_only_response_is_not_empty(self):
        calls = []

        def tracked_call(**kwargs):
            calls.append(kwargs["model_uuid"])

            def tool_stream():
                if False:
                    yield None
                return {
                    "_finish_reason": "tool_calls",
                    "_tool_calls": [{"id": "call-1"}],
                }

            return tool_stream()

        with (
            patch(
                "agentcore_metering.adapters.django.LLMTracker.call_and_track",
                side_effect=tracked_call,
            ),
            patch(
                "lens.llm_resilience.fallback_model_refs",
                return_value=["fallback"],
            ),
        ):
            generator = call_and_track_with_fallback(
                messages=[{"role": "user", "content": "hello"}],
                model_uuid="primary",
                state={},
                stream=True,
            )
            with self.assertRaises(StopIteration) as stopped:
                next(generator)
            self.assertEqual(
                stopped.exception.value["_tool_calls"], [{"id": "call-1"}]
            )

        self.assertEqual(calls, ["primary"])

    def test_non_stream_empty_response_falls_back(self):
        calls = []

        def tracked_call(**kwargs):
            calls.append(kwargs["model_uuid"])
            if len(calls) == 1:
                raise ValueError(
                    "LLM returned empty response (finish_reason='stop' "
                    "has_reasoning_content=False reasoning_len=0 model=m)"
                )
            return "recovered", {"total_tokens": 1}

        with (
            patch(
                "agentcore_metering.adapters.django.LLMTracker.call_and_track",
                side_effect=tracked_call,
            ),
            patch(
                "lens.llm_resilience.fallback_model_refs",
                return_value=["fallback"],
            ),
        ):
            content, usage = call_and_track_with_fallback(
                messages=[{"role": "user", "content": "hello"}],
                model_uuid="primary",
                state={},
            )

        self.assertEqual(content, "recovered")
        self.assertEqual(usage, {"total_tokens": 1})
        self.assertEqual(calls, ["primary", "fallback"])

    def test_provider_5xx_and_rate_limit_are_transient(self):
        for status_code in (429, 502, 503):
            error = Mock(status_code=status_code)
            self.assertTrue(is_transient_provider_error(error))
            self.assertEqual(transient_error_code(error), MODEL_UNAVAILABLE)

    def test_authentication_error_is_not_transient(self):
        error = type("AuthenticationError", (Exception,), {})(
            "401 invalid api key"
        )

        self.assertFalse(is_transient_provider_error(error))
        self.assertEqual(transient_error_code(error), "")

    def test_configured_failover_distinguishes_provider_conditions(self):
        quota = RateLimitError(
            "quota", "openai", "model", response=httpx.Response(429, json={"error": {"code": "insufficient_quota"}})
        )
        limited = RateLimitError("insufficient_quota text alone", "openai", "model")
        cases = (
            (quota, "quota_exhausted", "rate_limited"),
            (limited, "rate_limited", "quota_exhausted"),
            (APIConnectionError("connection", "openai", "model"), "connection_error", "server_error"),
            (httpx.ReadTimeout("timeout"), "timeout", "connection_error"),
            (type("Busy", (Exception,), {"status_code": 503})(), "server_error", "connection_error"),
        )
        for error, selected, unselected in cases:
            for enabled, should_switch in (([selected], True), ([unselected], False)):
                with (
                    self.subTest(error=type(error), enabled=enabled),
                    patch("lens.llm_resilience._primary_fallback_conditions", return_value=enabled),
                    patch("lens.llm_resilience.fallback_model_refs", return_value=["fallback"]),
                    patch("agentcore_metering.adapters.django.LLMTracker.call_and_track",
                          side_effect=[error, ("recovered", {})]) as provider,
                ):
                    if should_switch:
                        self.assertEqual(call_and_track_with_fallback(model_uuid="primary"), ("recovered", {}))
                        self.assertEqual(provider.call_args.kwargs["model_uuid"], "fallback")
                    else:
                        with self.assertRaises(type(error)):
                            call_and_track_with_fallback(model_uuid="primary")
                        self.assertEqual(provider.call_count, 1)

    def test_configured_stream_empty_only_replays_after_normal_completion_without_output(self):
        cases = (
            ([], None, False),
            (["empty_response"], "stop", True),
            (["empty_response"], "length", False),
            (["empty_response"], "content_filter", False),
        )
        for enabled, finish_reason, should_switch in cases:
            terminal = {"_finish_reason": finish_reason}

            def first():
                yield from ()
                return terminal

            def backup():
                yield "content", "backup"

            with (
                self.subTest(enabled=enabled, finish_reason=finish_reason),
                patch("lens.llm_resilience._primary_fallback_conditions", return_value=enabled),
                patch("lens.llm_resilience.fallback_model_refs", return_value=["fallback"]),
                patch("agentcore_metering.adapters.django.LLMTracker.call_and_track",
                      side_effect=[first(), backup()]) as provider,
            ):
                stream = call_and_track_with_fallback(model_uuid="primary", stream=True)
                if should_switch:
                    self.assertEqual(next(stream), ("content", "backup"))
                    stream.close()
                else:
                    with self.assertRaises(StopIteration) as stopped:
                        next(stream)
                    self.assertEqual(stopped.exception.value, terminal)
                self.assertEqual(provider.call_count, 2 if should_switch else 1)

    def test_configured_nonstream_does_not_replay_tracker_filtered_or_truncated_output(self):
        primary = LLMConfig.objects.create(provider="openai", config={"model": "gpt-4o-mini", "api_key": "offline"})
        for finish_reason in ("length", "content_filter"):
            with (
                self.subTest(finish_reason=finish_reason),
                patch("lens.llm_resilience._primary_fallback_conditions", return_value=["empty_response"]),
                patch("lens.llm_resilience.fallback_model_refs", return_value=["fallback"]) as candidates,
                patch("litellm.completion") as completion,
            ):
                completion.return_value.choices = [
                    Mock(finish_reason=finish_reason, message=Mock(content="", tool_calls=None, reasoning_content=""))
                ]
                with self.assertRaisesRegex(ValueError, "LLM returned empty response"):
                    call_and_track_with_fallback(
                        model_uuid=str(primary.uuid), messages=[{"role": "user", "content": "hello"}]
                    )
                completion.assert_called_once()
                candidates.assert_not_called()

    def test_fallback_configs_use_only_explicit_active_models(self):
        primary = LLMConfig.objects.create(
            scope=LLMConfig.Scope.GLOBAL,
            model_type=LLMConfig.MODEL_TYPE_LLM,
            provider="deepseek",
            config={"model": "deepseek-v4", "fallback_model_uuid": ""},
            is_active=True,
            is_default=True,
        )
        explicit = LLMConfig.objects.create(
            scope=LLMConfig.Scope.GLOBAL,
            model_type=LLMConfig.MODEL_TYPE_LLM,
            provider="qwen",
            config={"model": "qwen-plus"},
            is_active=True,
        )
        primary.config["fallback_model_uuid"] = str(explicit.uuid)
        primary.save(update_fields=["config"])
        safety_net = LLMConfig.objects.create(
            scope=LLMConfig.Scope.GLOBAL,
            model_type=LLMConfig.MODEL_TYPE_LLM,
            provider="openai",
            config={"model": "gpt-4o-mini"},
            is_active=True,
        )

        from lens.models import LLMConfigScope

        for config in (primary, explicit, safety_net):
            LLMConfigScope.objects.create(config=config, tenant=None)

        self.assertEqual(
            fallback_model_refs(primary.uuid), [str(explicit.uuid)]
        )
        safety_net.is_active = False
        safety_net.save(update_fields=["is_active"])
        self.assertEqual(
            fallback_model_refs(primary.uuid), [str(explicit.uuid)]
        )
