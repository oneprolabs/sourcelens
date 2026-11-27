"""Partial updates for encrypted tenant environment variable sets."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import Tenant, TenantMembership
from lens.models import EnvironmentVariableSet


class EnvironmentVariableUpdateTests(TestCase):
    """Update values without revealing or overwriting untouched values."""

    def setUp(self):
        self.tenant = Tenant.objects.create(
            name="Environment test", slug="environment-test"
        )
        self.user = get_user_model().objects.create_user(username="env-test")
        TenantMembership.objects.create(
            tenant=self.tenant, user=self.user, role="tenant_admin"
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.variable_set = EnvironmentVariableSet.objects.create(
            name="Set", tenant=self.tenant
        )
        self.variable_set.set_values({"FIRST": "original", "SECOND": "retained"})
        self.variable_set.save()
        self.path = (
            f"/api/lens/admin/environment-variable-sets/{self.variable_set.uuid}/"
        )

    def test_partial_update_preserves_unmodified_values_without_returning_them(self):
        response = self.client.patch(
            self.path,
            {
                "name": "Updated",
                "value_updates": [
                    {"key": "FIRST", "value": "replacement"},
                    {"key": "THIRD", "value": "new"},
                ],
                "expected_updated_at": self.variable_set.updated_at.isoformat(),
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertNotIn("values", response.data)
        self.assertNotIn("value_updates", response.data)
        self.variable_set.refresh_from_db()
        self.assertEqual(
            self.variable_set.get_values(),
            {"FIRST": "replacement", "SECOND": "retained", "THIRD": "new"},
        )

    def test_removed_keys_remove_only_requested_values(self):
        response = self.client.patch(
            self.path, {"removed_keys": ["FIRST"]}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.variable_set.refresh_from_db()
        self.assertEqual(self.variable_set.get_values(), {"SECOND": "retained"})

    def test_stale_edit_rejected_without_changing_values(self):
        expected = self.variable_set.updated_at.isoformat()
        self.variable_set.description = "Concurrent edit"
        self.variable_set.save()
        response = self.client.patch(
            self.path,
            {
                "value_updates": [{"key": "FIRST", "value": "lost"}],
                "expected_updated_at": expected,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("expected_updated_at", response.data)
        self.variable_set.refresh_from_db()
        self.assertEqual(
            self.variable_set.get_values(), {"FIRST": "original", "SECOND": "retained"}
        )

    def test_invalid_or_ambiguous_updates_are_rejected(self):
        for payload in (
            {"value_updates": {"not-valid": "x"}},
            {"removed_keys": ["FIRST", "FIRST"]},
            {
                "removed_keys": ["FIRST"],
                "value_updates": [{"key": "FIRST", "value": "x"}],
            },
            {"values": {"FIRST": "x"}, "removed_keys": ["SECOND"]},
        ):
            with self.subTest(payload=payload):
                self.assertEqual(
                    self.client.patch(self.path, payload, format="json").status_code,
                    400,
                )
        self.variable_set.refresh_from_db()
        self.assertEqual(
            self.variable_set.get_values(), {"FIRST": "original", "SECOND": "retained"}
        )

    def test_existing_full_replacement_remains_supported(self):
        response = self.client.patch(
            self.path, {"values": [{"key": "NEW", "value": "value"}]}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.variable_set.refresh_from_db()
        self.assertEqual(self.variable_set.get_values(), {"NEW": "value"})

    def test_other_tenant_cannot_update_variable_set(self):
        other = Tenant.objects.create(name="Other", slug="env-other")
        other_user = get_user_model().objects.create_user(username="env-other")
        TenantMembership.objects.create(
            tenant=other, user=other_user, role="tenant_admin"
        )
        self.client.force_authenticate(other_user)
        response = self.client.patch(
            self.path, {"removed_keys": ["FIRST"]}, format="json"
        )
        self.assertEqual(response.status_code, 404)
        self.variable_set.refresh_from_db()
        self.assertEqual(
            self.variable_set.get_values(), {"FIRST": "original", "SECOND": "retained"}
        )
