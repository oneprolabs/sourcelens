"""User-visible boundaries for verified registration and account closure."""

import re
from datetime import timedelta

from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import AgentToken, Profile, Tenant, TenantMembership
from accounts.services import otp


@override_settings(TURNSTILE_ENABLED=False, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class PublicRegistrationTests(TestCase):
    """Create a workspace only after proof of mailbox ownership."""

    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def verify(self, email, code):
        return self.client.post("/api/v1/auth/login/verify-code", {"email": email, "code": code}, format="json")

    def test_verified_registration_creates_one_tenant_and_grants_only_tenant_admin(self):
        email = "owner@example.com"
        otp.store_code(email, "123456")
        self.assertEqual(self.verify(email, "111111").status_code, 400)
        self.assertFalse(User.objects.filter(email=email).exists())

        response = self.verify(email.upper(), "123456")
        self.assertEqual(response.status_code, 200, response.data)
        owner = User.objects.get(email=email)
        self.assertEqual(owner.membership.role, "tenant_admin")
        self.assertEqual(owner.membership.tenant.status, "active")
        self.assertFalse(owner.is_staff)
        self.assertFalse(owner.is_superuser)

        authenticated = APIClient()
        authenticated.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        patch = authenticated.patch("/api/v1/tenant", {"name": "My organization"}, format="json")
        self.assertEqual(patch.status_code, 200, patch.data)
        self.assertEqual(patch.data["name"], "My organization")
        self.assertEqual(self.verify(email, "123456").status_code, 400)
        otp.store_code(email, "012345")
        self.assertEqual(self.verify(email, "012345").data["user"]["id"], owner.pk)
        self.assertEqual(Tenant.objects.filter(contact_email=email).count(), 1)

    def test_existing_tenant_member_keeps_their_role_and_tenant(self):
        user = User.objects.create_user(username="existing", email="existing@example.com")
        tenant = Tenant.objects.create(name="Existing", slug="existing")
        TenantMembership.objects.create(tenant=tenant, user=user)
        otp.store_code(user.email, "123456")
        self.assertEqual(self.verify(user.email, "123456").status_code, 200)
        user.membership.refresh_from_db()
        self.assertEqual(user.membership.role, "member")
        self.assertEqual(user.membership.tenant_id, tenant.pk)
        self.assertFalse(Tenant.objects.filter(contact_email=user.email).exists())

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

    def test_legacy_registration_link_also_provisions_a_tenant(self):
        pending = User.objects.create_user(username="legacy-waiting", email="legacy@example.com")
        Profile.objects.filter(user=pending).update(
            registration_token="legacy-signup-token",
            registration_token_expires=timezone.now() + timedelta(hours=1),
        )
        response = self.client.post(
            "/api/v1/auth/register/complete",
            {
                "token": "legacy-signup-token",
                "password": "Workspace42",
                "virtual_email_username": "legacy-owner",
                "language": "en-US",
                "timezone": "UTC",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        owner = User.objects.get(email=pending.email)
        self.assertEqual(owner.membership.role, "tenant_admin")
        self.assertEqual(owner.membership.tenant.timezone, "UTC")
        self.assertEqual(Tenant.objects.filter(contact_email=pending.email).count(), 1)
