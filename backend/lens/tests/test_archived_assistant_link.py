"""Archived links only identify assistants the tenant member can still access."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Profile, Tenant, TenantDelegation, TenantMembership
from lens.models import Assistant, AssistantAccess


class ArchivedAssistantLinkTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.tenant = Tenant.objects.create(name="Home", slug="archived-link-home")
        foreign = Tenant.objects.create(name="Foreign", slug="archived-link-foreign")
        users = get_user_model().objects
        cls.member = users.create_user(username="archive-link-member")
        cls.admin = users.create_user(username="archive-link-admin")
        cls.stranger = users.create_user(username="archive-link-stranger")
        cls.operator = users.create_user(username="archive-link-operator")
        cls.membership = TenantMembership.objects.create(user=cls.member, tenant=cls.tenant)
        TenantMembership.objects.create(user=cls.admin, tenant=cls.tenant, role=TenantMembership.Role.TENANT_ADMIN)
        TenantMembership.objects.create(user=cls.stranger, tenant=foreign)
        Profile.objects.filter(user=cls.operator).update(platform_role=Profile.PlatformRole.SUPER_ADMIN)
        cls.delegation = TenantDelegation.objects.create(
            platform_user=cls.operator,
            tenant=cls.tenant,
            mode="operational",
            expires_at=timezone.now() + timezone.timedelta(hours=1),
        )
        cls.assistant = Assistant.objects.create(
            tenant=cls.tenant,
            name="Private archived assistant",
            slug="archived-link-assistant",
            visibility=Assistant.Visibility.PRIVATE,
            status=Assistant.Status.ARCHIVED,
        )

    def setUp(self):
        self.client = APIClient()
        self.path = f"/api/lens/assistants/archived-link/{self.assistant.slug}/"
        self.unknown = "/api/lens/assistants/archived-link/unknown-assistant/"

    def request_as(self, user, **headers):
        self.client.force_authenticate(user)
        return self.client.get(self.path, **headers)

    def assert_hidden(self, user, **headers):
        response = self.request_as(user, **headers)
        unknown = self.client.get(self.unknown, **headers)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json(), unknown.json())
        self.assertIn("no-store", response["Cache-Control"])

    def test_archived_link_only_returns_the_name_to_authorized_members(self):
        self.assert_hidden(self.member)
        grant = AssistantAccess.objects.create(assistant=self.assistant, user=self.member, granted_by=self.admin)
        for user in (self.member, self.admin):
            with self.subTest(user=user.username):
                response = self.request_as(user)
                self.assertEqual(response.status_code, 410)
                payload = response.json()
                self.assertEqual(payload["code"], "ASSISTANT_ARCHIVED")
                self.assertEqual(payload["data"], {"code": "ASSISTANT_ARCHIVED", "name": self.assistant.name})
                self.assertIn("private", response["Cache-Control"])
                self.assertIn("no-store", response["Cache-Control"])
        grant.delete()
        self.assert_hidden(self.member)

    def test_even_a_public_archived_assistant_is_hidden_outside_an_active_membership(self):
        Assistant.objects.filter(pk=self.assistant.pk).update(visibility=Assistant.Visibility.PUBLIC)
        self.assert_hidden(self.stranger)
        self.assert_hidden(self.operator, HTTP_X_DELEGATION_ID=str(self.delegation.uuid))
        self.assertEqual(self.request_as(None).status_code, 401)
        self.assertEqual(self.client.get(f"/api/lens/public/assistants/{self.assistant.slug}/").status_code, 404)
        TenantMembership.objects.filter(pk=self.membership.pk).update(status=TenantMembership.Status.DISABLED)
        self.assert_hidden(get_user_model().objects.get(pk=self.member.pk))

    def test_active_assistants_never_use_the_archived_link_response(self):
        for enabled in (False, True):
            with self.subTest(enabled=enabled):
                Assistant.objects.filter(pk=self.assistant.pk).update(
                    status=Assistant.Status.ACTIVE, is_enabled=enabled
                )
                self.assert_hidden(self.admin)
                response = self.client.get("/api/lens/assistants/", {"include_disabled": "true"})
                self.assertEqual(response.status_code, 200)
                self.assertIn(self.assistant.slug, [row["slug"] for row in response.json()["data"]["results"]])
