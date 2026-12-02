"""Record-level transfer filters and tenant-safe attempt history."""

import csv
import io
from uuid import uuid4

from agentcore_metering.adapters.django.models import LLMUsage
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import Tenant, TenantMembership
from lens.model_scope import model_call_scope

USAGE = "/api/v1/admin/llm-usage/"


class ModelUsageFallbackTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="Fallback", slug="fallback")
        self.other = Tenant.objects.create(name="Other usage", slug="fallback-other")
        self.admin = get_user_model().objects.create_user(username="fallback-admin")
        TenantMembership.objects.create(user=self.admin, tenant=self.tenant, role="tenant_admin")
        self.client = APIClient()
        self.client.force_authenticate(self.admin)
        self.primary, self.backup = str(uuid4()), str(uuid4())
        self.call_id = uuid4().hex

    def add(self, model, index, *, success=True, tenant=None, user=None, metadata=None, **overrides):
        if metadata is None:
            metadata = {
                "model_call_id": self.call_id,
                "primary_model_ref": self.primary,
                "selected_model_ref": self.backup if index else self.primary,
                "fallback_attempt": index,
                "prompt": "private-prompt",
                **overrides,
            }
        with model_call_scope(tenant or self.tenant):
            return LLMUsage.objects.create(
                model=model, user=user or self.admin, success=success, error="private-provider-error", metadata=metadata
            )

    def test_result_filter_precedes_pagination_and_matches_export(self):
        first = self.add("first-backup", 1)
        second = self.add("other-backup", 2)
        self.add("outside-backup", 1, tenant=self.other)
        self.add("failed-backup", 1, success=False)
        self.add("main", 0)
        legacy = self.add("missing", 0, metadata={})
        LLMUsage.objects.filter(pk=legacy.pk).update(metadata=["legacy"])
        self.add("string-index", "1")
        self.add("boolean-index", True)
        self.add("invalid-index", 999)
        self.add("bad-call", 1, model_call_id="not-an-id")
        self.add("invalid-ref", 1, selected_model_ref="not-a-ref")
        self.add("same-ref", 1, selected_model_ref=self.primary)
        self.add("missing-ref", 1, selected_model_ref=None)

        params = {"result": "transferred", "page_size": 1}
        listing = self.client.get(USAGE, params)
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.data["total"], 2)
        self.assertEqual(listing.data["results"][0]["id"], str(second.pk))
        self.assertTrue(listing.data["results"][0]["has_fallback"])
        self.assertEqual(self.client.get(USAGE, {**params, "page": 2}).data["results"][0]["id"], str(first.pk))
        export = self.client.get(USAGE + "export/", params)
        raw = b"".join(export.streaming_content).decode("utf-8-sig")
        rows = list(csv.DictReader(io.StringIO(raw)))
        self.assertEqual(
            [(r["model"], r["result"]) for r in rows],
            [("other-backup", "transferred"), ("first-backup", "transferred")],
        )

        success = self.client.get(USAGE, {"result": "succeeded"}).data
        self.assertEqual(success["total"], 9)
        self.assertEqual({row["result"] for row in success["results"]}, {"succeeded"})
        failed = self.client.get(USAGE, {"result": "failed"}).data["results"]
        self.assertEqual(
            [(r["model"], r["result"], r["has_fallback"]) for r in failed], [("failed-backup", "failed", True)]
        )
        self.assertEqual(self.client.get(USAGE, {"success": "true"}).data["total"], 11)
        self.assertEqual(self.client.get(USAGE, {"result": "unknown"}).status_code, 400)

    def test_attempt_history_uses_scope_actor_and_call_and_keeps_provider_retries(self):
        primary = self.add("recorded-primary", 0, retry_attempt=True, success=False)
        terminal = self.add("recorded-primary", 0)
        self.add("foreign", 0, tenant=self.other)
        self.add("unrelated", 0, model_call_id=uuid4().hex)
        self.add("collision", 0, user=get_user_model().objects.create_user(username="another-actor"))
        self.add("wrong-ref", 0, primary_model_ref=str(uuid4()))
        backup_retry = self.add(
            "recorded-backup", 1, retry_attempt=True, success=False, fallback_reason="empty_response"
        )
        backup = self.add("recorded-backup", 1, fallback_reason="empty_response")

        response = self.client.get(f"{USAGE}{backup.pk}/attempts/")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["incomplete"])
        attempts = response.data["attempts"]
        self.assertEqual(
            [a["id"] for a in attempts], list(map(str, [primary.pk, terminal.pk, backup_retry.pk, backup.pk]))
        )
        self.assertEqual([a["retry"] for a in attempts], [True, False, True, False])
        self.assertEqual([a["empty_response"] for a in attempts], [False, True, False, False])
        self.assertEqual(attempts[-1]["reason"], "empty_response")
        self.assertNotIn("private", response.content.decode())
        foreign = self.add("foreign-backup", 1, tenant=self.other)
        self.assertEqual(self.client.get(f"{USAGE}{foreign.pk}/attempts/").status_code, 404)

    def test_partial_history_does_not_invent_attempts_or_reasons(self):
        row = self.add("retained-backup", 2, fallback_reason={"message": "private"})
        response = self.client.get(f"{USAGE}{row.pk}/attempts/")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["incomplete"])
        self.assertEqual(
            [(a["model"], a["index"], a["reason"]) for a in response.data["attempts"]], [("retained-backup", 2, None)]
        )
