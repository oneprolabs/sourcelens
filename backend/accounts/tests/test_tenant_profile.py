"""Tests for the current-tenant profile API."""

from datetime import timedelta
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Profile, Tenant, TenantDelegation, TenantMembership


class CurrentTenantApiTests(TestCase):
    """Tenant administrators can edit only their own tenant profile."""

    def setUp(self):
        user_model = get_user_model()
        self.tenant = Tenant.objects.create(
            name="Acme",
            slug="acme",
            description="Acme tenant",
            contact_email="admin@acme.example",
        )
        self.other_tenant = Tenant.objects.create(
            name="Other",
            slug="other",
        )
        self.admin = user_model.objects.create_user(
            username="tenant-profile-admin",
            email="tenant-profile-admin@example.com",
            password="x",
        )
        self.member = user_model.objects.create_user(
            username="tenant-profile-member",
            email="tenant-profile-member@example.com",
            password="x",
        )
        TenantMembership.objects.create(
            tenant=self.tenant,
            user=self.admin,
            role=TenantMembership.Role.TENANT_ADMIN,
        )
        TenantMembership.objects.create(
            tenant=self.tenant,
            user=self.member,
            role=TenantMembership.Role.MEMBER,
        )
        self.admin_client = APIClient()
        self.admin_client.force_authenticate(self.admin)
        self.member_client = APIClient()
        self.member_client.force_authenticate(self.member)

    def test_tenant_admin_can_read_current_tenant(self):
        response = self.admin_client.get("/api/v1/tenant")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["slug"], "acme")
        self.assertEqual(response.data["name"], "Acme")
        self.assertEqual(response.data["description"], "Acme tenant")
        self.assertEqual(response.data["member_count"], 2)
        self.assertEqual(response.data["status"], "active")

    def test_tenant_admin_can_update_editable_fields(self):
        response = self.admin_client.patch(
            "/api/v1/tenant",
            {
                "name": "Acme Updated",
                "description": "Updated description",
                "default_language": "en-US",
                "timezone": "UTC",
                "contact_email": "ops@acme.example",
                "slug": "hijacked",
                "logo_url": "/media/tenant-logos/other/logo.png",
                "status": "suspended",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.tenant.refresh_from_db()
        self.assertEqual(self.tenant.name, "Acme Updated")
        self.assertEqual(self.tenant.default_language, "en-US")
        self.assertEqual(self.tenant.timezone, "UTC")
        self.assertEqual(self.tenant.contact_email, "ops@acme.example")
        self.assertEqual(self.tenant.slug, "acme")
        self.assertEqual(self.tenant.logo_url, "")
        self.assertEqual(self.tenant.status, "active")

    def test_blank_tenant_name_is_rejected(self):
        response = self.admin_client.patch(
            "/api/v1/tenant",
            {"name": "   "},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("name", response.data)

    def test_member_cannot_read_or_update_tenant_profile(self):
        read = self.member_client.get("/api/v1/tenant")
        write = self.member_client.patch(
            "/api/v1/tenant",
            {"name": "Nope"},
            format="json",
        )

        self.assertEqual(read.status_code, 403)
        self.assertEqual(write.status_code, 403)

    def test_member_without_logo_receives_empty_response(self):
        self.assertEqual(self.member_client.get("/api/v1/tenant/logo").status_code, 204)
        self.tenant.status = "suspended"
        self.tenant.save(update_fields=["status"])
        self.member.refresh_from_db()
        self.member.__dict__.pop("_membership_cache", None)
        self.assertEqual(self.member_client.get("/api/v1/tenant/logo").status_code, 403)

    def test_logo_upload_updates_tenant_logo(self):
        upload = SimpleUploadedFile(
            "logo.png",
            b"\x89PNG\r\n\x1a\nfake",
            content_type="image/png",
        )
        with patch(
            "accounts.views.tenant.default_storage.save",
            return_value="tenant-logos/acme/logo.png",
        ), patch(
            "accounts.views.tenant.default_storage.url",
            return_value="/media/tenant-logos/acme/logo.png",
        ):
            response = self.admin_client.post(
                "/api/v1/tenant/logo",
                {"logo": upload},
                format="multipart",
            )

        self.assertEqual(response.status_code, 200, response.data)
        self.tenant.refresh_from_db()
        self.assertEqual(
            self.tenant.logo_url,
            "/media/tenant-logos/acme/logo.png",
        )

    def test_logo_rejects_unsupported_type(self):
        upload = SimpleUploadedFile(
            "logo.txt",
            b"not an image",
            content_type="text/plain",
        )
        response = self.admin_client.post(
            "/api/v1/tenant/logo",
            {"logo": upload},
            format="multipart",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("logo", response.data)

    def test_platform_admin_can_read_own_tenant_logo_from_workspace(self):
        platform = get_user_model().objects.create_superuser(username="logo-dual-admin")
        TenantMembership.objects.create(tenant=self.tenant, user=platform, role=TenantMembership.Role.TENANT_ADMIN)
        workspace = APIClient()
        workspace.force_authenticate(platform)
        content = b"\x89PNG\r\n\x1a\nown tenant logo"
        with TemporaryDirectory() as directory, self.settings(MEDIA_ROOT=directory):
            upload = SimpleUploadedFile("logo.png", content, content_type="image/png")
            self.assertEqual(
                self.admin_client.post("/api/v1/tenant/logo", {"logo": upload}, format="multipart").status_code, 200
            )
            image = workspace.get("/api/v1/tenant/logo")
            self.assertEqual(image.status_code, 200)
            self.assertEqual(b"".join(image.streaming_content), content)
            self.assertEqual(workspace.post("/api/v1/tenant/logo", {}, format="multipart").status_code, 403)
            self.assertEqual(workspace.get("/api/v1/tenant/logo", HTTP_X_DELEGATION_ID=str(uuid4())).status_code, 403)

    def test_uploaded_logo_is_retrievable_only_for_its_tenant(self):
        content = b"\x89PNG\r\n\x1a\nexample"
        with TemporaryDirectory() as directory, self.settings(MEDIA_ROOT=directory):
            upload = SimpleUploadedFile("logo.png", content, content_type="image/png")
            response = self.admin_client.post("/api/v1/tenant/logo", {"logo": upload}, format="multipart")
            self.assertEqual(response.status_code, 200)

            image = self.admin_client.get("/api/v1/tenant/logo")
            self.assertEqual(image.status_code, 200)
            self.assertEqual(image["Content-Type"], "image/png")
            self.assertEqual(b"".join(image.streaming_content), content)
            member_image = self.member_client.get("/api/v1/tenant/logo")
            self.assertEqual(member_image.status_code, 200)
            self.assertEqual(b"".join(member_image.streaming_content), content)
            self.assertEqual(self.member_client.post("/api/v1/tenant/logo", {}, format="multipart").status_code, 403)

            TenantMembership.objects.filter(user=self.member).update(status="disabled")
            self.member.refresh_from_db()
            self.member.__dict__.pop("_membership_cache", None)
            self.assertEqual(self.member_client.get("/api/v1/tenant/logo").status_code, 403)

            platform = get_user_model().objects.create_user(username="logo-platform")
            Profile.objects.update_or_create(user=platform, defaults={"platform_role": "super_admin"})
            platform_client = APIClient()
            platform_client.force_authenticate(platform)
            self.assertEqual(platform_client.get("/api/v1/tenant/logo").status_code, 403)
            delegation = TenantDelegation.objects.create(
                tenant=self.tenant,
                platform_user=platform,
                mode="readonly",
                expires_at=timezone.now() + timedelta(hours=1),
            )
            headers = {"HTTP_X_DELEGATION_ID": str(delegation.uuid)}
            delegated_image = platform_client.get("/api/v1/tenant/logo", **headers)
            self.assertEqual(delegated_image.status_code, 200)
            self.assertEqual(b"".join(delegated_image.streaming_content), content)
            self.assertEqual(
                platform_client.post("/api/v1/tenant/logo", {}, format="multipart", **headers).status_code, 403
            )

            self.tenant.refresh_from_db()
            self.other_tenant.logo_url = self.tenant.logo_url
            self.other_tenant.save(update_fields=["logo_url"])
            other_admin = get_user_model().objects.create_user(username="other-logo-admin")
            TenantMembership.objects.create(tenant=self.other_tenant, user=other_admin, role="tenant_admin")
            other_client = APIClient()
            other_client.force_authenticate(other_admin)
            self.assertEqual(other_client.get("/api/v1/tenant/logo").status_code, 404)
