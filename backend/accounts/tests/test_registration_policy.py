"""Verify signup policy and its platform administration boundary."""

from importlib import import_module
from types import SimpleNamespace

from allauth.account.adapter import get_adapter
from allauth.account.models import EmailAddress
from allauth.core.exceptions import SignupClosedException
from allauth.socialaccount.models import SocialAccount, SocialLogin
from django.apps import apps
from django.contrib.auth.models import User
from django.db import connection
from django.test import RequestFactory, TestCase, override_settings
from rest_framework.test import APIClient

from accounts.adapters import CustomSocialAccountAdapter
from accounts.models import Profile, Tenant, TenantMembership
from accounts.services import otp
from accounts.services.registration import RegistrationService
from lens.models import GlobalSetting


@override_settings(TURNSTILE_ENABLED=False, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class RegistrationPolicyTests(TestCase):
    """Apply the same admission rules after proof of mailbox ownership."""

    key = "auth.registration_policy"
    setting_url = f"/api/lens/admin/global-settings/{key}/"
    public_url = "/api/v1/auth/registration-policy"

    def setUp(self):
        self.client = APIClient()
        self.tenant = Tenant.objects.create(name="Existing workspace", slug="registration-destination")
        self.policy = {
            "mode": "join_tenant",
            "tenant_uuid": str(self.tenant.pk),
            "allowed_domains": ["Example.org"],
        }
        self.platform = User.objects.create_user(username="registration-platform")
        Profile.objects.filter(user=self.platform).update(platform_role=Profile.PlatformRole.SUPER_ADMIN)
        self.admin = APIClient()
        self.admin.force_authenticate(self.platform)

    def verify(self, email):
        """Submit a verified mailbox without depending on SMTP."""
        otp.store_code(email, "123456")
        return self.client.post("/api/v1/auth/login/verify-code", {"email": email, "code": "123456"}, format="json")

    def configure(self, policy):
        """Save a policy as the platform administrator."""
        return self.admin.patch(self.setting_url, {"value": policy}, format="json")

    def test_default_invite_only_blocks_new_signup_but_allows_existing_sign_in(self):
        self.assertEqual(self.client.get(self.public_url).data, {"mode": "invite_only"})
        response = self.verify("new-invite-only@example.org")
        self.assertEqual(response.status_code, 403, response.data)
        self.assertNotIn("access", response.data)
        self.assertFalse(User.objects.filter(email="new-invite-only@example.org").exists())

        user = User.objects.create_user(username="existing-invite-only", email="existing-invite-only@example.net")
        TenantMembership.objects.create(tenant=self.tenant, user=user, role=TenantMembership.Role.TENANT_ADMIN)
        self.assertEqual(self.verify(user.email).status_code, 200)
        user.membership.refresh_from_db()
        self.assertEqual(user.membership.tenant_id, self.tenant.pk)
        self.assertEqual(user.membership.role, TenantMembership.Role.TENANT_ADMIN)

    def test_join_policy_requires_exact_domain_and_assigns_only_member(self):
        response = self.configure(self.policy)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.client.get(self.public_url).data, {"mode": "join_tenant"})
        for email in ("new@sub.example.org", "new@example.org.net"):
            self.assertEqual(self.verify(email).status_code, 403)
            self.assertFalse(User.objects.filter(email=email).exists())

        count = Tenant.objects.count()
        self.assertEqual(self.verify("allowed@example.org").status_code, 200)
        user = User.objects.get(email="allowed@example.org")
        self.assertEqual(user.membership.tenant_id, self.tenant.pk)
        self.assertEqual(user.membership.role, TenantMembership.Role.MEMBER)
        self.assertFalse(user.is_superuser)
        self.assertEqual(Tenant.objects.count(), count)

    def test_all_domains_requires_verified_email_and_assigns_only_member(self):
        """Explicitly allow verified mailboxes outside the saved allowlist."""
        response = self.configure({**self.policy, "allow_all_domains": True})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIs(response.data["value"]["allow_all_domains"], True)
        self.assertEqual(response.data["value"]["allowed_domains"], ["example.org"])
        self.assertEqual(self.client.get(self.public_url).data, {"mode": "join_tenant"})

        email = "outside@independent.example.net"
        response = self.client.post("/api/v1/auth/login/verify-code", {"email": email, "code": "123456"}, format="json")
        self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(User.objects.filter(email=email).exists())

        count = Tenant.objects.count()
        self.assertEqual(self.verify(email).status_code, 200)
        user = User.objects.get(email=email)
        self.assertEqual(user.membership.tenant_id, self.tenant.pk)
        self.assertEqual(user.membership.role, TenantMembership.Role.MEMBER)
        self.assertFalse(user.is_superuser)
        self.assertEqual(Tenant.objects.count(), count)

        response = self.configure({**self.policy, "allow_all_domains": False})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.verify("another@independent.example.net").status_code, 403)
        self.assertEqual(self.verify("allowlisted@example.org").status_code, 200)
        self.assertEqual(self.verify(email).status_code, 200)

    def test_all_domains_allows_an_empty_allowlist_but_requires_an_active_target(self):
        """Allow a new open policy without a prior allowlist, while enforcing tenant status."""
        policy = {**self.policy, "allowed_domains": [], "allow_all_domains": True}
        response = self.configure(policy)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["value"], policy)
        Tenant.objects.filter(pk=self.tenant.pk).update(status=Tenant.Status.SUSPENDED)
        self.assertEqual(self.configure(policy).status_code, 400)
        self.assertEqual(self.verify("new@external.example.net").status_code, 403)

    def test_all_domains_requires_an_explicit_boolean(self):
        """Reject truthy substitutes instead of widening admission."""
        for value in ("true", 1, None):
            with self.subTest(value=value):
                self.assertEqual(self.configure({**self.policy, "allow_all_domains": value}).status_code, 400)
        self.assertFalse(GlobalSetting.objects.filter(key=self.key).exists())

    def test_suspended_target_rejects_admission_after_code_issuance(self):
        self.assertEqual(self.configure(self.policy).status_code, 200)
        email = "not-admitted@example.org"
        otp.store_code(email, "123456")
        Tenant.objects.filter(pk=self.tenant.pk).update(status=Tenant.Status.SUSPENDED)
        response = self.client.post(
            "/api/v1/auth/login/verify-code", {"email": email, "code": "123456"}, format="json"
        )
        self.assertEqual(response.status_code, 403, response.data)
        self.assertFalse(User.objects.filter(email=email).exists())

    def test_join_policy_rejects_wildcards_missing_domains_and_pending_target(self):
        for domains in ([], ["*.example.org"], ["@example.org"], ["each@example.org"]):
            with self.subTest(domains=domains):
                self.assertEqual(self.configure({**self.policy, "allowed_domains": domains}).status_code, 400)
        Tenant.objects.filter(pk=self.tenant.pk).update(status=Tenant.Status.PENDING)
        self.assertEqual(self.configure(self.policy).status_code, 400)
        self.assertFalse(GlobalSetting.objects.filter(key=self.key).exists())

    def test_tenant_admin_cannot_change_registration_policy(self):
        tenant_admin = User.objects.create_user(username="registration-tenant-admin")
        TenantMembership.objects.create(tenant=self.tenant, user=tenant_admin, role=TenantMembership.Role.TENANT_ADMIN)
        self.admin.force_authenticate(tenant_admin)
        self.assertEqual(self.configure({**self.policy, "allow_all_domains": True}).status_code, 403)
        self.assertFalse(GlobalSetting.objects.filter(key=self.key).exists())

    def test_old_registration_link_cannot_bypass_updated_policy(self):
        self.assertEqual(self.configure({"mode": "create_tenant"}).status_code, 200)
        token, profile = RegistrationService.create_registration_token("legacy-policy@example.net", "en-US")
        self.assertEqual(self.configure({"mode": "invite_only"}).status_code, 200)
        response = self.client.post(
            "/api/v1/auth/register/complete",
            {
                "token": token,
                "password": "Workspace42",
                "virtual_email_username": "legacy-policy-owner",
                "language": "en-US",
                "timezone": "UTC",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 403, response.data)
        self.assertFalse(TenantMembership.objects.filter(user_id=profile.user_id).exists())
        self.assertEqual(self.verify(profile.user.email).status_code, 403)

    def test_provider_signup_cannot_bypass_the_policy_or_enroll_unverified_addresses(self):
        request = RequestFactory().get("/accounts/google/login/callback/")
        request.session = {}
        self.assertFalse(get_adapter(request).is_open_for_signup(request))
        provider = CustomSocialAccountAdapter(request)
        social = SocialLogin(
            user=User(email="oauth-policy@example.net"),
            account=SocialAccount(provider="google", uid="policy-test"),
            email_addresses=[EmailAddress(email="oauth-policy@example.net", verified=True, primary=True)],
        )
        self.assertFalse(provider.is_open_for_signup(request, social))
        self.assertEqual(self.configure({**self.policy, "allow_all_domains": True}).status_code, 200)
        social.email_addresses[0].verified = False
        with self.assertRaises(SignupClosedException):
            provider.save_user(request, social)
        self.assertFalse(User.objects.filter(email=social.user.email).exists())

        social.email_addresses[0].verified = True
        user = provider.save_user(request, social)
        self.assertEqual(user.membership.tenant_id, self.tenant.pk)
        self.assertEqual(user.membership.role, TenantMembership.Role.MEMBER)


class RegistrationMigrationTests(TestCase):
    """Preserve established installs without turning signup on for a new database."""

    def test_adopts_legacy_mode_only_when_accounts_already_exist(self):
        migration = import_module("accounts.migrations.0010_preserve_existing_registration")
        editor = SimpleNamespace(connection=connection)
        migration.preserve_existing_signup(apps, editor)
        self.assertFalse(GlobalSetting.objects.filter(pk=RegistrationPolicyTests.key).exists())

        User.objects.create_user(username="installed-account")
        migration.preserve_existing_signup(apps, editor)
        setting = GlobalSetting.objects.get(pk=RegistrationPolicyTests.key)
        self.assertEqual(setting.value, {"mode": "create_tenant"})
        setting.value = {"mode": "invite_only"}
        setting.save()
        migration.preserve_existing_signup(apps, editor)
        setting.refresh_from_db()
        self.assertEqual(setting.value, {"mode": "invite_only"})
