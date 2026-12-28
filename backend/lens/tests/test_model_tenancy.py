"""Model management, provider spending and immutable billing isolation."""

import csv
import io
import time
from datetime import datetime, timedelta
from unittest.mock import patch

import httpx
from agentcore_metering.adapters.django.models import LLMConfig, LLMUsage
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import AuditLog, Profile, Tenant, TenantDelegation, TenantMembership
from lens.lensnode_auth import hash_lensnode_token
from lens.model_scope import model_call_scope
from lens.models import Assistant, LensNode, LLMConfigScope, LLMUsageScope, Message, Run, RunExecution, Session
from lens.runtime_capabilities import SNAPSHOT_KEY
from lens.tests.runtime_fixtures import runtime_contract

ROOT = "/api/v1/admin/"


class ModelTenancyTests(TestCase):
    """All legacy URL shapes must enforce the same boundary."""

    def setUp(self):
        self.a = Tenant.objects.create(name="Model A", slug="model-a")
        self.b = Tenant.objects.create(name="Model B", slug="model-b")
        users = get_user_model()
        self.admin = users.objects.create_user(username="model-a")
        self.staff = users.objects.create_user(username="model-b", is_staff=True)
        self.platform = users.objects.create_user(username="model-platform")
        Profile.objects.update_or_create(user=self.platform, defaults={"platform_role": "super_admin"})
        for user, tenant in ((self.admin, self.a), (self.staff, self.b)):
            TenantMembership.objects.create(user=user, tenant=tenant, role="tenant_admin")
        self.ca = self.model(self.a)
        self.cb = self.model(self.b)
        self.cp = self.model(None)
        self.client = APIClient()
        self.client.force_authenticate(self.admin)

    def model(self, tenant, **kwargs):
        """Fixtures explicitly own their configurations."""

        config = LLMConfig.objects.create(
            provider="openai", config={"api_key": "private-provider-key", "model": "gpt-4o-mini"}, **kwargs
        )
        LLMConfigScope.objects.create(config=config, tenant=tenant)
        return config

    def test_nonstaff_tenant_admin_sees_only_owned_models(self):
        for suffix in ("llm-config/", "llm-config/all/"):
            response = self.client.get(ROOT + suffix)
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual([row["uuid"] for row in response.data], [str(self.ca.uuid)])
            self.assertNotIn("private-provider-key", str(response.data))

    def test_platform_and_tenant_are_separate_and_unowned_models_stay_hidden(self):
        LLMConfig.objects.create(provider="openai")
        self.client.force_authenticate(self.platform)
        response = self.client.get(ROOT + "llm-config/all/")
        self.assertEqual([row["uuid"] for row in response.data], [str(self.cp.uuid)])
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.get(ROOT + "llm-config/", HTTP_X_MODEL_SCOPE="platform").status_code, 403)

    def test_dual_role_uses_only_own_models_in_tenant_console(self):
        TenantMembership.objects.create(user=self.platform, tenant=self.a, role="tenant_admin")
        self.client.force_authenticate(self.platform)
        url = ROOT + "llm-config/all/"
        tenant_response = self.client.get(url, HTTP_X_CONSOLE_SCOPE="tenant")
        self.assertEqual(tenant_response.status_code, 200, tenant_response.data)
        self.assertEqual([row["uuid"] for row in tenant_response.data], [str(self.ca.uuid)])
        platform_response = self.client.get(url)
        self.assertEqual(platform_response.status_code, 200, platform_response.data)
        self.assertEqual([row["uuid"] for row in platform_response.data], [str(self.cp.uuid)])
        response = self.client.get(url, HTTP_X_CONSOLE_SCOPE="tenant", HTTP_X_MODEL_SCOPE="platform")
        self.assertEqual(response.status_code, 403)

    def test_cross_scope_detail_update_delete_are_not_found(self):
        for ref in (str(self.cb.uuid), self.cb.pk, str(self.cp.uuid)):
            url = ROOT + f"llm-config/{ref}/"
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertEqual(self.client.put(url, {"is_active": False}, format="json").status_code, 404)
            self.assertEqual(self.client.delete(url).status_code, 404)

    def test_cross_scope_tests_never_contact_provider(self):
        with patch("agentcore_metering.adapters.django.views.config_validation.validate_llm_config") as validate, patch(
            "agentcore_metering.adapters.django.views.config_validation.run_test_call"
        ) as call:
            for ref in (self.cb, self.cp):
                payload = {"config_uuid": str(ref.uuid), "provider": "openai", "config": {"api_key": "***"}}
                self.assertEqual(self.client.post(ROOT + "llm-config/test/", payload, format="json").status_code, 404)
                payload["prompt"] = "test"
                self.assertEqual(
                    self.client.post(ROOT + "llm-config/test-call/", payload, format="json").status_code, 404
                )
            validate.assert_not_called()
            call.assert_not_called()

    def test_legacy_selector_pair_cannot_authorize_another_id(self):
        payload = {"config_uuid": str(self.ca.uuid), "config_id": self.cb.pk, "prompt": "test"}
        self.assertEqual(self.client.post(ROOT + "llm-config/test-call/", payload, format="json").status_code, 404)

    def test_create_default_and_update_do_not_modify_other_scopes(self):
        self.cb.is_default = True
        self.cb.save()
        self.cp.is_default = True
        self.cp.save()
        response = self.client.post(
            ROOT + "llm-config/",
            {
                "provider": "openai",
                "config": {"model": "gpt-4o-mini", "api_key": "new-secret"},
                "is_default": True,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        obj = LLMConfig.objects.get(uuid=response.data["uuid"])
        self.assertEqual(obj.ownership.tenant, self.a)
        response = self.client.put(
            ROOT + f"llm-config/{obj.uuid}/",
            {
                "config": {"model": "gpt-4o-mini", "api_key": "***"},
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        obj.refresh_from_db()
        self.assertEqual(obj.config["api_key"], "new-secret")
        for config in (self.cb, self.cp):
            config.refresh_from_db()
            self.assertTrue(config.is_default)

    def test_bulk_unavailable_selection_is_atomic(self):
        for unavailable in (self.cb.uuid, "00000000-0000-0000-0000-000000000000"):
            with self.subTest(unavailable=unavailable):
                response = self.client.post(
                    ROOT + "llm-config/bulk/",
                    {"config_ids": [str(self.ca.uuid), str(unavailable)], "action": "disable"},
                    format="json",
                )
                self.assertEqual(response.status_code, 400)
                self.ca.refresh_from_db()
                self.assertTrue(self.ca.is_active)

    def test_bulk_disable_updates_only_selected_models_and_their_timestamps(self):
        other = self.model(self.a)
        selected = [self.ca.pk, other.pk]
        previous = timezone.now() - timedelta(days=1)
        LLMConfig.objects.filter(pk__in=selected).update(updated_at=previous)
        response = self.client.post(
            ROOT + "llm-config/bulk/",
            {"config_ids": [str(self.ca.uuid), str(other.uuid)], "action": "disable"},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["count"], 2)
        for config in (self.ca, other):
            config.refresh_from_db()
            self.assertFalse(config.is_active)
            self.assertGreater(config.updated_at, previous)
        self.cb.refresh_from_db()
        self.assertTrue(self.cb.is_active)

    def test_bulk_delete_removes_every_selected_owned_model(self):
        other = self.model(self.a)
        response = self.client.post(
            ROOT + "llm-config/bulk/",
            {"config_ids": [str(self.ca.uuid), str(other.uuid)], "action": "delete"},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["count"], 2)
        self.assertFalse(LLMConfig.objects.filter(pk__in=[self.ca.pk, other.pk]).exists())
        self.assertTrue(LLMConfig.objects.filter(pk=self.cb.pk).exists())

    def test_disabling_default_clears_only_its_scope_default(self):
        self.ca.is_default = True
        self.ca.save()
        response = self.client.put(ROOT + f"llm-config/{self.ca.uuid}/", {"is_active": False}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.ca.refresh_from_db()
        self.assertFalse(self.ca.is_active)
        self.assertFalse(self.ca.is_default)

    def test_nested_masked_credentials_survive_read_edit_roundtrip(self):
        self.ca.config.update({"auth": {"token": "nested-token"}, "headers": [{"secret": "nested-secret"}]})
        self.ca.save()
        url = ROOT + f"llm-config/{self.ca.uuid}/"
        data = self.client.get(url).data
        self.assertNotIn("nested-token", str(data))
        self.assertNotIn("nested-secret", str(data))
        response = self.client.put(url, {"config": data["config"], "is_default": True}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.ca.refresh_from_db()
        self.assertEqual(self.ca.config["auth"]["token"], "nested-token")
        self.assertEqual(self.ca.config["headers"][0]["secret"], "nested-secret")

    def test_vision_fallback_must_support_images(self):
        backup = self.model(self.a)
        backup.config["vision"] = False
        backup.save()
        response = self.client.put(
            ROOT + f"llm-config/{self.ca.uuid}/",
            {"config": {"vision": True, "fallback_model_uuids": [str(backup.uuid)]}},
            format="json",
        )
        self.assertEqual(response.status_code, 400, response.data)
        self.ca.refresh_from_db()
        self.assertNotIn("fallback_model_uuids", self.ca.config)

    def test_order_only_update_preserves_other_settings_and_rejects_stale_drafts(self):
        first = self.model(self.a)
        second = self.model(self.a)
        first_order = [str(first.uuid), str(second.uuid)]
        second_order = first_order[::-1]
        self.ca.config.update(fallback_model_uuid=str(first.uuid), temperature=0.25)
        self.ca.save(update_fields=["config"])
        url = ROOT + f"llm-config/{self.ca.uuid}/"

        def update(expected, order):
            return self.client.put(
                url, {"expected_fallback_model_uuids": expected, "config": {"fallback_model_uuids": order}},
                format="json",
            )

        result = update([first_order[0]], first_order)
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data["config"]["fallback_model_uuids"], first_order)
        self.assertEqual(update(first_order, second_order).status_code, 200)
        self.assertEqual(update(first_order, []).status_code, 409)
        self.ca.refresh_from_db()
        self.assertEqual(self.ca.config["fallback_model_uuids"], second_order)
        self.assertNotIn("fallback_model_uuid", self.ca.config)
        self.assertEqual(self.ca.config["temperature"], 0.25)
        self.assertEqual(self.ca.config["api_key"], "private-provider-key")
        self.assertEqual(update(second_order, []).status_code, 200)
        self.ca.refresh_from_db()
        self.assertEqual(self.ca.config["fallback_model_uuids"], [])

    def test_defaults_are_independent_per_model_type(self):
        embedding = self.model(self.a, model_type="embedding")
        embedding.config["model"] = "text-embedding-3-small"
        embedding.save()
        self.ca.is_default = True
        self.ca.save()
        response = self.client.put(ROOT + f"llm-config/{embedding.uuid}/", {"is_default": True}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.ca.refresh_from_db()
        embedding.refresh_from_db()
        self.assertTrue(self.ca.is_default)
        self.assertTrue(embedding.is_default)

    def test_fallback_conditions_are_validated_and_compared_before_saving(self):
        backup = self.model(self.a)
        order = [str(backup.uuid)]
        self.ca.config["fallback_model_uuids"] = order
        self.ca.save(update_fields=["config"])
        url = ROOT + f"llm-config/{self.ca.uuid}/"

        def update(expected, conditions):
            return self.client.put(
                url,
                {"expected_fallback_conditions": expected, "config": {"fallback_conditions": conditions}},
                format="json",
            )

        for invalid in ("timeout", ["unknown"], ["timeout", "timeout"], [{}]):
            with self.subTest(invalid=invalid):
                self.assertEqual(update(None, invalid).status_code, 400)
        saved = update(None, ["timeout", "empty_response"])
        self.assertEqual(saved.status_code, 200, saved.data)
        self.assertEqual(update(None, []).status_code, 409)
        self.assertEqual(update(["timeout", "empty_response"], []).data["config"]["fallback_conditions"], [])
        self.ca.refresh_from_db()
        self.assertEqual(self.ca.config["fallback_model_uuids"], order)
        self.assertEqual(self.ca.config["api_key"], "private-provider-key")
        self.assertNotIn("fallback_conditions", update([], None).data["config"])
        backup.is_active = False
        backup.save(update_fields=["is_active"])
        self.assertEqual(update(None, []).data["config"]["fallback_model_uuids"], order)

    def test_runtime_uses_the_primary_credential_scopes_fallback_conditions(self):
        from lens.llm_resilience import call_and_track_with_fallback

        for primary, tenant, platform_model in ((self.ca, self.a, False), (self.cp, None, True)):
            backup = self.model(tenant)
            primary.config.update(fallback_model_uuids=[str(backup.uuid)], fallback_conditions=[])
            primary.save(update_fields=["config"])
            error = type("Busy", (Exception,), {"status_code": 503})()
            state = {"user_id": self.admin.pk, "_platform_model": platform_model}
            kwargs = {"model_uuid": str(primary.uuid), "messages": [], "state": state}
            with patch("agentcore_metering.adapters.django.LLMTracker.call_and_track", side_effect=error) as provider:
                with self.assertRaises(type(error)):
                    call_and_track_with_fallback(**kwargs)
                self.assertEqual(provider.call_count, 1)
            primary.config["fallback_conditions"] = ["server_error"]
            primary.save(update_fields=["config"])
            with patch(
                "agentcore_metering.adapters.django.LLMTracker.call_and_track", side_effect=[error, ("ok", {})]
            ) as provider:
                self.assertEqual(call_and_track_with_fallback(**kwargs), ("ok", {}))
                self.assertEqual(provider.call_args.kwargs["model_uuid"], str(backup.uuid))

    def test_fallback_runtime_partial_update_validates_and_guards_saved_provider_settings(self):
        from agentcore_metering.adapters.django.services.litellm_params import build_litellm_params_from_config

        from lens.llm_resilience import call_and_track_with_fallback

        url = ROOT + f"llm-config/{self.ca.uuid}/"
        default = {"request_timeout_seconds": None, "num_retries": None}

        def update(expected, **config):
            return self.client.put(url, {"expected_fallback_runtime": expected, "config": config}, format="json")

        for invalid in (
            {"request_timeout_seconds": 0},
            {"request_timeout_seconds": 3.5},
            {"num_retries": 11},
            {"num_retries": True},
        ):
            with self.subTest(invalid=invalid):
                self.assertEqual(update(default, **invalid).status_code, 400)
        self.assertEqual(update(default, request_timeout_seconds=47, num_retries=0).status_code, 200)
        self.assertEqual(update(default, num_retries=2).status_code, 409)
        self.ca.refresh_from_db()
        resolved = build_litellm_params_from_config(self.ca.provider, self.ca.config)
        self.assertEqual((resolved["timeout"], resolved["num_retries"]), (47, 0))
        self.assertEqual(self.ca.config["api_key"], "private-provider-key")
        error = type("Busy", (Exception,), {"status_code": 503})()
        with patch("litellm.completion", side_effect=error) as completion:
            with self.assertRaises(type(error)):
                call_and_track_with_fallback(
                    model_uuid=str(self.ca.uuid),
                    messages=[{"role": "user", "content": "offline test"}],
                    state={"user_id": self.admin.pk},
                )
        completion.assert_called_once()
        self.assertGreater(completion.call_args.kwargs["timeout"], 46)
        self.assertLessEqual(completion.call_args.kwargs["timeout"], 47)
        self.assertEqual(
            update({"request_timeout_seconds": 47, "num_retries": 0}, num_retries=None).status_code, 200
        )
        self.ca.refresh_from_db()
        self.assertEqual(self.ca.config["request_timeout_seconds"], 47)
        self.assertIsNone(self.ca.config["num_retries"])

    def test_fallback_chain_caps_each_provider_by_the_remaining_budget(self):
        from lens.llm_resilience import call_and_track_with_fallback

        first, second = self.model(self.a), self.model(self.a)
        self.ca.config.update(
            model="primary",
            request_timeout_seconds=500,
            num_retries=0,
            fallback_model_uuids=[str(first.uuid), str(second.uuid)],
        )
        for model, name in ((first, "first"), (second, "second")):
            model.config.update(model=name, request_timeout_seconds=500, num_retries=0)
            model.save(update_fields=["config"])
        self.ca.save(update_fields=["config"])
        now = time.monotonic()
        attempts = []
        error = type("Busy", (Exception,), {"status_code": 503})()

        def provider(**params):
            nonlocal now
            attempts.append((params["model"].split("/")[-1], params["timeout"]))
            now += 450 if len(attempts) == 1 else 150
            raise error

        with patch("time.monotonic", side_effect=lambda: now), patch("litellm.completion", side_effect=provider):
            with self.assertRaisesRegex(httpx.TimeoutException, "failover time budget"):
                call_and_track_with_fallback(
                    model_uuid=str(self.ca.uuid),
                    messages=[{"role": "user", "content": "offline"}],
                    state={"user_id": self.admin.pk},
                )
        self.assertEqual(attempts, [("primary", 500), ("first", 150)])
        self.assertEqual(LLMUsage.objects.filter(ownership__tenant=self.a).count(), 2)

    def test_fallback_switches_immediately_on_explicit_quota_but_retries_throttling(self):
        from lens.llm_resilience import call_and_track_with_fallback

        backup = self.model(self.a)
        self.ca.config.update(model="primary", num_retries=2, fallback_model_uuids=[str(backup.uuid)])
        self.ca.save(update_fields=["config"])
        backup.config["model"] = "backup"
        backup.save(update_fields=["config"])
        quota = type("Quota", (Exception,), {"status_code": 429, "code": "insufficient_quota"})()
        throttled = type("Throttle", (Exception,), {"status_code": 429})()

        for failures, expected in (
            ([quota], ["primary", "backup"]),
            ([throttled, quota], ["primary", "primary", "backup"]),
        ):
            attempts = []
            failures = iter(failures)

            def provider(**params):
                from litellm import ModelResponse

                attempts.append(params["model"].split("/")[-1])
                if attempts[-1] == "primary":
                    raise next(failures, AssertionError("Unexpected repeat of quota exhaustion"))
                return ModelResponse(choices=[{"message": {"role": "assistant", "content": "offline"}}])

            with (
                patch("litellm.completion", side_effect=provider),
                patch(
                    "agentcore_metering.adapters.django.services.litellm_retry.calculate_retry_delay", return_value=0
                ),
            ):
                result, _ = call_and_track_with_fallback(
                    model_uuid=str(self.ca.uuid),
                    messages=[{"role": "user", "content": "offline"}],
                    state={"user_id": self.admin.pk},
                )
            self.assertEqual(result, "offline")
            self.assertEqual(attempts, expected)

    def test_stream_quota_switches_before_output_and_deadline_does_not_replay(self):
        from litellm import ModelResponse

        from lens.llm_resilience import call_and_track_with_fallback

        backup = self.model(self.a)
        backup.config["model"] = "backup"
        backup.save(update_fields=["config"])
        self.ca.config.update(model="primary", num_retries=2, fallback_model_uuids=[str(backup.uuid)])
        self.ca.save(update_fields=["config"])
        quota = type("Quota", (Exception,), {"status_code": 429, "code": "insufficient_quota"})()
        now = time.monotonic()
        attempts = []
        closed = []

        def provider(**params):
            attempts.append(params["model"].split("/")[-1])

            def chunks():
                nonlocal now
                try:
                    if attempts[-1] == "primary":
                        raise quota
                    yield ModelResponse(stream=True, choices=[{"delta": {"content": "first"}}])
                    now += 601
                    yield ModelResponse(stream=True, choices=[{"delta": {"content": "too late"}}])
                finally:
                    closed.append(attempts[-1])

            return chunks()

        with patch("time.monotonic", side_effect=lambda: now), patch("litellm.completion", side_effect=provider):
            stream = call_and_track_with_fallback(
                model_uuid=str(self.ca.uuid),
                messages=[{"role": "user", "content": "offline"}],
                state={"user_id": self.admin.pk},
                stream=True,
            )
            self.assertEqual(next(stream), ("content", "first"))
            with self.assertRaisesRegex(httpx.TimeoutException, "failover time budget"):
                next(stream)
        self.assertEqual(attempts, ["primary", "backup"])
        self.assertEqual(closed, attempts)

    def test_configured_cooldown_skips_the_primary_then_recovers_on_live_traffic(self):
        from lens.llm_resilience import call_and_track_with_fallback

        backup = self.model(self.a)
        self.ca.config.update(
            fallback_model_uuids=[str(backup.uuid)], fallback_cooldown_seconds=10, fallback_auto_recover=True
        )
        self.ca.save(update_fields=["config"])
        error = type("Busy", (Exception,), {"status_code": 503})()
        primary_ref, backup_ref = str(self.ca.uuid), str(backup.uuid)
        state = {"user_id": self.admin.pk}
        t0 = timezone.now()
        kwargs = {"model_uuid": primary_ref, "messages": [{"role": "user", "content": "offline"}], "state": state}
        attempts = []

        def provider(**call):
            attempts.append(call)
            if len(attempts) == 1:
                raise error
            if len(attempts) == 4:
                self.assertEqual(call_and_track_with_fallback(**kwargs), ("backup", {}))
            return ("primary" if call["model_uuid"] == primary_ref else "backup"), {}

        with (
            patch("django.utils.timezone.now", return_value=t0) as clock,
            patch("agentcore_metering.adapters.django.LLMTracker.call_and_track", side_effect=provider),
        ):
            self.assertEqual(call_and_track_with_fallback(**kwargs), ("backup", {}))
            self.assertEqual(call_and_track_with_fallback(**kwargs), ("backup", {}))
            clock.return_value = t0 + timedelta(seconds=10)
            self.assertEqual(call_and_track_with_fallback(**kwargs), ("primary", {}))
            self.assertEqual(call_and_track_with_fallback(**kwargs), ("primary", {}))
            self.assertEqual(
                [call["model_uuid"] for call in attempts],
                [primary_ref, backup_ref, backup_ref, primary_ref, backup_ref, primary_ref],
            )
            self.assertEqual(attempts[2]["state"]["metadata"]["fallback_reason"], "circuit_open")

    def test_manual_circuit_reset_rejects_foreign_scope_and_invalidates_older_calls(self):
        from lens.model_circuit import ModelCircuit

        url = ROOT + f"llm-config/{self.ca.uuid}/"
        reset = url + "fallback-reset/"
        baseline = {"fallback_cooldown_seconds": None, "fallback_auto_recover": None}
        for invalid in ({"fallback_cooldown_seconds": 3601}, {"fallback_auto_recover": "false"}):
            self.assertEqual(self.client.put(url, {"config": invalid}, format="json").status_code, 400)
        self.assertEqual(
            self.client.put(
                url,
                {"expected_fallback_recovery": baseline, "config": {"fallback_cooldown_seconds": 10}},
                format="json",
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.put(
                url,
                {"expected_fallback_recovery": baseline, "config": {"fallback_auto_recover": False}},
                format="json",
            ).status_code,
            409,
        )
        circuit = ModelCircuit.for_call(self.ca.uuid, self.a, self.a)
        circuit.open()
        self.assertTrue(self.client.get(url).data["fallback_circuit_open"])
        self.assertEqual(
            self.client.put(url, {"config": {"fallback_auto_recover": False}}, format="json").status_code, 200
        )
        self.assertTrue(self.client.get(url).data["fallback_circuit_open"])
        circuit = ModelCircuit.for_call(self.ca.uuid, self.a, self.a)
        with patch("django.utils.timezone.now", return_value=timezone.now() + timedelta(hours=1)):
            self.assertIsNone(circuit.admit_probe())
        self.assertEqual(self.client.post(ROOT + f"llm-config/{self.cb.uuid}/fallback-reset/").status_code, 404)
        self.assertEqual(self.client.post(reset).status_code, 204)
        circuit.open()
        self.assertFalse(self.client.get(url).data["fallback_circuit_open"])

    def test_platform_circuit_isolated_by_billing_tenant_and_skips_are_not_missing_attempts(self):
        from lens.llm_resilience import call_and_track_with_fallback

        backup = self.model(None)
        self.cp.config.update(
            fallback_model_uuids=[str(backup.uuid)], fallback_cooldown_seconds=60, fallback_auto_recover=False
        )
        self.cp.save(update_fields=["config"])
        error = type("Busy", (Exception,), {"status_code": 503})()
        calls = []

        def provider(**kwargs):
            calls.append(kwargs["model_uuid"])
            if len(calls) == 1:
                raise error
            metadata = kwargs["state"]["metadata"]
            LLMUsage.objects.create(user=self.admin, model="offline", metadata=metadata, success=True)
            return "ok", {}

        with patch("agentcore_metering.adapters.django.LLMTracker.call_and_track", side_effect=provider):
            for tenant in (self.a, self.b, self.a):
                call_and_track_with_fallback(
                    model_uuid=str(self.cp.uuid),
                    messages=[{"role": "user", "content": "offline"}],
                    state={"_model_scope": (tenant,), "_platform_model": True},
                )
        self.assertEqual(calls, [str(self.cp.uuid), str(backup.uuid), str(self.cp.uuid), str(backup.uuid)])
        usage = LLMUsage.objects.get(metadata__fallback_reason="circuit_open")
        self.assertEqual(usage.ownership.tenant, self.a)
        history = self.client.get(ROOT + f"llm-usage/{usage.pk}/attempts/")
        self.assertEqual(history.status_code, 200, history.data)
        self.assertTrue(history.data["primary_skipped"])
        self.assertFalse(history.data["incomplete"])
        self.assertEqual(len(history.data["attempts"]), 1)
        self.assertEqual(history.data["attempts"][0]["reason"], "circuit_open")

    def test_stream_recovery_failure_after_output_reopens_without_replay(self):
        from lens.llm_resilience import call_and_track_with_fallback
        from lens.model_circuit import ModelCircuit

        backup = self.model(self.a)
        self.ca.config.update(fallback_model_uuids=[str(backup.uuid)], fallback_cooldown_seconds=10)
        self.ca.save(update_fields=["config"])
        circuit = ModelCircuit.for_call(self.ca.uuid, self.a, self.a)
        circuit.open()
        t1 = timezone.now() + timedelta(seconds=11)
        error = type("Busy", (Exception,), {"status_code": 503})()

        def fails_after_output():
            yield "content", "partial"
            raise error

        with (
            patch("django.utils.timezone.now", return_value=t1),
            patch(
                "agentcore_metering.adapters.django.LLMTracker.call_and_track", return_value=fails_after_output()
            ) as provider,
        ):
            stream = call_and_track_with_fallback(
                model_uuid=str(self.ca.uuid),
                messages=[{"role": "user", "content": "offline"}],
                state={"user_id": self.admin.pk},
                stream=True,
            )
            self.assertEqual(next(stream), ("content", "partial"))
            with self.assertRaises(type(error)):
                next(stream)
            provider.assert_called_once()
        state = circuit.states().get()
        self.assertEqual(state.open_until, t1 + timedelta(seconds=10))
        self.assertIsNone(state.probe_token)

    def test_fallbacks_reject_foreign_duplicate_and_cycles(self):
        local = self.model(self.a)
        for refs in ([str(self.cb.uuid)], [str(local.uuid), str(local.uuid)], [str(self.ca.uuid)]):
            response = self.client.put(
                ROOT + f"llm-config/{self.ca.uuid}/",
                {
                    "config": {"fallback_model_uuids": refs},
                },
                format="json",
            )
            self.assertEqual(response.status_code, 400, response.data)
        local.config["fallback_model_uuids"] = [str(self.ca.uuid)]
        local.save()
        response = self.client.put(
            ROOT + f"llm-config/{self.ca.uuid}/",
            {
                "config": {"fallback_model_uuids": [str(local.uuid)]},
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400, response.data)

    def test_usage_ownership_survives_membership_move(self):
        with model_call_scope(self.a):
            usage = LLMUsage.objects.create(user=self.admin, model="example", total_tokens=12)
        TenantMembership.objects.filter(user=self.admin).update(tenant=self.b)
        usage.refresh_from_db()
        self.assertEqual(usage.ownership.tenant, self.a)

    def test_member_and_staff_without_membership_cannot_manage_models(self):
        """Staff flags do not substitute for model-administrator ownership."""

        for role in ("member", None):
            user = get_user_model().objects.create_user(username=f"model-{role}", is_staff=True)
            if role:
                TenantMembership.objects.create(user=user, tenant=self.a, role=role)
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get(ROOT + "llm-config/all/").status_code, 403)

    def test_delegation_selects_tenant_and_readonly_blocks_spending(self):
        """Platform operators must explicitly enter a tenant to manage its models."""

        delegation = TenantDelegation.objects.create(
            platform_user=self.platform,
            tenant=self.a,
            reason="Model acceptance",
            expires_at=timezone.now() + timedelta(minutes=10),
            mode="readonly",
        )
        self.client.force_authenticate(self.platform)
        headers = {"HTTP_X_DELEGATION_ID": str(delegation.uuid)}
        response = self.client.get(ROOT + "llm-config/all/", **headers)
        self.assertEqual([row["uuid"] for row in response.data], [str(self.ca.uuid)])
        for suffix, body in (
            ("llm-config/", {"provider": "openai"}),
            ("llm-config/test-call/", {"config_uuid": str(self.ca.uuid), "prompt": "test"}),
            ("llm-config/test/", {"provider": "openai"}),
        ):
            self.assertEqual(self.client.post(ROOT + suffix, body, format="json", **headers).status_code, 403)
        delegation.mode = "operational"
        delegation.save()
        response = self.client.post(ROOT + "llm-config/", {"provider": "openai"}, format="json", **headers)
        self.assertEqual(response.status_code, 201, response.data)
        config = LLMConfig.objects.get(uuid=response.data["uuid"])
        self.assertEqual(config.ownership.tenant, self.a)
        self.assertTrue(AuditLog.objects.filter(action="llm_config.create", tenant=self.a).exists())

    def test_stream_usage_is_owned_during_iteration(self):
        """Streaming runs after the HTTP handler returns and must retain billing scope."""

        def stream(**kwargs):
            """Record inside lazy iteration just like the vendor tracker."""

            LLMUsage.objects.create(user=self.platform, model="stream", total_tokens=3)
            yield "content", "ok"
            return {"total_tokens": 3}

        with patch("agentcore_metering.adapters.django.views.config_validation.run_test_call_stream", stream):
            response = self.client.post(
                ROOT + "llm-config/test-call/",
                {
                    "config_uuid": str(self.ca.uuid),
                    "prompt": "test",
                    "stream": True,
                },
                format="json",
            )
            self.assertEqual(response.status_code, 200)
            self.assertIn(b"ok", b"".join(response.streaming_content))
        self.assertEqual(LLMUsage.objects.get(model="stream").ownership.tenant, self.a)
        unknown = LLMUsage.objects.create(user=self.admin, model="unknown")
        self.assertFalse(LLMUsageScope.objects.filter(usage=unknown).exists())

    def test_usage_and_stats_only_include_owned_rows_and_separate_currencies(self):
        """Global series, arbitrary user filters and provider errors cannot leak data."""

        for tenant, tokens, cost, currency in (
            (self.a, 10, 1, "USD"),
            (self.a, 20, 2, "CNY"),
            (self.a, 1, None, "USD"),
            (self.b, 200, 500, "USD"),
            (None, 900, 1000, "USD"),
        ):
            with model_call_scope(tenant):
                LLMUsage.objects.create(
                    user=self.admin,
                    model="scoped",
                    total_tokens=tokens,
                    cost=cost,
                    cost_currency=currency,
                    success=False,
                    error="private-provider-key",
                    metadata={"prompt": "private prompt"},
                )
        response = self.client.get(
            ROOT + "token-stats/",
            {
                "granularity": "day",
                "use_series": 1,
                "start_date": timezone.now().date().isoformat(),
                "end_date": timezone.now().date().isoformat(),
            },
        )
        self.assertEqual(response.status_code, 200, response.data)
        summary = response.data["summary"]
        self.assertEqual(summary["total_tokens"], 31)
        self.assertEqual(summary["cost_totals"], {"USD": 1.0, "CNY": 2.0})
        self.assertIsNone(summary["total_cost"])
        self.assertEqual(summary["unpriced_calls"], 1)
        self.assertEqual(sum(row["total_tokens"] for row in response.data["series"]["items"]), 31)
        response = self.client.get(ROOT + "llm-usage/")
        self.assertEqual(response.data["total"], 3)
        self.assertNotIn("private", str(response.data))
        export = self.client.get(ROOT + "llm-usage/export/")
        self.assertEqual(export.status_code, 200)
        self.assertIn("attachment", export["Content-Disposition"])
        csv = b"".join(export.streaming_content).decode("utf-8-sig")
        self.assertIn("scoped", csv)
        self.assertNotIn("private-provider-key", csv)
        self.assertNotIn("private prompt", csv)
        for suffix in ("token-stats/", "llm-usage/"):
            self.assertEqual(self.client.get(ROOT + suffix, {"start_date": "2026-99-99"}).status_code, 400)

    def test_usage_export_respects_scope_filters_and_neutralizes_spreadsheet_formulas(self):
        """Export all matching pages without exposing other scopes or raw provider data."""

        self.admin.username = "=danger"
        self.admin.save(update_fields=["username"])
        for tenant, model, success in (
            (self.a, "=model,quoted", True),
            (self.a, "=model second", True),
            (self.a, "other-model", False),
            (self.b, "foreign-model", True),
            (None, "platform-model", True),
        ):
            with model_call_scope(tenant):
                LLMUsage.objects.create(
                    user=self.admin,
                    model=model,
                    success=success,
                    error="private-error",
                    metadata={"prompt": "private-prompt"},
                )
        url = ROOT + "llm-usage/export/"
        response = self.client.get(url, {"search": "model", "success": "true", "page_size": 1})
        self.assertEqual(response.status_code, 200)
        raw = b"".join(response.streaming_content).decode("utf-8-sig")
        rows = list(csv.reader(io.StringIO(raw)))
        self.assertEqual(len(rows), 3)
        self.assertEqual({row[2] for row in rows[1:]}, {"'=model,quoted", "'=model second"})
        self.assertTrue(all(row[1] == "'=danger" for row in rows[1:]))
        self.assertNotIn("private", raw)
        self.assertNotIn("foreign", raw)
        self.assertNotIn("platform", raw)
        self.assertEqual(self.client.get(url, {"start_date": "2026-99-99"}).status_code, 400)
        self.assertEqual(self.client.get(url, HTTP_X_MODEL_SCOPE="platform").status_code, 403)
        self.client.force_authenticate(self.platform)
        platform = self.client.get(url)
        platform_csv = b"".join(platform.streaming_content).decode("utf-8-sig")
        self.assertIn("platform-model", platform_csv)
        self.assertNotIn("foreign-model", platform_csv)
        self.assertNotIn("=model second", platform_csv)

    def test_platform_model_stats_aggregate_owned_usage_without_user_details(self):
        """Include all billing scopes without expanding access to individual records."""

        now = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)
        for hour, (tenant, model, tokens, cost, currency) in enumerate(
            (
                (self.a, "tenant-a-model", 10, 1, "USD"),
                (self.b, "tenant-b-model", 20, 2, "CNY"),
                (None, "platform-model", 30, None, "USD"),
                (self.a, "tenant-a-model", 100, 3, "USD"),
            )
        ):
            with model_call_scope(tenant):
                usage = LLMUsage.objects.create(
                    user=self.admin, model=model, total_tokens=tokens, cost=cost, cost_currency=currency
                )
            LLMUsage.objects.filter(pk=usage.pk).update(created_at=now + timedelta(hours=hour))
        unowned = LLMUsage.objects.create(model="unknown-model", total_tokens=999)
        LLMUsage.objects.filter(pk=unowned.pk).update(created_at=now)
        url = ROOT + "platform-token-stats/"
        params = {
            "granularity": "day",
            "timezone": "UTC",
            "start_date": now.date().isoformat(),
            "end_date": now.date().isoformat(),
        }
        self.assertEqual(self.client.get(url, params, HTTP_X_MODEL_SCOPE="platform").status_code, 403)

        self.client.force_authenticate(self.platform)
        self.assertEqual(self.client.get(url, params, HTTP_X_CONSOLE_SCOPE="tenant").status_code, 403)
        delegation = TenantDelegation.objects.create(
            platform_user=self.platform,
            tenant=self.a,
            reason="Inspect model usage",
            expires_at=timezone.now() + timedelta(minutes=10),
            mode="readonly",
        )
        self.assertEqual(self.client.get(url, params, HTTP_X_DELEGATION_ID=str(delegation.uuid)).status_code, 403)

        response = self.client.get(url, params)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["summary"]["total_calls"], 4)
        self.assertEqual(response.data["summary"]["total_tokens"], 160)
        self.assertEqual(response.data["summary"]["cost_totals"], {"USD": 4.0, "CNY": 2.0})
        self.assertEqual(
            {row["model"]: row["total_tokens"] for row in response.data["by_model"]},
            {"tenant-a-model": 110, "tenant-b-model": 20, "platform-model": 30},
        )
        self.assertEqual(sum(row["total_tokens"] for row in response.data["series"]["items"]), 160)
        self.assertEqual(response.data["token_peak"]["top_model"], "tenant-a-model")
        self.assertIsNone(response.data["token_peak"]["top_user"])
        for filter_params in ({"user_id": self.admin.pk}, {"search": self.admin.username}):
            self.assertEqual(self.client.get(url, {**params, **filter_params}).status_code, 400)
        self.assertEqual(self.client.get(ROOT + "llm-usage/").data["total"], 1)
        self.assertEqual(self.client.get(ROOT + "token-stats/", params).data["summary"]["total_tokens"], 30)
        tenant_stats = self.client.get(ROOT + "token-stats/", params, HTTP_X_DELEGATION_ID=str(delegation.uuid))
        self.assertEqual(tenant_stats.data["summary"]["total_tokens"], 110)

    def test_usage_model_options_list_only_distinct_historical_models_in_scope(self):
        for tenant, model in (
            (self.a, "retired-model"),
            (self.a, "retired-model"),
            (self.a, "current-model"),
            (self.b, "foreign-model"),
            (None, "platform-model"),
        ):
            with model_call_scope(tenant):
                LLMUsage.objects.create(user=self.admin, model=model)
        LLMUsage.objects.create(model="unowned-model")
        url = ROOT + "llm-usage/models/"
        own_models = ["current-model", "retired-model"]
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, own_models)
        self.assertEqual(self.client.get(url, HTTP_X_MODEL_SCOPE="platform").status_code, 403)

        member = get_user_model().objects.create_user(username="model-options-member")
        TenantMembership.objects.create(user=member, tenant=self.a, role="member")
        self.client.force_authenticate(member)
        self.assertEqual(self.client.get(url).status_code, 403)

        delegation = TenantDelegation.objects.create(
            platform_user=self.platform,
            tenant=self.a,
            reason="Inspect model usage",
            expires_at=timezone.now() + timedelta(minutes=10),
            mode="readonly",
        )
        self.client.force_authenticate(self.platform)
        self.assertEqual(self.client.get(url).data, ["platform-model"])
        self.assertEqual(self.client.get(url, HTTP_X_DELEGATION_ID=str(delegation.uuid)).data, own_models)

    def test_exact_usage_model_filter_agrees_with_csv_and_preserves_legacy_substring(self):
        for tenant, model, success, hour, tokens in (
            (self.a, "history", True, 4, 11),
            (self.a, "history", True, 5, 12),
            (self.a, "history-mini", True, 5, 13),
            (self.a, "History", True, 5, 14),
            (self.a, "history", False, 5, 15),
            (self.a, "history", True, 3, 16),
            (self.b, "history", True, 5, 17),
        ):
            with model_call_scope(tenant):
                usage = LLMUsage.objects.create(user=self.admin, model=model, success=success, total_tokens=tokens)
            timestamp = datetime.fromisoformat(f"2026-11-01T{hour:02}:00+00:00")
            LLMUsage.objects.filter(pk=usage.pk).update(created_at=timestamp)

        params = {
            "start_date": "2026-11-01",
            "end_date": "2026-11-01",
            "timezone": "America/New_York",
            "search": self.admin.username,
            "user_id": self.admin.pk,
            "success": "true",
        }
        url = ROOT + "llm-usage/"
        exact = {**params, "model_exact": "history", "page_size": 1}
        first = self.client.get(url, exact)
        second = self.client.get(url, {**exact, "page": 2})
        self.assertEqual(first.data["total"], 2)
        results = first.data["results"] + second.data["results"]
        export = self.client.get(url + "export/", exact)
        self.assertEqual(export.status_code, 200)
        raw = b"".join(export.streaming_content).decode("utf-8-sig")
        rows = list(csv.DictReader(io.StringIO(raw)))
        self.assertEqual([row["total_tokens"] for row in results], [12, 11])
        self.assertEqual([int(row["total_tokens"]) for row in rows], [12, 11])
        self.assertEqual(rows[-1]["time"], "2026-11-01T00:00:00-04:00")
        legacy = self.client.get(url, {**params, "model": "history"})
        self.assertCountEqual([row["total_tokens"] for row in legacy.data["results"]], [11, 12, 13, 14])

    def test_timing_series_is_scoped_and_uses_recorded_durations(self):
        now = timezone.now()
        for tenant, duration, tokens in ((self.a, 4, 20), (self.a, 8, 80), (self.b, 100, 10000)):
            with model_call_scope(tenant):
                usage = LLMUsage.objects.create(
                    model="timed",
                    started_at=now - timedelta(seconds=duration),
                    first_chunk_at=now - timedelta(seconds=duration - 1),
                    is_streaming=True,
                    completion_tokens=tokens,
                )
                LLMUsage.objects.filter(pk=usage.pk).update(created_at=now)
        response = self.client.get(
            ROOT + "token-stats/",
            {"granularity": "day", "start_date": now.date().isoformat(), "end_date": now.date().isoformat()},
        )
        self.assertEqual(response.status_code, 200, response.data)
        row = response.data["series_by_model"][0]
        self.assertEqual(row["avg_e2e_latency_sec"], 6)
        self.assertEqual(row["avg_ttft_sec"], 1)
        self.assertEqual(row["avg_output_tps"], 7.5)

    def test_performance_summary_uses_scoped_medians_and_ignores_missing_measurements(self):
        today = timezone.now().replace(hour=12, minute=0, second=0, microsecond=0)
        colleague = get_user_model().objects.create_user(username="model-colleague")
        for tenant, user, model, duration, first_chunk, tokens, age in (
            (self.a, self.admin, "timed", 1, 0.2, 0, 0),
            (self.a, self.admin, "timed", 4, 0.6, 8, 0),
            (self.a, self.admin, "timed", 9, 15, 36, 0),
            (self.a, self.admin, "timed", 100, None, 600, 0),
            (self.a, self.admin, "timed", -1, None, 800, 0),
            (self.a, self.admin, "unmeasured", None, None, 80, 0),
            (self.a, self.admin, "instant", 0, None, 0, 0),
            (self.a, self.admin, "timed", 900, None, 12000, 1),
            (self.a, colleague, "timed", 50, None, 500, 0),
            (self.b, self.admin, "timed", 200, 3, 20000, 0),
        ):
            finished = today - timedelta(days=age)
            started = finished - timedelta(seconds=duration) if duration is not None else None
            with model_call_scope(tenant):
                usage = LLMUsage.objects.create(
                    user=user,
                    model=model,
                    started_at=started,
                    first_chunk_at=started + timedelta(seconds=first_chunk) if first_chunk is not None else None,
                    is_streaming=first_chunk is not None,
                    completion_tokens=tokens,
                )
            LLMUsage.objects.filter(pk=usage.pk).update(created_at=finished)

        params = {
            "granularity": "day",
            "timezone": "UTC",
            "start_date": today.date().isoformat(),
            "end_date": today.date().isoformat(),
            "user_id": self.admin.pk,
        }
        url = ROOT + "token-stats/"
        self.assertNotIn("performance_by_model", self.client.get(url, params).data)
        response = self.client.get(url, {**params, "include_performance_summary": 1})
        self.assertEqual(response.status_code, 200, response.data)
        by_model = {row["model"]: row for row in response.data["performance_by_model"]}
        self.assertEqual(
            by_model,
            {
                "timed": {"model": "timed", "p50_e2e_latency_sec": 6.5, "p50_ttft_sec": 0.4, "p50_output_tps": 3},
                "instant": {"model": "instant", "p50_e2e_latency_sec": 0},
            },
        )

    def run_fixture(self):
        """Freeze an actual model into an authenticated node's execution."""

        node = LensNode.objects.create(
            name="Model node", enrollment_status="approved", auth_token_hash=hash_lensnode_token("model-node-token")
        )
        assistant = Assistant.objects.create(tenant=self.a, name="A", slug="model-a", agent_model_ref=self.ca.uuid)
        session = Session.objects.create(tenant=self.a, assistant=assistant, user=self.admin)
        message = Message.objects.create(session=session, role="user", sequence=1, content="Question")
        run = Run.objects.create(tenant=self.a, session=session, lensnode=node, input_message=message, status="running")
        RunExecution.objects.create(
            run=run,
            lensnode=node,
            task="general_chat",
            runtime_snapshot={
                SNAPSHOT_KEY: runtime_contract(run),
                "model_refs": {"agent": str(self.ca.uuid)},
            },
        )
        return run

    def test_runtime_primary_and_fallback_cannot_spend_foreign_credentials(self):
        """Authorization runs before provider I/O for sync and lazy stream paths."""

        from lens.llm_resilience import call_and_track_with_fallback, fallback_model_refs

        self.ca.config["fallback_model_uuids"] = [str(self.cb.uuid), str(self.cp.uuid)]
        self.ca.save()
        self.assertEqual(fallback_model_refs(self.ca.uuid, user_id=self.admin.pk), [])
        with patch("agentcore_metering.adapters.django.LLMTracker.call_and_track") as provider:
            for model in (self.cb, self.cp):
                for stream in (False, True):
                    with self.assertRaises(ValueError):
                        result = call_and_track_with_fallback(
                            model_uuid=str(model.uuid),
                            messages=[{"role": "user", "content": "private"}],
                            state={"user_id": self.admin.pk},
                            stream=stream,
                        )
                        if stream:
                            list(result)
            provider.assert_not_called()

    def test_gateway_requires_run_and_frozen_same_tenant_model(self):
        """A valid shared-node token is not permission to spend arbitrary credentials."""

        run = self.run_fixture()
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Bearer model-node-token")
        payload = {"model_ref": str(self.ca.uuid), "messages": [{"role": "user", "content": "test"}]}
        local_unbound = self.model(self.a)
        with patch("lens.views.gateway.call_and_track_with_fallback", return_value=("ok", {})) as provider:
            url = "/api/lens/lensnode/ai-gateway/"
            self.assertEqual(client.post(url, payload, format="json").status_code, 400)
            payload["run_uuid"] = str(run.uuid)
            for model in (self.cb, self.cp, local_unbound):
                payload["model_ref"] = str(model.uuid)
                self.assertEqual(client.post(url, payload, format="json").status_code, 403)
            provider.assert_not_called()
            payload["model_ref"] = str(self.ca.uuid)
            self.assertEqual(client.post(url, payload, format="json").status_code, 200)
            self.assertEqual(provider.call_args.kwargs["state"]["metadata"]["run_uuid"], str(run.uuid))

    def test_run_provenance_wins_over_current_membership_for_usage(self):
        """Background completion cannot move billing when its actor changes tenant."""

        run = self.run_fixture()
        TenantMembership.objects.filter(user=self.admin).update(tenant=self.b)
        usage = LLMUsage.objects.create(user=self.admin, model="run", metadata={"run_uuid": str(run.uuid)})
        self.assertEqual(usage.ownership.tenant, self.a)

    def test_tenant_cannot_manage_global_retention_and_policy_save_is_atomic(self):
        """Malformed cron must not partially save retention before returning 400."""

        from agentcore_metering.adapters.django.models import MeteringConfig
        from django_celery_beat.models import PeriodicTask

        url = ROOT + "metering-config/"
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_authenticate(self.platform)
        self.assertEqual(
            self.client.patch(
                url,
                {
                    "retention_days": 91,
                    "aggregation_crontab": "99 99 * * *",
                },
                format="json",
            ).status_code,
            400,
        )
        self.assertFalse(MeteringConfig.objects.filter(key="retention_days", value=91).exists())
        response = self.client.patch(
            url,
            {
                "retention_days": 91,
                "cleanup_crontab": "12 3 * * *",
                "cleanup_enabled": True,
                "aggregation_crontab": "5 * * * *",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        task = PeriodicTask.objects.get(name="agentcore-metering-cleanup-old-usage")
        self.assertTrue(task.enabled)
        self.assertEqual(task.crontab.minute, "12")
        disabled = self.client.patch(url, {"cleanup_enabled": False}, format="json")
        self.assertEqual(disabled.status_code, 200)
        schedule = disabled.json()["data"]["schedules"]["cleanup"]
        self.assertFalse(schedule["enabled"])
        self.assertEqual(schedule["cron"], "12 3 * * *")
        task.refresh_from_db()
        self.assertFalse(task.enabled)
        self.assertEqual(task.crontab.minute, "12")

    def test_read_metering_schedules_reflects_beat_registration(self):
        """A default Cron expression is not evidence of a registered schedule."""
        from django_celery_beat.models import CrontabSchedule, PeriodicTask

        cleanup = "agentcore-metering-cleanup-old-usage"
        aggregation = "agentcore-metering-aggregate"
        PeriodicTask.objects.filter(name__in=(cleanup, aggregation)).delete()
        cron = CrontabSchedule.objects.create(minute="17", timezone="Europe/Madrid")
        last_run = "2026-11-28T11:15:00Z"
        PeriodicTask.objects.create(
            name=aggregation,
            task="agentcore_metering.adapters.django.tasks.aggregate.aggregate_llm_usage_series_task",
            crontab=cron,
            last_run_at=datetime.fromisoformat(last_run),
        )
        self.client.force_authenticate(self.platform)
        response = self.client.get(ROOT + "metering-config/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["data"]["schedules"],
            {
                "cleanup": None,
                "aggregation": {
                    "enabled": True,
                    "cron": "17 * * * *",
                    "timezone": "Europe/Madrid",
                    "last_scheduled_at": last_run,
                },
            },
        )
