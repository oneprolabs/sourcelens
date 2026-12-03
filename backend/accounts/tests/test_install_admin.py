"""Exercise the installed administrator's own tenant and platform scopes."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.models import Tenant, TenantMembership
from core.management.commands.sourcelens_init import Command


class InstallAdminTests(TestCase):
    """Bootstrap only the configured superuser without changing existing memberships."""

    @patch.dict("os.environ", {"DJANGO_SUPERUSER_USERNAME": "installed-admin"})
    def test_install_creates_dual_role_and_keeps_existing_membership_on_restart(self):
        Command()._ensure_superuser()
        user = get_user_model().objects.get(username="installed-admin")
        membership = TenantMembership.objects.get(user=user)
        self.assertTrue(user.is_superuser)
        self.assertEqual((membership.tenant.slug, membership.role, membership.status), (
            "default", "tenant_admin", "active",
        ))
        membership.status = TenantMembership.Status.DISABLED
        membership.save()
        Command()._ensure_superuser()
        membership.refresh_from_db()
        self.assertEqual(membership.status, TenantMembership.Status.DISABLED)

    @patch.dict("os.environ", {"DJANGO_SUPERUSER_USERNAME": "installed-admin"})
    def test_existing_superuser_gains_default_membership_without_resetting_password(self):
        user = get_user_model().objects.create_superuser("installed-admin", password="custom-password")
        Command()._ensure_superuser()
        user.refresh_from_db()
        self.assertTrue(user.check_password("custom-password"))
        self.assertEqual(TenantMembership.objects.get(user=user).role, "tenant_admin")

    @patch.dict("os.environ", {"DJANGO_SUPERUSER_USERNAME": "installed-admin"})
    def test_existing_non_superuser_is_never_promoted(self):
        user = get_user_model().objects.create_user("installed-admin")
        Command()._ensure_superuser()
        self.assertFalse(TenantMembership.objects.filter(user=user).exists())
        user.refresh_from_db()
        self.assertFalse(user.is_superuser)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_own_tenant_scope_can_manage_members_and_cannot_call_platform_endpoints(self):
        user = get_user_model().objects.create_superuser("dual-admin")
        tenant = Tenant.objects.get(slug="default")
        membership = TenantMembership.objects.create(user=user, tenant=tenant, role="tenant_admin")
        client = APIClient()
        client.force_authenticate(user)
        headers = {"HTTP_X_CONSOLE_SCOPE": "tenant"}
        self.assertEqual(client.get("/api/v1/tenant/overview").status_code, 403)
        self.assertEqual(client.get("/api/v1/platform/overview").status_code, 200)
        self.assertEqual(client.get("/api/v1/tenant/overview", **headers).status_code, 200)
        self.assertEqual(client.get("/api/v1/tenant/members", **headers).status_code, 200)
        response = client.patch("/api/v1/tenant", {"name": "Updated default"}, format="json", **headers)
        self.assertEqual(response.status_code, 200, response.data)
        invitation = client.post(
            "/api/v1/tenant/invitations",
            {"email": "new-admin@example.com", "role": "tenant_admin"},
            format="json",
            **headers,
        )
        self.assertEqual(invitation.status_code, 201, invitation.data)
        self.assertTrue(tenant.memberships.filter(user__email="new-admin@example.com", role="tenant_admin").exists())
        self.assertEqual(client.get("/api/v1/platform/overview", **headers).status_code, 403)
        membership.delete()
        client.force_authenticate(get_user_model().objects.get(pk=user.pk))
        self.assertEqual(client.get("/api/v1/tenant/overview", **headers).status_code, 403)
        self.assertEqual(client.get("/api/v1/platform/overview").status_code, 200)
