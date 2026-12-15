"""Tenant-scoped model availability for conversation guidance."""

from agentcore_metering.adapters.django.models import LLMConfig
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import Tenant, TenantMembership
from lens.models import LLMConfigScope


class ModelAvailabilityTests(TestCase):
    """Expose only the availability of the caller's active tenant models."""

    url = "/api/lens/model-availability/"

    def setUp(self):
        self.tenant = Tenant.objects.create(name="Availability", slug="availability")
        self.other = Tenant.objects.create(name="Other", slug="availability-other")
        self.admin = get_user_model().objects.create_user(username="availability-admin")
        self.member = get_user_model().objects.create_user(username="availability-member")
        TenantMembership.objects.create(user=self.admin, tenant=self.tenant, role="tenant_admin")
        TenantMembership.objects.create(user=self.member, tenant=self.tenant, role="member")
        self.client = APIClient()

    def model(self, tenant, **fields):
        """Create an explicitly owned model configuration."""
        model = LLMConfig.objects.create(provider="openai", config={"api_key": "secret"}, **fields)
        LLMConfigScope.objects.create(config=model, tenant=tenant)
        return model

    def test_members_and_admins_only_see_a_boolean_for_their_tenant(self):
        self.model(self.other)
        self.model(None)
        self.model(self.tenant, is_active=False)
        self.model(self.tenant, model_type="decision")
        for user in (self.admin, self.member):
            self.client.force_authenticate(user)
            response = self.client.get(self.url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data, {"model_configured": False})
        self.model(self.tenant)
        self.assertEqual(self.client.get(self.url).data, {"model_configured": True})

    def test_rejects_anonymous_and_inactive_members(self):
        self.assertIn(self.client.get(self.url).status_code, (401, 403))
        membership = self.member.membership
        membership.status = "suspended"
        membership.save(update_fields=["status"])
        self.client.force_authenticate(self.member)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_user_without_a_tenant_cannot_inspect_platform_models(self):
        self.model(None)
        user = get_user_model().objects.create_user(username="availability-no-tenant")
        self.client.force_authenticate(user)
        self.assertEqual(self.client.get(self.url).data, {"model_configured": None})
