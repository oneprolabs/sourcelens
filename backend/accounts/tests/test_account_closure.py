"""Account closure keeps tenant data and requires an administrator handoff."""

import re

from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import AgentToken, Tenant, TenantMembership
from accounts.services import otp


@override_settings(TURNSTILE_ENABLED=False, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class AccountClosureTests(TestCase):
    """Exercise mailbox confirmation, credential revocation, and tenant continuity."""

    def setUp(self):
        """Start with a fresh client and no cached login or closure codes."""
        cache.clear()
        self.client = APIClient()

    def verify(self, email, code):
        """Check whether the disabled account can still sign in by email."""
        return self.client.post("/api/v1/auth/login/verify-code", {"email": email, "code": code}, format="json")

    def test_admin_can_close_after_promoting_a_successor(self):
        tenant = Tenant.objects.create(name="Existing", slug="existing")
        owner = User.objects.create_user(username="owner", email="owner@example.com")
        successor = User.objects.create_user(username="successor", email="successor@example.com")
        TenantMembership.objects.create(tenant=tenant, user=owner, role="tenant_admin")
        TenantMembership.objects.create(tenant=tenant, user=successor)
        client = APIClient()
        refresh = RefreshToken.for_user(owner)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}")
        close_url = "/api/v1/auth/user/close"
        agent_token, agent_secret = AgentToken.issue(owner, expires_at=None)
        agent = APIClient()
        agent.credentials(HTTP_AUTHORIZATION=f"Bearer {agent_secret}")
        self.assertEqual(agent.post(f"{close_url}/send-code").status_code, 403)

        blocked = client.post(f"{close_url}/send-code")
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(blocked.data["detail"], "LAST_TENANT_ADMIN_REQUIRED")
        promoted = client.patch(f"/api/v1/tenant/members/{successor.pk}", {"role": "tenant_admin"}, format="json")
        self.assertEqual(promoted.status_code, 200, promoted.data)

        otp.store_code(owner.email, "111111")
        self.assertEqual(client.post(close_url, {"code": "111111"}, format="json").status_code, 400)
        self.assertEqual(client.post(f"{close_url}/send-code").status_code, 204)
        code = re.search(r"\b[0-9]{6}\b", mail.outbox[-1].body).group()
        self.assertEqual(client.post(close_url, {"code": code}, format="json").status_code, 204)
        owner.refresh_from_db()
        self.assertFalse(owner.is_active)
        self.assertFalse(TenantMembership.objects.filter(user=owner).exists())
        self.assertTrue(Tenant.objects.filter(pk=tenant.pk).exists())
        self.assertEqual(client.get("/api/v1/auth/user").status_code, 401)
        self.assertEqual(self.verify(owner.email, "111111").status_code, 403)
        agent_token.refresh_from_db()
        self.assertIsNotNone(agent_token.revoked_at)
        refresh_response = self.client.post("/api/v1/auth/token/refresh", {"refresh": str(refresh)}, format="json")
        self.assertEqual(refresh_response.status_code, 401)
        successor_client = APIClient()
        successor_client.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(successor).access_token}")
        self.assertEqual(successor_client.get("/api/v1/tenant").status_code, 200)
