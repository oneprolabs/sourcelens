"""User-visible boundaries for verified registration."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from queue import Queue
from time import monotonic, sleep
from unittest import skipUnless

from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import connection, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Profile, Tenant, TenantMembership
from accounts.services import otp
from accounts.services.registration import RegistrationService
from lens.models import GlobalSetting


@override_settings(TURNSTILE_ENABLED=False, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class PublicRegistrationTests(TestCase):
    """Create a workspace only after proof of mailbox ownership."""

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        GlobalSetting.objects.create(key="auth.registration_policy", value={"mode": "create_tenant"})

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
        self.assertEqual(owner.pk, pending.pk)
        self.assertEqual(owner.username, "legacy-owner")
        self.assertEqual(owner.membership.role, "tenant_admin")
        self.assertEqual(owner.membership.tenant.timezone, "UTC")
        self.assertEqual(Tenant.objects.filter(contact_email=pending.email).count(), 1)

    def test_otp_completion_consumes_the_pending_registration_link(self):
        """A successful OTP claims the pending row and makes its link unusable."""
        email = "otp-first@example.com"
        token, profile = RegistrationService.create_registration_token(email, "en-US")
        otp.store_code(email, "123456")
        verified = self.verify(email, "123456")
        self.assertEqual(verified.status_code, 200, verified.data)
        self.assertEqual(verified.data["user"]["id"], profile.user_id)

        legacy = self.client.post(
            "/api/v1/auth/register/complete",
            {
                "token": token,
                "password": "Workspace42",
                "virtual_email_username": "otp-first-owner",
                "language": "en-US",
                "timezone": "UTC",
            },
            format="json",
        )
        self.assertEqual(legacy.status_code, 400, legacy.data)
        profile.refresh_from_db()
        self.assertTrue(profile.registration_completed)
        self.assertIsNone(profile.registration_token)
        self.assertFalse(profile.user.has_usable_password())
        self.assertEqual(profile.user.membership.role, TenantMembership.Role.TENANT_ADMIN)
        self.assertEqual(Tenant.objects.filter(contact_email=email).count(), 1)

    def test_stale_signup_link_does_not_provision_a_tenant_for_a_platform_admin(self):
        """An account granted platform access after link issuance keeps its existing privileges."""
        email = "platform-admin@example.com"
        token, profile = RegistrationService.create_registration_token(email, "en-US")
        profile.platform_role = Profile.PlatformRole.SUPER_ADMIN
        profile.save(update_fields=["platform_role"])

        legacy = self.client.post(
            "/api/v1/auth/register/complete",
            {
                "token": token,
                "password": "Workspace42",
                "virtual_email_username": "replacement-admin",
                "language": "en-US",
                "timezone": "UTC",
            },
            format="json",
        )
        self.assertEqual(legacy.data.get("error_code"), "VALIDATION_ERROR", legacy.data)
        otp.store_code(email, "123456")
        verified = self.verify(email, "123456")
        self.assertEqual(verified.status_code, 200, verified.data)
        self.assertEqual(verified.data["user"]["id"], profile.user_id)
        self.assertEqual(verified.data["user"]["username"], email)
        profile.refresh_from_db()
        self.assertEqual(profile.platform_role, Profile.PlatformRole.SUPER_ADMIN)
        self.assertFalse(profile.user.has_usable_password())
        self.assertFalse(Tenant.objects.filter(contact_email=email).exists())


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locking")
@override_settings(TURNSTILE_ENABLED=False, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class ConcurrentRegistrationTests(TransactionTestCase):
    """Exercise the two verification endpoints with independent database connections."""

    def test_concurrent_registration_keeps_one_account_and_one_tenant(self):
        """Cover an OTP that waits on either the pending row or the canonical username."""
        GlobalSetting.objects.create(key="auth.registration_policy", value={"mode": "create_tenant"})
        for pending_committed in (True, False):
            with self.subTest(pending_committed=pending_committed):
                self.assert_concurrent_registration(pending_committed)

    def assert_concurrent_registration(self, pending_committed):
        """Hold the link transaction until the database confirms that OTP is blocked on it."""
        username = "row-owner" if pending_committed else "new-owner"
        email = f"{username}@example.com"
        otp.store_code(email, "123456")
        otp_pid = Queue()

        def complete_link(token):
            """Complete signup via the legacy verification link."""
            response = APIClient().post(
                "/api/v1/auth/register/complete",
                {
                    "token": token,
                    "password": "Workspace42",
                    "virtual_email_username": username,
                    "language": "en-US",
                    "timezone": "UTC",
                },
                format="json",
            )
            self.assertEqual(response.status_code, 200, response.data)
            return response

        def verify_otp():
            """Submit an OTP on its own PostgreSQL connection."""
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    otp_pid.put(cursor.fetchone()[0])
                return APIClient().post(
                    "/api/v1/auth/login/verify-code", {"email": email.upper(), "code": "123456"}, format="json"
                )
            finally:
                connection.close()

        if pending_committed:
            token, profile = RegistrationService.create_registration_token(email, "en-US")
        with ThreadPoolExecutor(max_workers=1) as executor:
            with transaction.atomic():
                if pending_committed:
                    legacy = complete_link(token)
                else:
                    token, profile = RegistrationService.create_registration_token(email, "en-US")

                result = executor.submit(verify_otp)
                pid = otp_pid.get(timeout=10)
                deadline = monotonic() + 10
                with connection.cursor() as cursor:
                    while True:
                        cursor.execute("SELECT pg_backend_pid() = ANY(pg_blocking_pids(%s))", [pid])
                        if cursor.fetchone()[0]:
                            break
                        if result.done():
                            self.fail(f"OTP completed before waiting on registration: {result.result().status_code}")
                        self.assertLess(monotonic(), deadline, "OTP did not wait on registration")
                        sleep(0.01)

                if not pending_committed:
                    legacy = complete_link(token)
            verified = result.result(timeout=10)

        self.assertEqual(verified.status_code, 200, verified.data)
        self.assertEqual(User.objects.filter(email__iexact=email).count(), 1)
        self.assertEqual(Tenant.objects.filter(contact_email=email).count(), 1)
        tenant = Tenant.objects.get(contact_email=email)
        owner = User.objects.get(email__iexact=email)
        self.assertEqual(owner.pk, profile.user_id)
        self.assertEqual(owner.username, username)
        self.assertTrue(owner.check_password("Workspace42"))
        self.assertEqual(legacy.data["user"]["id"], owner.pk)
        self.assertEqual(verified.data["user"]["id"], owner.pk)
        self.assertEqual(
            list(TenantMembership.objects.filter(tenant=tenant).values_list("user_id", "role", "status")),
            [(owner.pk, TenantMembership.Role.TENANT_ADMIN, TenantMembership.Status.ACTIVE)],
        )
        self.assertTrue(owner.profile.registration_completed)
        self.assertIsNone(owner.profile.registration_token)
